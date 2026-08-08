"""
replay_engine.py — Deterministic replay of stored Browser Skills.

NO LLM calls happen here. This is the "replay forever" part of Sarathi.
Fast, cheap, reliable.
"""
from __future__ import annotations

import asyncio
import time

from app.models import BrowserSkill, RunResult, Site, SkillRun
from app.skill_registry import bump_success, bump_fail, log_run
import app.webcmd_bridge as browser


async def replay(
    skill: BrowserSkill,
    site: Site,
    user_context: dict,
    log_cb=None,
) -> RunResult:
    """
    Execute a stored Browser Skill's steps via Playwright.
    No LLM involved. Returns a RunResult with status and any extracted data.

    On step failure: returns immediately with status='failed' and the
    failing step index — the caller (command route) invokes the repair engine.
    """

    def emit(msg: str):
        if log_cb:
            asyncio.create_task(log_cb(msg))

    emit(f"▶️  Replay Engine: executing '{skill.capability}' ({len(skill.steps)} steps, v{skill.version})")
    emit(f"⚡ No LLM call — running cached Browser Skill directly")

    start = time.time()
    session_id = await browser.open_session(site.base_url)
    log_lines: list[str] = []
    extracted_result: str | None = None

    def log(msg: str):
        log_lines.append(msg)
        emit(msg)

    # Resolve {{placeholders}} before executing
    resolved_steps = browser.resolve_placeholders(skill.steps, user_context)

    try:
        for idx, step in enumerate(resolved_steps):
            log(f"[{idx + 1}/{len(resolved_steps)}] {step.get('action')} → {step.get('selector') or step.get('target', '')}")

            result = await browser.execute_step(session_id, step)

            if not result.success:
                elapsed = int((time.time() - start) * 1000)
                log(f"✗ Replay failed at step {idx + 1}: {result.error}")
                log(f"  Selector: {step.get('selector') or step.get('target')!r}")

                bump_fail(skill.id)
                log_run(SkillRun(
                    skill_id=skill.id,
                    site_id=site.id,
                    capability=skill.capability,
                    status="failed",
                    mode="replay",
                    duration_ms=elapsed,
                    detail=f"Step {idx + 1} failed: {result.error}",
                ))

                return RunResult(
                    status="failed",
                    mode="replay",
                    capability=skill.capability,
                    site_name=site.name,
                    detail=f"Replay failed at step {idx + 1}: {result.error}",
                    log_lines=log_lines,
                    duration_ms=elapsed,
                    # Carry the failing step index for repair engine
                    run_token=f"{skill.id}:{idx}",
                )

            if result.extracted:
                extracted_result = result.extracted
                log(f"  📄 Extracted: {result.extracted[:200]}")

        elapsed = int((time.time() - start) * 1000)
        log(f"✅ Replay complete in {elapsed}ms — capability: '{skill.capability}'")

        bump_success(skill.id)
        log_run(SkillRun(
            skill_id=skill.id,
            site_id=site.id,
            capability=skill.capability,
            status="success",
            mode="replay",
            duration_ms=elapsed,
            detail=extracted_result,
        ))

        return RunResult(
            status="success",
            mode="replay",
            capability=skill.capability,
            site_name=site.name,
            detail=extracted_result or f"'{skill.capability}' completed successfully",
            log_lines=log_lines,
            duration_ms=elapsed,
        )

    except Exception as e:
        elapsed = int((time.time() - start) * 1000)
        log(f"💥 Replay exception: {e}")
        bump_fail(skill.id)
        return RunResult(
            status="failed",
            mode="replay",
            capability=skill.capability,
            detail=str(e),
            log_lines=log_lines,
            duration_ms=elapsed,
        )

    finally:
        await browser.close_session(session_id)


async def replay_from_step(
    skill: BrowserSkill,
    site: Site,
    user_context: dict,
    from_step_idx: int,
    session_id: str,
    log_cb=None,
) -> RunResult:
    """
    Resume replay from a specific step index using an existing session.
    Used by the Repair Engine after patching failed steps.
    """
    def emit(msg: str):
        if log_cb:
            asyncio.create_task(log_cb(msg))

    start = time.time()
    log_lines: list[str] = []
    extracted_result: str | None = None

    def log(msg: str):
        log_lines.append(msg)
        emit(msg)

    resolved_steps = browser.resolve_placeholders(skill.steps, user_context)

    log(f"↩️  Retrying from step {from_step_idx + 1}...")

    for idx in range(from_step_idx, len(resolved_steps)):
        step = resolved_steps[idx]
        log(f"[{idx + 1}/{len(resolved_steps)}] {step.get('action')} → {step.get('selector') or step.get('target', '')}")

        result = await browser.execute_step(session_id, step)

        if not result.success:
            elapsed = int((time.time() - start) * 1000)
            log(f"✗ Still failing at step {idx + 1}: {result.error}")
            return RunResult(
                status="failed",
                mode="repair",
                capability=skill.capability,
                site_name=site.name,
                detail=f"Step {idx + 1} still failing after repair: {result.error}",
                log_lines=log_lines,
                duration_ms=elapsed,
            )

        if result.extracted:
            extracted_result = result.extracted

    elapsed = int((time.time() - start) * 1000)
    log(f"✅ Resumed replay succeeded in {elapsed}ms")

    bump_success(skill.id)
    log_run(SkillRun(
        skill_id=skill.id,
        site_id=site.id,
        capability=skill.capability,
        status="repaired",
        mode="repair",
        duration_ms=elapsed,
        detail=extracted_result,
    ))

    return RunResult(
        status="repaired",
        mode="repair",
        capability=skill.capability,
        site_name=site.name,
        detail=extracted_result or f"'{skill.capability}' completed after self-repair",
        log_lines=log_lines,
        duration_ms=elapsed,
    )
