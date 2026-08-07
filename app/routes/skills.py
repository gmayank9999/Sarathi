"""
routes/skills.py — GET /skills
Lists all known Browser Skills for the dashboard's "what I already know" view.
"""
from fastapi import APIRouter
from app.skill_registry import list_all_skills_with_site
from app.models import SkillSummary

router = APIRouter()


@router.get("/skills", response_model=list[SkillSummary])
def list_skills():
    """Return all known Browser Skills with site name and stats."""
    return list_all_skills_with_site()
