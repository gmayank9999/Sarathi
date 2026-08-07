"""
skill_registry.py — CRUD wrapper over the browser_skills and sites tables.
All Supabase queries go through this module.
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Optional

from app.db import get_db
from app.models import BrowserSkill, Site, SkillRun, DashboardStats, SkillSummary


# ---------------------------------------------------------------------------
# Sites
# ---------------------------------------------------------------------------

def get_all_sites() -> list[Site]:
    db = get_db()
    resp = db.table("sites").select("*").execute()
    return [Site(**row) for row in (resp.data or [])]


def get_or_create_site(name: str, base_url: str) -> Site:
    db = get_db()
    resp = db.table("sites").select("*").eq("base_url", base_url).execute()
    if resp.data:
        return Site(**resp.data[0])
    insert = db.table("sites").insert({"name": name, "base_url": base_url}).execute()
    return Site(**insert.data[0])


# ---------------------------------------------------------------------------
# Browser Skills
# ---------------------------------------------------------------------------

def get_skill(site_id: str, capability: str) -> Optional[BrowserSkill]:
    db = get_db()
    resp = (
        db.table("browser_skills")
        .select("*")
        .eq("site_id", site_id)
        .eq("capability", capability)
        .execute()
    )
    if resp.data:
        return BrowserSkill(**resp.data[0])
    return None


def get_skills_for_site(site_id: str) -> list[BrowserSkill]:
    db = get_db()
    resp = db.table("browser_skills").select("*").eq("site_id", site_id).execute()
    return [BrowserSkill(**row) for row in (resp.data or [])]


def save_skill(
    site_id: str,
    capability: str,
    steps: list[dict],
    is_sensitive: bool = False,
) -> BrowserSkill:
    """Insert or update a Browser Skill row."""
    db = get_db()

    # Check if exists
    existing = get_skill(site_id, capability)

    now = datetime.now(timezone.utc).isoformat()

    if existing:
        new_version = existing.version + 1
        update = {
            "steps": steps,
            "is_sensitive": is_sensitive,
            "version": new_version,
            "last_verified": now,
        }
        resp = (
            db.table("browser_skills")
            .update(update)
            .eq("id", existing.id)
            .execute()
        )
        return BrowserSkill(**resp.data[0])
    else:
        insert = {
            "site_id": site_id,
            "capability": capability,
            "steps": steps,
            "is_sensitive": is_sensitive,
            "version": 1,
            "last_verified": now,
        }
        resp = db.table("browser_skills").insert(insert).execute()
        return BrowserSkill(**resp.data[0])


def bump_success(skill_id: str) -> None:
    db = get_db()
    skill = db.table("browser_skills").select("success_count").eq("id", skill_id).execute()
    if skill.data:
        current = skill.data[0]["success_count"]
        db.table("browser_skills").update({"success_count": current + 1, "last_verified": datetime.now(timezone.utc).isoformat()}).eq("id", skill_id).execute()


def bump_fail(skill_id: str) -> None:
    db = get_db()
    skill = db.table("browser_skills").select("fail_count").eq("id", skill_id).execute()
    if skill.data:
        current = skill.data[0]["fail_count"]
        db.table("browser_skills").update({"fail_count": current + 1}).eq("id", skill_id).execute()


def bump_repair(skill_id: str) -> None:
    db = get_db()
    skill = db.table("browser_skills").select("repair_count").eq("id", skill_id).execute()
    if skill.data:
        current = skill.data[0]["repair_count"]
        db.table("browser_skills").update({"repair_count": current + 1}).eq("id", skill_id).execute()


def list_all_skills_with_site() -> list[SkillSummary]:
    db = get_db()
    resp = db.table("browser_skills").select("*, sites(name)").execute()
    results = []
    for row in (resp.data or []):
        site_name = row.get("sites", {}).get("name", "unknown") if isinstance(row.get("sites"), dict) else "unknown"
        results.append(SkillSummary(
            id=row["id"],
            site_name=site_name,
            capability=row["capability"],
            version=row["version"],
            success_count=row["success_count"],
            fail_count=row["fail_count"],
            repair_count=row["repair_count"],
            last_verified=row.get("last_verified"),
            is_sensitive=row.get("is_sensitive", False),
        ))
    return results


# ---------------------------------------------------------------------------
# Skill Runs (logging every execution for the dashboard)
# ---------------------------------------------------------------------------

def log_run(run: SkillRun) -> None:
    db = get_db()
    payload = {
        "skill_id": run.skill_id,
        "site_id": run.site_id,
        "capability": run.capability,
        "status": run.status,
        "mode": run.mode,
        "duration_ms": run.duration_ms,
        "detail": run.detail,
    }
    db.table("skill_runs").insert(payload).execute()


# ---------------------------------------------------------------------------
# Dashboard aggregates
# ---------------------------------------------------------------------------

def get_dashboard_stats() -> DashboardStats:
    db = get_db()

    skills_resp = db.table("browser_skills").select("id", count="exact").execute()
    skills_learned = skills_resp.count or 0

    runs_resp = db.table("skill_runs").select("mode, status, duration_ms").execute()
    runs = runs_resp.data or []

    replays = [r for r in runs if r["mode"] == "replay" and r["status"] == "success"]
    repairs = [r for r in runs if r["mode"] == "repair"]

    durations = [r["duration_ms"] for r in replays if r.get("duration_ms")]
    avg_ms = round(sum(durations) / len(durations), 1) if durations else None

    return DashboardStats(
        skills_learned=skills_learned,
        replays_run=len(replays),
        repairs_triggered=len(repairs),
        avg_replay_ms=avg_ms,
    )
