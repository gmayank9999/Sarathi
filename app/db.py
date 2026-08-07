"""
db.py — Supabase client initialisation
Single shared client instance for all modules.
Works with new sb_secret_ key format (supabase 2.x).
"""
from supabase import create_client, Client
from app.config import SUPABASE_URL, SUPABASE_SERVICE_KEY

_client: Client | None = None


def get_db() -> Client:
    global _client
    if _client is None:
        # Strip trailing /rest/v1/ from URL if user pasted it from the dashboard
        url = SUPABASE_URL.rstrip("/")
        if url.endswith("/rest/v1"):
            url = url[: -len("/rest/v1")]
        _client = create_client(url, SUPABASE_SERVICE_KEY)
    return _client
