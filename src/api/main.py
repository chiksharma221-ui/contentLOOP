"""
api/main.py
-----------
FastAPI service wrapping the LangGraph pipeline for the web dashboard.

Two-step job pattern rather than a single long-lived POST:
  1. POST /api/generate validates the request and starts the run in the
     background (see jobs.py), returning a job_id immediately.
  2. GET /api/generate/stream/{job_id} is what the browser's native
     EventSource actually connects to.

This split exists because EventSource can only issue GET requests -- it
has no way to attach a JSON body, so "submit form data AND stream the
response" can't be one request. The POST/GET split also means a page
refresh mid-run could theoretically reconnect to the same job_id (the
job survives independently of any one SSE connection), and multiple
formats selected in one submission share a single stream rather than
opening N parallel EventSource connections.

In production this process also serves the built React frontend (see
`_mount_frontend` at the bottom) so the whole app is one Render Web
Service -- no CORS, no second service to deploy/monitor.
"""

from __future__ import annotations

import os
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, field_validator

from src.api.jobs import start_job, stream_job
from src.formats import FORMAT_SPECS

app = FastAPI(title="Content Pipeline API", version="1.0.0")

# Permissive during local dev (Vite's dev server runs on a different
# port than FastAPI); in production the frontend is served from this
# same origin (see _mount_frontend), so CORS doesn't gate anything real
# there. Restrict via ALLOWED_ORIGINS if this is ever split into two
# services.
_allowed_origins = os.environ.get("ALLOWED_ORIGINS", "*")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"] if _allowed_origins == "*" else _allowed_origins.split(","),
    allow_methods=["*"],
    allow_headers=["*"],
)


_VALID_STRICTNESS = {"lenient", "standard", "strict"}


class GenerateRequest(BaseModel):
    topic: str = Field(..., min_length=1, max_length=500)
    user_provided_facts: str = Field("", max_length=2000)
    tone: str = Field("", max_length=200)
    formats: list[str] = Field(..., min_length=1, max_length=6)
    # "Advanced Agent Controls" on the dashboard. Bounded 1-3 to match
    # state.py's MIN_ALLOWED_REVISIONS/MAX_ALLOWED_REVISIONS -- Pydantic
    # rejects out-of-range values at the API boundary with a 422 rather
    # than silently clamping, so a frontend bug sending e.g. 10 fails loud
    # here instead of quietly doing something the UI didn't ask for.
    max_revisions: int = Field(3, ge=1, le=3)
    fact_check_strictness: str = Field("standard")

    @field_validator("topic", "user_provided_facts", "tone")
    @classmethod
    def _strip(cls, v: str) -> str:
        return v.strip()

    @field_validator("fact_check_strictness")
    @classmethod
    def _validate_strictness(cls, v: str) -> str:
        v = v.strip().lower()
        if v not in _VALID_STRICTNESS:
            raise ValueError(f"fact_check_strictness must be one of {sorted(_VALID_STRICTNESS)}, got {v!r}")
        return v

    @field_validator("formats")
    @classmethod
    def _dedupe_and_validate(cls, v: list[str]) -> list[str]:
        seen: list[str] = []
        for item in v:
            item = item.strip()
            if item and item not in seen:
                seen.append(item)
        if not seen:
            raise ValueError("at least one format is required")
        return seen


@app.post("/api/generate")
async def generate(req: GenerateRequest) -> dict:
    job_id = await start_job(
        topic=req.topic,
        user_provided_facts=req.user_provided_facts,
        tone=req.tone,
        formats=req.formats,
        max_revisions=req.max_revisions,
        fact_check_strictness=req.fact_check_strictness,
    )
    return {"job_id": job_id}


@app.get("/api/generate/stream/{job_id}")
async def generate_stream(job_id: str) -> StreamingResponse:
    return StreamingResponse(
        stream_job(job_id),
        media_type="text/event-stream",
        headers={
            # Disable proxy buffering (nginx-style reverse proxies,
            # including Render's) so SSE chunks flush immediately instead
            # of batching until some buffer threshold -- without this,
            # "live" streaming can arrive in one giant burst at the end.
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
            "Connection": "keep-alive",
        },
    )


@app.get("/api/formats")
async def list_formats() -> list[dict]:
    """Powers the dashboard's format checkboxes -- the curated presets,
    not an exhaustive list (the pipeline accepts any platform name via
    formats.py's generic fallback, but the UI only needs to advertise the
    hand-tuned ones plus an "Other" free-text option, which the frontend
    handles client-side).
    """
    return [
        {"key": key, "label": spec.label, "description": spec.ui_description}
        for key, spec in FORMAT_SPECS.items()
    ]


@app.get("/api/health")
async def health() -> dict:
    return {"status": "ok"}


def _mount_frontend() -> None:
    """Serve the built React app (web/dist) as a catch-all, mounted after
    every /api/* route above so those always win. A no-op if the frontend
    hasn't been built yet (e.g. running the API alone during backend
    development) -- StaticFiles would raise at import time if the
    directory didn't exist, so this is guarded rather than unconditional.
    """
    dist_dir = Path(__file__).resolve().parent.parent.parent / "web" / "dist"
    if dist_dir.is_dir():
        app.mount("/", StaticFiles(directory=str(dist_dir), html=True), name="frontend")


_mount_frontend()
