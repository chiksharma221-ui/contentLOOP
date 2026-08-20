"""
api/jobs.py
-----------
Bridges the synchronous, blocking `graph.py` pipeline (already tested via
the CLI and the dry-run suite) to an async SSE stream, without rewriting
any node/graph code to be async.

Design: one "job" = one dashboard submission, which may cover several
formats (LinkedIn, blog, ...) at once. Each format runs the *same*
compiled graph (`src.graph.app`) in its own worker thread via
`asyncio.to_thread` -- `app.stream()` is a synchronous generator, so it
can't run directly on the event loop without blocking every other
request. Each worker thread pushes JSON-serializable events into one
`asyncio.Queue` per job (thread-safe via `loop.call_soon_threadsafe`,
the standard pattern for a worker thread to hand data back to asyncio);
the SSE endpoint just drains that queue and formats each event as an
`event: <type>\\ndata: <json>\\n\\n` chunk.

No persistent store, no Redis: jobs live in an in-memory dict for the
lifetime of the process. That's a deliberate scope cut for a
single-instance Render deployment -- see DEPLOYMENT.md for the note on
what'd need to change (Redis-backed pub/sub, most likely) to run this
behind more than one instance.
"""

from __future__ import annotations

import asyncio
import json
import time
import uuid
from dataclasses import dataclass, field
from typing import AsyncIterator

from src.formats import format_spec
from src.graph import _RECURSION_LIMIT, app as pipeline_app
from src.nodes import RATE_LIMIT_ERROR_PREFIX
from src.state import create_initial_state, qa_passed
from src.telemetry import summarize_telemetry

# How long a finished job's queue is kept around before eviction, in case
# the client's EventSource reconnects after a network blip. Not a full
# resume mechanism -- just enough slack to survive a brief disconnect.
_JOB_RETENTION_SECONDS = 300


@dataclass
class Job:
    id: str
    queue: "asyncio.Queue[dict]" = field(default_factory=asyncio.Queue)
    loop: asyncio.AbstractEventLoop | None = None
    created_at: float = field(default_factory=time.monotonic)
    done: bool = False


_JOBS: dict[str, Job] = {}


def _push(job: Job, event: dict) -> None:
    """Enqueue `event` from whatever thread is running the format's graph.

    `call_soon_threadsafe` is required here, not a plain `queue.put`:
    `asyncio.Queue` is NOT thread-safe on its own, only safe to touch
    from the event loop thread. This schedules the actual `put_nowait`
    to run on the loop, from whichever worker thread called `_push`.
    """
    assert job.loop is not None
    job.loop.call_soon_threadsafe(job.queue.put_nowait, event)


def _node_detail(node_name: str, partial: dict) -> dict:
    """Small, node-specific summary attached to a `node_complete` event so
    the dashboard's live log feed can say something real ("2 issues
    found", "3 sources") instead of a generic "node finished" line --
    without shipping the full verdict/state mid-run. Built straight from
    `partial`, the exact dict the node function returned this step, so it
    can never drift out of sync with what actually happened.
    """
    if node_name == "researcher_node":
        return {"sources_count": len(partial.get("sources", []))}
    if node_name == "fact_checker_node":
        history = partial.get("fact_check_history", [])
        passed = history[-1]["is_accurate"] if history else partial.get("fact_check_passed")
        return {"passed": passed, "issues_count": len(partial.get("feedback", []))}
    if node_name == "editor_node":
        return {"approved": partial.get("editor_approved"), "issues_count": len(partial.get("feedback", []))}
    return {}


def _run_format(
    job: Job,
    content_format: str,
    topic: str,
    user_provided_facts: str,
    tone: str,
    max_revisions: int,
    fact_check_strictness: str,
) -> None:
    """Runs synchronously inside a worker thread (one per selected
    format, via `asyncio.to_thread` in `start_job`). Mirrors graph.py's
    `run_pipeline`, but pushes SSE-bound events instead of printing to a
    Rich console.
    """
    label = format_spec(content_format).label
    _push(job, {"type": "format_start", "format": content_format, "label": label})

    try:
        initial_state = create_initial_state(
            topic,
            content_format=content_format,
            user_provided_facts=user_provided_facts,
            tone=tone,
            max_revisions=max_revisions,
            fact_check_strictness=fact_check_strictness,
        )
        final_state = initial_state

        stream = pipeline_app.stream(
            initial_state,
            stream_mode=["updates", "values"],
            config={"recursion_limit": _RECURSION_LIMIT},
        )
        for mode, chunk in stream:
            if mode == "values":
                final_state = chunk
                continue
            for node_name, partial in chunk.items():
                records = [r for recs in partial.get("telemetry", {}).values() for r in recs]
                rate_limited = any(
                    (r.get("error") or "").startswith(RATE_LIMIT_ERROR_PREFIX) for r in records
                )
                # Whether every LLM call this node made on this pass
                # succeeded. Distinct from the format's overall
                # approved/stopped status -- this is what lets the
                # dashboard color an individual pipeline stage red instead
                # of claiming "done" for a node that actually errored out
                # (e.g. every attempt hit a rate limit).
                node_success = all(r.get("success", True) for r in records) if records else True
                _push(
                    job,
                    {
                        "type": "node_complete",
                        "format": content_format,
                        "node": node_name,
                        "telemetry": records,
                        "rate_limited": rate_limited,
                        "success": node_success,
                        "detail": _node_detail(node_name, partial),
                    },
                )

        status = "approved" if qa_passed(final_state) else "stopped"
        _push(
            job,
            {
                "type": "format_complete",
                "format": content_format,
                "label": label,
                "status": status,
                "draft": final_state["current_draft"],
                "revision_count": final_state["revision_count"],
                "telemetry": summarize_telemetry(final_state),
                # Audit Trail tab material: what the Researcher actually
                # pulled and what each fact-check pass found, across every
                # revision cycle -- not just the final verdict.
                "research_notes": final_state.get("research_notes", ""),
                "sources": final_state.get("sources", []),
                "fact_check_history": final_state.get("fact_check_history", []),
            },
        )
    except Exception as exc:  # noqa: BLE001 -- a whole-format crash still
        # has to reach the client as a distinct event, not silently hang
        # its part of the UI forever.
        _push(
            job,
            {
                "type": "format_error",
                "format": content_format,
                "label": label,
                "message": f"{type(exc).__name__}: {exc}",
            },
        )


async def start_job(
    *,
    topic: str,
    user_provided_facts: str,
    tone: str,
    formats: list[str],
    max_revisions: int = 3,
    fact_check_strictness: str = "standard",
) -> str:
    """Create a job, kick off one worker thread per format, and return
    the job_id immediately -- the actual pipeline runs happen in the
    background while the caller (the POST /api/generate handler) returns
    right away, and the client connects to the SSE endpoint to watch it.
    """
    job_id = str(uuid.uuid4())
    job = Job(id=job_id, loop=asyncio.get_running_loop())
    _JOBS[job_id] = job

    async def _runner() -> None:
        try:
            await asyncio.gather(
                *(
                    asyncio.to_thread(
                        _run_format,
                        job,
                        fmt,
                        topic,
                        user_provided_facts,
                        tone,
                        max_revisions,
                        fact_check_strictness,
                    )
                    for fmt in formats
                )
            )
        finally:
            _push(job, {"type": "job_complete"})
            job.done = True

    asyncio.create_task(_runner())
    return job_id


def _sse_event(event: dict) -> str:
    return f"event: {event['type']}\ndata: {json.dumps(event)}\n\n"


async def stream_job(job_id: str) -> AsyncIterator[str]:
    """SSE body generator for GET /api/generate/stream/{job_id}.

    Drains the job's queue and yields each event as an SSE-formatted
    chunk until `job_complete`, then evicts the job. If `job_id` is
    unknown (typo, or the job already finished and was evicted), yields
    a single `error` event instead of hanging -- the frontend's
    EventSource `onerror` handler treats an immediately-closed stream the
    same way either way.
    """
    job = _JOBS.get(job_id)
    if job is None:
        yield _sse_event({"type": "error", "message": f"unknown or expired job_id: {job_id}"})
        return

    try:
        while True:
            event = await job.queue.get()
            yield _sse_event(event)
            if event.get("type") == "job_complete":
                break
    finally:
        _JOBS.pop(job_id, None)


def _evict_stale_jobs() -> None:
    """Best-effort cleanup for jobs whose SSE stream was never consumed
    (client navigated away before connecting). Call periodically from a
    background task in main.py's lifespan -- not critical-path, just
    keeps the in-memory dict from growing unbounded over a long-running
    process.
    """
    now = time.monotonic()
    stale = [
        job_id
        for job_id, job in _JOBS.items()
        if job.done and (now - job.created_at) > _JOB_RETENTION_SECONDS
    ]
    for job_id in stale:
        _JOBS.pop(job_id, None)
