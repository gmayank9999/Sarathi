"""
repair_engine.py — Self-healing engine for failed Browser Skill steps.

When a replay step fails (selector not found / page layout changed),
this engine:
1. Logs the failure visibly
2. Re-explores ONLY the failing step using LLM
3. Patches the skill in Supabase (version bump)
4. Retries the repaired step + remaining steps
5. Emits 5 distinct narrated log lines for the demo's "money shot"
"""
from __future__ import annotations

import asyncio
import time

from app.llm_client import LLMClient
from app.models import BrowserSkill, RunResult, Site, SkillRun
from app.skill_registry import save_skill, bump_repair, log_run
import app.webcmd_client as browser

_llm = LLMClient()

REPAIR_SYSTEM = """You are a browser automation repair agent.
A previously learned browser step has FAILED — the selector no longer exists on the page.
Your job is to examine the CURRENT page state and find a NEW selector/step that achieves the same intent.

Rules:
- Return a single replacement step in the allowed action vocabulary
- Prefer id selectors (#id) over class selectors
- The replacement must achieve the SAME goal as the failed step
- Keep {{placeholders}} intact — do NOT resolve them

Respond ONLY with valid JSON of a single step:
{"action": "click", "selector": "#new-selector"}

Or for navigation:
{"action": "goto", "target": "{{base_url}}/page"}"""

REPAIR_USER_TEMPLATE = """FAILED STEP: {failed_step}
FAILURE REASON: {error_msg}
ORIGINAL GOAL OF THIS STEP: {step_intent}

CURRENT PAGE STATE:
URL: {url}
TITLE: {title}
BODY TEXT: {body_text}
INTERACTIVE ELEMENTS: {elements}

Find a replacement step that achieves the same goal on this page."""


async def repair(
    skill: BrowserSkill,
    site: Site,
    failed_step_index: int,
    failed_step_error: str,
    user_context: dict,
    log_cb=None,
) -> RunResult:
    """
    5-phase narrated self-repair sequence.

    Phase 1: Log the failure
    Phase 2: Compare current page vs known state
    Phase 3: Find new element
    Phase 4: Update Browser Skill (version bump)
    Phase 5: Retry and succeed
    """

    def emit(msg: str):
        if log_cb:
            asyncio.create_task(log_cb(msg))

    start = time.time()
    log_lines: list[str] = []

    def log(msg: str):
        log_lines.append(msg)
        emit(msg)

    failed_step = skill.steps[failed_step_index]
    old_selector = failed_step.get("selector") or failed_step.get("target", "unknown")

    # --- Phase 1: Log the failure ---
    log(f"🔴 Replay failed at step {failed_step_index + 1} (selector {old_selector!r} not found)")

    # --- Phase 2: Open session and inspect current page ---
    log(f"🔎 Comparing current page against last known state...")

    # We need to navigate to where the failed step was
    # Re-run all steps before the failing one to get to the right page
    session_id = await browser.open_session(site.base_url)
    resolved_steps = browser.resolve_placeholders(skill.steps, user_context)

    for idx in range(failed_step_index):
        step = resolved_steps[idx]
        result = await browser.execute_step(session_id, step)
        if not result.success:
            # Can't even get to the failure point — deeper issue
            log(f"✗ Cannot reproduce failure state: step {idx+1} also failed")
            await browser.close_session(session_id)
            return RunResult(
                status="failed",
                mode="repair",
                capability=skill.capability,
                site_name=site.name,
                detail="Could not reproduce failure context for repair",
                log_lines=log_lines,
            )

    # Get the current page state at the point of failure
    page_state = await browser.get_page_state(session_id)

    # --- Phase 3: Ask LLM to find new element ---
    log(f"🤖 Asking LLM to find replacement for: {old_selector!r}...")

    step_intent = _describe_step_intent(failed_step)

    user_prompt = REPAIR_USER_TEMPLATE.format(
        failed_step=str(failed_step),
        error_msg=failed_step_error,
        step_intent=step_intent,
        url=page_state["url"],
        title=page_state["title"],
        body_text=page_state["body_text"][:1000],
        elements=str(page_state["elements"])[:1500],
    )

    llm_resp = _llm.complete(
        system_prompt=REPAIR_SYSTEM,
        user_prompt=user_prompt,
        json_mode=True,
    )

    new_step = {k: v for k, v in llm_resp.items() if k != "done"}
    new_selector = new_step.get("selector") or new_step.get("target", "unknown")
    log(f"💡 Found replacement element: {new_selector!r}")

    # --- Phase 4: Patch the skill ---
    old_version = skill.version
    patched_steps = list(skill.steps)
    patched_steps[failed_step_index] = new_step

    updated_skill = save_skill(
        site_id=site.id,
        capability=skill.capability,
        steps=patched_steps,
        is_sensitive=skill.is_sensitive,
    )

    bump_repair(skill.id)
    log(f"💾 Browser Skill updated (v{old_version} → v{updated_skill.version}), step {failed_step_index + 1} patched")

    # --- Phase 5: Retry the repaired step + rest of sequence ---
    log(f"🔁 Retrying from step {failed_step_index + 1}...")

    resolved_new_steps = browser.resolve_placeholders(patched_steps, user_context)
    extracted_result: str | None = None

    # Execute from the patched step onward
    for idx in range(failed_step_index, len(resolved_new_steps)):
        step = resolved_new_steps[idx]
        result = await browser.execute_step(session_id, step)

        if not result.success:
            await browser.close_session(session_id)
            elapsed = int((time.time() - start) * 1000)
            log(f"✗ Repair retry still failing at step {idx + 1}: {result.error}")
            return RunResult(
                status="failed",
                mode="repair",
                capability=skill.capability,
                site_name=site.name,
                detail=f"Repair failed: step {idx + 1} still broken after patching",
                log_lines=log_lines,
                duration_ms=elapsed,
            )

        if result.extracted:
            extracted_result = result.extracted

    elapsed = int((time.time() - start) * 1000)
    log(f"✅ Self-repair complete in {elapsed}ms — capability '{skill.capability}' restored")

    log_run(SkillRun(
        skill_id=updated_skill.id,
        site_id=site.id,
        capability=skill.capability,
        status="repaired",
        mode="repair",
        duration_ms=elapsed,
        detail=extracted_result,
    ))

    await browser.close_session(session_id)

    return RunResult(
        status="repaired",
        mode="repair",
        capability=skill.capability,
        site_name=site.name,
        detail=extracted_result or f"'{skill.capability}' completed after self-repair",
        log_lines=log_lines,
        duration_ms=elapsed,
    )


def _describe_step_intent(step: dict) -> str:
    """Generate a human-readable description of what a step is trying to do."""
    action = step.get("action", "")
    if action == "click":
        return f"Click the element '{step.get('selector')}'"
    elif action == "type":
        return f"Type a value into '{step.get('selector')}'"
    elif action == "goto":
        return f"Navigate to '{step.get('target')}'"
    elif action == "wait_for":
        return f"Wait for element '{step.get('selector')}' to appear"
    elif action == "extract":
        return f"Extract text from '{step.get('selector')}'"
    else:
        return f"Perform '{action}' on '{step.get('selector', step.get('target', '?'))}'"
