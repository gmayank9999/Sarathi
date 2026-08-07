"""
sensitive_gate.py — Human confirmation gate for destructive/payment actions.

When a Browser Skill is marked is_sensitive=True, the run PAUSES before
executing its final action steps and returns status='awaiting_confirmation'
with a human-readable prompt.

Only on POST /confirm with approved=True does the action proceed.
This satisfies the hackathon's mandatory human-approval hard rule.
"""
from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from typing import Any

from app.models import BrowserSkill, RunResult, Site


@dataclass
class PendingRun:
    """In-memory record of a paused sensitive run."""
    run_token: str
    skill: BrowserSkill
    site: Site
    user_context: dict
    # Index of the step to execute on approval
    # (all steps up to this point have already been executed in the live session)
    resume_from_step: int
    session_id: str
    log_lines: list[str] = field(default_factory=list)
    extracted_context: dict = field(default_factory=dict)


# In-memory store: run_token -> PendingRun
_pending: dict[str, PendingRun] = {}


def requires_confirmation(skill: BrowserSkill) -> bool:
    return skill.is_sensitive


def build_confirmation_prompt(skill: BrowserSkill, extracted_context: dict) -> str:
    """
    Build a human-readable description of what's about to happen.
    Never a generic 'confirm?' — always includes specific details.
    """
    cap = skill.capability

    if "pay" in cap or "bill" in cap:
        amount = extracted_context.get("amount", extracted_context.get("bill_amount", "unknown amount"))
        return (
            f"⚠️ This will PAY {amount} on behalf of {extracted_context.get('user', 'the demo account')}.\n"
            f"Site: {extracted_context.get('site_name', skill.capability)}\n"
            f"Action: {skill.capability.replace('_', ' ').title()}\n\n"
            f"Do you want to proceed?"
        )
    elif "submit" in cap or "form" in cap:
        return (
            f"⚠️ This will SUBMIT a form on {extracted_context.get('site_name', 'the site')}.\n"
            f"Action: {skill.capability.replace('_', ' ').title()}\n\n"
            f"Do you want to proceed?"
        )
    elif "delete" in cap or "remove" in cap:
        return (
            f"⚠️ This will permanently DELETE data.\n"
            f"Action: {skill.capability.replace('_', ' ').title()}\n\n"
            f"This cannot be undone. Proceed?"
        )
    else:
        return (
            f"⚠️ This action requires your confirmation.\n"
            f"About to perform: {skill.capability.replace('_', ' ').title()}\n\n"
            f"Do you want to proceed?"
        )


def create_pending_run(
    skill: BrowserSkill,
    site: Site,
    user_context: dict,
    resume_from_step: int,
    session_id: str,
    log_lines: list[str],
    extracted_context: dict,
) -> str:
    """Register a paused run and return its run_token."""
    token = str(uuid.uuid4())
    _pending[token] = PendingRun(
        run_token=token,
        skill=skill,
        site=site,
        user_context=user_context,
        resume_from_step=resume_from_step,
        session_id=session_id,
        log_lines=list(log_lines),
        extracted_context=extracted_context,
    )
    return token


def pop_pending_run(run_token: str) -> PendingRun | None:
    """Retrieve and remove a pending run (used when /confirm is called)."""
    return _pending.pop(run_token, None)
