"""
routes/command.py — POST /command
Main entrypoint: text/voice command → intent → skill lookup → replay or explore.
Handles the sensitive gate checkpoint and streams log lines via SSE.
"""
from __future__ import annotations

import asyncio
from typing import AsyncGenerator

from fastapi import APIRouter
from fastapi.responses import StreamingResponse
import json

from app.models import CommandRequest, RunResult
from app.intent_router import route_intent, get_default_site
from app.skill_registry import get_skill
from app.exploration_engine import explore
from app.replay_engine import replay
from app.repair_engine import repair
from app.sensitive_gate import (
    requires_confirmation,
    build_confirmation_prompt,
    create_pending_run,
)
from app.config import DEMO_USERNAME, DEMO_PASSWORD, SANDBOX_BASE_URL

router = APIRouter()

# Default user context for sandbox demo
def _demo_context(site_base_url: str) -> dict:
    return {
        "base_url": site_base_url,
        "user": {
            "username": DEMO_USERNAME,
            "password": DEMO_PASSWORD,
        },
    }


@router.post("/command")
async def run_command(req: CommandRequest):
    """
    Main command endpoint.
    Returns a StreamingResponse of Server-Sent Events (SSE) so the frontend
    can display log lines in real time as they're emitted.
    """
    return StreamingResponse(
        _command_stream(req),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
        },
    )


async def _command_stream(req: CommandRequest) -> AsyncGenerator[str, None]:
    """Yields SSE-formatted events for the command execution."""
    log_queue: asyncio.Queue[str | None] = asyncio.Queue()

    async def log_cb(msg: str):
        await log_queue.put(msg)

    def sse(event: str, data: dict) -> str:
        return f"event: {event}\ndata: {json.dumps(data)}\n\n"

    # Step 1: Route intent
    yield sse("log", {"msg": f"🎯 Processing: '{req.text}'"})

    try:
        intent = route_intent(req.text)
    except Exception as e:
        yield sse("error", {"msg": f"Intent routing failed: {e}"})
        return

    yield sse("log", {"msg": f"📌 Capability: '{intent.capability}' | New: {intent.is_new}"})

    # Step 2: Get site
    site = get_default_site()
    user_context = _demo_context(site.base_url)

    # Step 3: Skill lookup
    skill = get_skill(site.id, intent.capability) if not intent.is_new else None

    if skill:
        yield sse("log", {"msg": f"✅ Browser Skill found (v{skill.version}, {len(skill.steps)} steps)"})
        yield sse("log", {"msg": "⚡ Replaying — no LLM call needed"})
    else:
        yield sse("log", {"msg": f"🆕 No Browser Skill yet for '{intent.capability}' — starting exploration"})

    # Step 4: Handle sensitive gate for known sensitive skills
    if skill and requires_confirmation(skill):
        # Run the skill up to (but not including) the final sensitive step
        # For MVP: pause before the entire last step
        sensitive_step_idx = _find_sensitive_step(skill)
        yield sse("log", {"msg": f"⚠️  Sensitive capability detected — pausing for confirmation"})

        # Build confirmation details
        extracted_ctx = {"site_name": site.name, "user": req.user_id}
        # Try to extract bill amount from skill steps context
        for step in skill.steps:
            if step.get("result_key") == "bill_amount":
                extracted_ctx["amount"] = "₹1,843"  # sandbox known value

        prompt = build_confirmation_prompt(skill, extracted_ctx)

        # Create a pending run token
        run_token = create_pending_run(
            skill=skill,
            site=site,
            user_context=user_context,
            resume_from_step=sensitive_step_idx,
            session_id="pending",  # session opened on confirm
            log_lines=[],
            extracted_context=extracted_ctx,
        )

        yield sse("awaiting_confirmation", {
            "run_token": run_token,
            "prompt": prompt,
            "capability": skill.capability,
        })
        return

    # Step 5: Execute (explore or replay)
    result_holder: list[RunResult] = []

    async def run_engine():
        if skill:
            res = await replay(skill, site, user_context, log_cb=log_cb)
        else:
            res = await explore(site, intent.capability, user_context, log_cb=log_cb)
        result_holder.append(res)

    # Run engine in background, stream logs as they come
    engine_task = asyncio.create_task(run_engine())

    while not engine_task.done() or not log_queue.empty():
        try:
            msg = await asyncio.wait_for(log_queue.get(), timeout=0.1)
            yield sse("log", {"msg": msg})
        except asyncio.TimeoutError:
            continue

    # Drain remaining logs
    while not log_queue.empty():
        msg = log_queue.get_nowait()
        yield sse("log", {"msg": msg})

    # Check engine result
    if engine_task.exception():
        yield sse("error", {"msg": repr(engine_task.exception())})
        return

    result: RunResult = result_holder[0] if result_holder else None
    if not result:
        yield sse("error", {"msg": "No result returned"})
        return

    # Step 6: If replay failed, trigger repair
    if result.status == "failed" and skill and result.run_token:
        yield sse("log", {"msg": "🔧 Triggering Repair Engine..."})

        parts = result.run_token.split(":")
        failed_idx = int(parts[1]) if len(parts) > 1 else 0
        failed_error = result.detail or "Unknown error"

        repair_result_holder: list[RunResult] = []

        async def run_repair():
            res = await repair(
                skill=skill,
                site=site,
                failed_step_index=failed_idx,
                failed_step_error=failed_error,
                user_context=user_context,
                log_cb=log_cb,
            )
            repair_result_holder.append(res)

        repair_task = asyncio.create_task(run_repair())

        while not repair_task.done() or not log_queue.empty():
            try:
                msg = await asyncio.wait_for(log_queue.get(), timeout=0.1)
                yield sse("log", {"msg": msg})
            except asyncio.TimeoutError:
                continue

        while not log_queue.empty():
            msg = log_queue.get_nowait()
            yield sse("log", {"msg": msg})

        result = repair_result_holder[0] if repair_result_holder else result

    # Final result event
    yield sse("result", {
        "status": result.status,
        "mode": result.mode,
        "capability": result.capability,
        "detail": result.detail,
        "duration_ms": result.duration_ms,
    })


def _find_sensitive_step(skill) -> int:
    """Find the index of the first sensitive step (pay/submit/delete)."""
    sensitive_actions = {"pay", "submit", "confirm", "delete", "send"}
    for i, step in enumerate(skill.steps):
        sel = step.get("selector", "").lower()
        if step.get("action") == "click" and any(kw in sel for kw in sensitive_actions):
            return i
    # Default: pause before last step
    return max(0, len(skill.steps) - 1)
