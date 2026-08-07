"""
config.py — Sarathi configuration
Loads environment variables and validates required ones at startup.
"""
import os
from dotenv import load_dotenv

load_dotenv()


def _require(key: str) -> str:
    val = os.getenv(key)
    if not val:
        raise RuntimeError(
            f"[Sarathi] Missing required environment variable: {key}\n"
            f"Copy .env.example to .env and fill in the value."
        )
    return val


# LLM
GROQ_API_KEY: str = _require("GROQ_API_KEY")
GROQ_MODEL: str = os.getenv("GROQ_MODEL", "llama-3.3-70b-versatile")

# Supabase
SUPABASE_URL: str = _require("SUPABASE_URL")
SUPABASE_SERVICE_KEY: str = _require("SUPABASE_SERVICE_KEY")

# Sandbox / demo
SANDBOX_BASE_URL: str = os.getenv("SANDBOX_BASE_URL", "http://localhost:8080")
SANDBOX_SITE_PORT: int = int(os.getenv("SANDBOX_SITE_PORT", "8080"))

# App
APP_PORT: int = int(os.getenv("APP_PORT", "8000"))
DEBUG: bool = os.getenv("DEBUG", "false").lower() == "true"

# Demo credentials (sandbox site only — never real accounts)
DEMO_USERNAME: str = os.getenv("DEMO_USERNAME", "student")
DEMO_PASSWORD: str = os.getenv("DEMO_PASSWORD", "demo123")
