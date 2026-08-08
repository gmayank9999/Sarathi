"""
routes/confirm.py — POST /confirm
Resumes a paused sensitive run after user explicitly approves.
"""
from __future__ import annotations

import asyncio
import json
from typing import AsyncGenerator

from fastapi import APIRouter, HTTPException
from fastapi.responses import StreamingResponse

from app.models import ConfirmRequest, RunResult
from app.sensitive_gate import pop_pending_run
from app.replay_engine import replay
import app.webcmd_bridge as browser
from app.skill_registry import log_run
from app.models import SkillRun

router = APIRouter()


@router.post("/confirm")
async def confirm_action(req: ConfirmRequest):
    """
    Resume or cancel a paused sensitive skill run.
    Returns SSE stream (same format as /command).
    """
    pending = pop_pending_run(req.run_token)
    if not pending:
        raise HTTPException(status_code=404, detail="Run token not found or expired")

    if not req.approved:
        # User cancelled
        return StreamingResponse(
            _cancelled_stream(pending.skill.capability),
            media_type="text/event-stream",
        )

    return StreamingResponse(
        _resume_stream(pending),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


async def _cancelled_stream(capability: str) -> AsyncGenerator[str, None]:
    def sse(event: str, data: dict) -> str:
        return f"event: {event}\ndata: {json.dumps(data)}\n\n"

    yield sse("log", {"msg": f"🚫 Action cancelled by user: '{capability}'"})
    yield sse("result", {
        "status": "cancelled",
        "mode": "replay",
        "capability": capability,
        "detail": "User cancelled the action",
    })


async def _resume_stream(pending) -> AsyncGenerator[str, None]:
    def sse(event: str, data: dict) -> str:
        return f"event: {event}\ndata: {json.dumps(data)}\n\n"

    log_queue: asyncio.Queue[str | None] = asyncio.Queue()

    async def log_cb(msg: str):
        await log_queue.put(msg)

    yield sse("log", {"msg": f"✅ Confirmed. Proceeding with '{pending.skill.capability}'..."})

    result_holder: list[RunResult] = []

    async def run_full_replay():
        # Run the FULL skill (we need to re-open session since "pending" session is not kept)
        res = await replay(
            skill=pending.skill,
            site=pending.site,
            user_context=pending.user_context,
            log_cb=log_cb,
        )
        result_holder.append(res)

    task = asyncio.create_task(run_full_replay())

    while not task.done() or not log_queue.empty():
        try:
            msg = await asyncio.wait_for(log_queue.get(), timeout=0.1)
            yield sse("log", {"msg": msg})
        except asyncio.TimeoutError:
            continue

    while not log_queue.empty():
        msg = log_queue.get_nowait()
        yield sse("log", {"msg": msg})

    result = result_holder[0] if result_holder else None

    if result:
        yield sse("result", {
            "status": result.status,
            "mode": result.mode,
            "capability": result.capability,
            "detail": result.detail,
            "duration_ms": result.duration_ms,
        })
    else:
        yield sse("error", {"msg": "Resume failed — no result"})
