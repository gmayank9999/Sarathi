"""
main.py — Sarathi FastAPI application entrypoint.
Registers all routes, configures CORS for the frontend, serves static files.
"""
from __future__ import annotations

import sys
import asyncio

if sys.platform == "win32":
    asyncio.set_event_loop_policy(asyncio.WindowsProactorEventLoopPolicy())

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse
import os

from app.routes.command import router as command_router
from app.routes.confirm import router as confirm_router
from app.routes.skills import router as skills_router
from app.routes.dashboard import router as dashboard_router

app = FastAPI(
    title="Sarathi",
    description="Teach once. Replay forever. Repair automatically.",
    version="1.0.0",
)

# CORS — allow the frontend (served from the same host or different port in dev)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Register API routes
app.include_router(command_router)
app.include_router(confirm_router)
app.include_router(skills_router)
app.include_router(dashboard_router)

# Serve the frontend as static files
FRONTEND_DIR = os.path.join(os.path.dirname(__file__), "..", "frontend")
if os.path.exists(FRONTEND_DIR):
    app.mount("/", StaticFiles(directory=FRONTEND_DIR, html=True), name="frontend")


@app.get("/health")
def health():
    return {"status": "ok", "service": "sarathi"}


if __name__ == "__main__":
    import uvicorn
    from app.config import APP_PORT, DEBUG
    uvicorn.run("app.main:app", host="0.0.0.0", port=APP_PORT, reload=DEBUG)
