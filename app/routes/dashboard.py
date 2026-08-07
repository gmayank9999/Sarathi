"""
routes/dashboard.py — GET /dashboard/stats
Returns aggregate counters for the live dashboard strip.
"""
from fastapi import APIRouter
from app.skill_registry import get_dashboard_stats
from app.models import DashboardStats

router = APIRouter()


@router.get("/dashboard/stats", response_model=DashboardStats)
def dashboard_stats():
    """Aggregate stats: skills learned, replays run, repairs, avg speed."""
    return get_dashboard_stats()
