"""
intent_router.py — Parses free-text user input into (site_id, capability).

Uses LLMClient to classify against the site's existing capability list,
or proposes a new canonical capability name if none fit.
"""
from __future__ import annotations

from app.llm_client import LLMClient
from app.models import IntentResult, Site
from app.skill_registry import get_all_sites, get_skills_for_site

_llm = LLMClient()

# The single "active" site for MVP (the sandbox).
# For v1 we don't do multi-site disambiguation.
_DEFAULT_SITE_NAME = "EduPortal"
_DEFAULT_SITE_URL = "http://localhost:8080"

SYSTEM_PROMPT = """You are an intent classifier for a browser automation system called Sarathi.
Given a user's spoken or typed request and a list of already-known capabilities for the target website,
decide whether the request matches an existing capability, or requires discovering a new one.

Rules:
- capability names must be snake_case (e.g. view_attendance, pay_bill, check_result)
- is_new = false if the request clearly maps to an existing capability
- is_new = true if this is genuinely a new action not covered by any existing capability
- is_sensitive_guess = true if the action involves paying, submitting, deleting, sending, or confirming something irreversible

Respond ONLY with valid JSON — no prose, no markdown fences:
{"capability": "<snake_case_name>", "is_new": true|false, "is_sensitive_guess": true|false}"""


def route_intent(user_text: str) -> IntentResult:
    """
    Map free-text user input to (site_id, capability, is_new).

    For MVP: always targets the single default sandbox site.
    """
    from app.skill_registry import get_or_create_site

    # Get or create the sandbox site row
    site = get_or_create_site(_DEFAULT_SITE_NAME, _DEFAULT_SITE_URL)

    # Get existing capabilities for this site
    existing_skills = get_skills_for_site(site.id)
    existing_caps = [s.capability for s in existing_skills]

    user_prompt = (
        f'USER REQUEST: "{user_text}"\n'
        f"KNOWN CAPABILITIES: {existing_caps if existing_caps else '(none yet)'}"
    )

    result = _llm.complete(
        system_prompt=SYSTEM_PROMPT,
        user_prompt=user_prompt,
        json_mode=True,
    )

    capability = result.get("capability", "unknown_action")
    is_new = result.get("is_new", True)
    is_sensitive = result.get("is_sensitive_guess", False)

    # Validate capability name — strip bad chars
    capability = capability.lower().replace(" ", "_").replace("-", "_")

    return IntentResult(
        site_id=site.id,
        capability=capability,
        is_new=is_new,
        is_sensitive_guess=is_sensitive,
    )


def get_default_site() -> Site:
    from app.skill_registry import get_or_create_site
    return get_or_create_site(_DEFAULT_SITE_NAME, _DEFAULT_SITE_URL)
