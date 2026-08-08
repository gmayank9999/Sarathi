"""
exploration_engine.py — LLM + browser drive discovery of a new capability.

This is the "learn once" part of Sarathi.
The LLM is called in a loop to propose the NEXT single browser step,
which we execute live, observe the result, and feed back.

On success: saves a new Browser Skill row to Supabase.
"""
from __future__ import annotations

import asyncio
import time
from typing import Generator

from app.llm_client import LLMClient
from app.models import BrowserSkill, RunResult, Site, SkillRun
from app.skill_registry import save_skill, log_run
import app.webcmd_bridge as browser

_llm = LLMClient()

MAX_STEPS = 12  # hard cap to prevent runaway token spend

SENSITIVE_KEYWORDS = {"pay", "submit", "confirm", "delete", "send", "purchase", "checkout"}

EXPLORE_SYSTEM = """You are a browser automation agent learning how to perform a capability on a website.
You receive the current page state (URL, title, and the webcmd accessibility snapshot tree).
Propose the SINGLE NEXT STEP to move toward achieving the capability.

Allowed step actions (use ONLY these):
- goto: {"action": "goto", "target": "<full_url>"}
- type: {"action": "type", "selector": "<ref_or_css>", "value": "<text>"}
- click: {"action": "click", "selector": "<ref_or_css>"}
- wait_for: {"action": "wait_for", "selector": "<ref_or_css>"}
- extract: {"action": "extract", "selector": "<ref_or_css>", "as": "text", "result_key": "<key_name>"}
- select: {"action": "select", "selector": "<ref_or_css>", "value": "<option_value>"}
- scroll_into_view: {"action": "scroll_into_view", "selector": "<ref_or_css>"}

Use {{user.username}} and {{user.password}} placeholders instead of real credentials.
Use {{base_url}} instead of hardcoding the domain.

When the capability is COMPLETE (data extracted or target action done), respond with:
{"done": true, "reason": "brief explanation"}

Otherwise respond with a single step object like:
{"action": "click", "selector": "[ref=s4e]"}

IMPORTANT: The page elements are provided as a webcmd accessibility tree. When selecting an element, use its 'ref' attribute if available (e.g. `[ref=abc]`), otherwise fallback to standard CSS selectors.
"""

EXPLORE_USER_TEMPLATE = """GOAL: {capability}
SITE BASE URL: {base_url}

CURRENT PAGE STATE:
URL: {url}
TITLE: {title}
ACCESSIBILITY TREE SNAPSHOT:
{elements}

STEPS TAKEN SO FAR: {steps_so_far}

What is the SINGLE NEXT STEP?"""


async def explore(
    site: Site,
    capability: str,
    user_context: dict,
    log_cb=None,
) -> RunResult:
    """
    Drive a live browser session to discover and learn a capability.

    log_cb: optional async callable(str) to stream log lines to the frontend.
    """

    def emit(msg: str):
        if log_cb:
            asyncio.create_task(log_cb(msg))

    emit(f"🔍 Exploration Engine started for capability: '{capability}'")
    emit(f"Opening browser session at {site.base_url}...")

    start = time.time()
    session_id = await browser.open_session(site.base_url)
    steps_taken: list[dict] = []
    log_lines: list[str] = []
    extracted_result: str | None = None

    def log(msg: str):
        log_lines.append(msg)
        emit(msg)

    try:
        for step_num in range(1, MAX_STEPS + 1):
            # Get current page state
            page_state = await browser.get_page_snapshot(session_id)

            # Build prompt
            user_prompt = EXPLORE_USER_TEMPLATE.format(
                capability=capability,
                base_url=site.base_url,
                url=page_state["url"],
                title=page_state["title"],
                elements=page_state["elements"][:3000],  # snapshot is compact
                steps_so_far=str(steps_taken) if steps_taken else "(none yet)",
            )

            log(f"[Step {step_num}/{MAX_STEPS}] Asking LLM what to do next...")

            llm_resp = _llm.complete(
                system_prompt=EXPLORE_SYSTEM,
                user_prompt=user_prompt,
                json_mode=True,
            )

            # Check if LLM says we're done
            if llm_resp.get("done"):
                reason = llm_resp.get("reason", "capability fulfilled")
                log(f"✅ LLM reports capability complete: {reason}")
                break

            # Otherwise execute the proposed step
            step = {k: v for k, v in llm_resp.items() if k != "done"}

            # Resolve any placeholders
            resolved_steps = browser.resolve_placeholders([step], user_context)
            step_resolved = resolved_steps[0]

            log(f"[Step {step_num}] Execute: {step_resolved}")

            result = await browser.execute_step(session_id, step_resolved)

            if not result.success:
                log(f"✗ Step {step_num} failed: {result.error}")
                # Save what we have and fail gracefully
                await browser.close_session(session_id)
                elapsed = int((time.time() - start) * 1000)
                log_run(SkillRun(
                    capability=capability,
                    site_id=site.id,
                    status="failed",
                    mode="explore",
                    duration_ms=elapsed,
                    detail=f"Exploration failed at step {step_num}: {result.error}",
                ))
                return RunResult(
                    status="failed",
                    mode="explore",
                    capability=capability,
                    detail=f"Exploration failed at step {step_num}: {result.error}",
                    log_lines=log_lines,
                    duration_ms=elapsed,
                )

            # Keep track of extracted data
            if result.extracted:
                extracted_result = result.extracted
                log(f"📄 Extracted: {result.extracted[:200]}")

            # Store the ORIGINAL step (with placeholders, not resolved values)
            steps_taken.append(step)

        else:
            log(f"⚠️ Hit max step cap ({MAX_STEPS}), stopping exploration.")

        # Determine if this capability is sensitive
        is_sensitive = _infer_sensitive(capability, steps_taken)

        # Save the Browser Skill
        skill = save_skill(
            site_id=site.id,
            capability=capability,
            steps=steps_taken,
            is_sensitive=is_sensitive,
        )

        elapsed = int((time.time() - start) * 1000)

        log(f"💾 Browser Skill saved! capability='{capability}', steps={len(steps_taken)}, sensitive={is_sensitive}")
        log(f"⏱️ Exploration completed in {elapsed}ms")

        log_run(SkillRun(
            skill_id=skill.id,
            site_id=site.id,
            capability=capability,
            status="success",
            mode="explore",
            duration_ms=elapsed,
            detail=extracted_result,
        ))

        return RunResult(
            status="success",
            mode="explore",
            capability=capability,
            site_name=site.name,
            detail=extracted_result or f"Browser Skill learned: '{capability}' ({len(steps_taken)} steps)",
            log_lines=log_lines,
            duration_ms=elapsed,
        )

    except Exception as e:
        await browser.close_session(session_id)
        elapsed = int((time.time() - start) * 1000)
        log(f"💥 Exploration engine exception: {e}")
        return RunResult(
            status="failed",
            mode="explore",
            capability=capability,
            detail=str(e),
            log_lines=log_lines,
            duration_ms=elapsed,
        )

    finally:
        await browser.close_session(session_id)


def _infer_sensitive(capability: str, steps: list[dict]) -> bool:
    """Auto-detect if a capability should be marked sensitive."""
    cap_lower = capability.lower()
    if any(kw in cap_lower for kw in SENSITIVE_KEYWORDS):
        return True
    # Check if any click step targets a sensitive-sounding selector
    for step in steps:
        if step.get("action") == "click":
            sel = step.get("selector", "").lower()
            if any(kw in sel for kw in SENSITIVE_KEYWORDS):
                return True
    return False
