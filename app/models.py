"""
models.py — Pydantic models for Sarathi requests, responses, and internal types.
"""
from __future__ import annotations
from datetime import datetime
from typing import Any, Literal, Optional
from pydantic import BaseModel, Field


# ---------------------------------------------------------------------------
# Database row shapes (mirrors the Supabase schema)
# ---------------------------------------------------------------------------

class Site(BaseModel):
    id: str
    name: str
    base_url: str
    created_at: Optional[datetime] = None


class BrowserSkill(BaseModel):
    id: str
    site_id: str
    capability: str
    is_sensitive: bool = False
    steps: list[dict[str, Any]]
    version: int = 1
    last_verified: Optional[datetime] = None
    success_count: int = 0
    fail_count: int = 0
    repair_count: int = 0
    created_at: Optional[datetime] = None


class SkillRun(BaseModel):
    id: Optional[str] = None
    skill_id: Optional[str] = None
    site_id: Optional[str] = None
    capability: str
    status: Literal["success", "failed", "repaired"]
    mode: Literal["replay", "explore", "repair"]
    duration_ms: Optional[int] = None
    detail: Optional[str] = None


# ---------------------------------------------------------------------------
# API request / response models
# ---------------------------------------------------------------------------

class CommandRequest(BaseModel):
    text: str = Field(..., description="The user's spoken or typed command")
    user_id: str = Field(default="demo_user", description="Demo user identifier")


class ConfirmRequest(BaseModel):
    run_token: str = Field(..., description="Token identifying the paused run")
    approved: bool = Field(..., description="True = proceed, False = cancel")


class RunResult(BaseModel):
    status: Literal["success", "failed", "repaired", "awaiting_confirmation"]
    mode: Literal["replay", "explore", "repair", "pending"]
    capability: str
    site_name: str = ""
    detail: Optional[str] = None
    log_lines: list[str] = Field(default_factory=list)
    duration_ms: Optional[int] = None
    run_token: Optional[str] = None          # set when awaiting_confirmation
    confirmation_prompt: Optional[str] = None  # human-readable "about to do X" text


class IntentResult(BaseModel):
    site_id: str
    capability: str
    is_new: bool
    is_sensitive_guess: bool = False


class DashboardStats(BaseModel):
    skills_learned: int = 0
    replays_run: int = 0
    repairs_triggered: int = 0
    avg_replay_ms: Optional[float] = None


class SkillSummary(BaseModel):
    id: str
    site_name: str
    capability: str
    version: int
    success_count: int
    fail_count: int
    repair_count: int
    last_verified: Optional[datetime] = None
    is_sensitive: bool = False
