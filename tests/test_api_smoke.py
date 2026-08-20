"""
Smoke test for the FastAPI backend (api/main.py, api/jobs.py), run
in-process against a mocked LLM -- no real Gemini calls, no real network,
just verifying the POST -> job_id -> SSE stream plumbing actually works:
multiple formats run concurrently, events arrive multiplexed by format,
and a job_complete event terminates the stream.
"""

from __future__ import annotations

import asyncio
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("GOOGLE_API_KEY", "test-key-not-real")

import json
from unittest.mock import patch

import httpx

from src.schemas import EditorVerdict, FactCheckVerdict


class _FakeMessage:
    def __init__(self, content=""):
        self.content = content
        self.tool_calls = []
        self.usage_metadata = {"input_tokens": 10, "output_tokens": 5, "total_tokens": 15}


class _FakeStructured:
    def __init__(self, parsed):
        self._parsed = parsed

    def invoke(self, messages):
        return {"raw": _FakeMessage(content="{}"), "parsed": self._parsed}


class _InstantApproveLLM:
    """Everything passes first try -- fastest path through the graph, one
    writer/fact_checker/editor cycle per format."""

    def bind_tools(self, tools):
        return self

    def invoke(self, messages):
        return _FakeMessage(content="Fake research notes or draft text.")

    def with_structured_output(self, schema, include_raw=False):
        if schema is FactCheckVerdict:
            return _FakeStructured(FactCheckVerdict(is_accurate=True, corrections=[], confidence=0.9))
        if schema is EditorVerdict:
            return _FakeStructured(EditorVerdict(approved=True, issues=[]))
        raise AssertionError(f"unexpected schema {schema}")


async def run() -> None:
    from src.api.main import app

    with patch("src.nodes.get_llm", return_value=_InstantApproveLLM()):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            # health check
            r = await client.get("/api/health")
            assert r.status_code == 200 and r.json() == {"status": "ok"}
            print("OK: /api/health")

            # formats list
            r = await client.get("/api/formats")
            assert r.status_code == 200
            keys = {f["key"] for f in r.json()}
            assert {"linkedin", "twitter", "blog"} <= keys, keys
            print(f"OK: /api/formats -> {sorted(keys)}")

            # bad request: no formats
            r = await client.post("/api/generate", json={"topic": "x", "formats": []})
            assert r.status_code == 422, r.text
            print("OK: /api/generate rejects empty formats list (422)")

            # real submission: two formats in one job
            r = await client.post(
                "/api/generate",
                json={
                    "topic": "competitive programming journey",
                    "user_provided_facts": "Codeforces Expert, rating 1847",
                    "tone": "casual, for fellow students",
                    "formats": ["linkedin", "twitter"],
                },
            )
            assert r.status_code == 200, r.text
            job_id = r.json()["job_id"]
            print(f"OK: POST /api/generate -> job_id={job_id}")

            events = []
            async with client.stream("GET", f"/api/generate/stream/{job_id}") as resp:
                assert resp.status_code == 200
                assert resp.headers["content-type"].startswith("text/event-stream")
                buffer = ""
                async for chunk in resp.aiter_text():
                    buffer += chunk
                    while "\n\n" in buffer:
                        raw_event, buffer = buffer.split("\n\n", 1)
                        data_lines = [
                            line[len("data: "):] for line in raw_event.splitlines() if line.startswith("data: ")
                        ]
                        if data_lines:
                            events.append(json.loads(data_lines[0]))
                    if events and events[-1].get("type") == "job_complete":
                        break

    types_seen = [e["type"] for e in events]
    print(f"OK: received {len(events)} SSE events: {types_seen}")

    assert "job_complete" in types_seen
    format_starts = {e["format"] for e in events if e["type"] == "format_start"}
    assert format_starts == {"linkedin", "twitter"}, format_starts

    completions = {e["format"]: e for e in events if e["type"] == "format_complete"}
    assert set(completions) == {"linkedin", "twitter"}
    for fmt, ev in completions.items():
        assert ev["status"] == "approved", (fmt, ev)
        assert ev["draft"], (fmt, "empty draft")
        assert ev["telemetry"]["total"]["calls"] > 0

    node_events = [e for e in events if e["type"] == "node_complete"]
    assert len(node_events) >= 8  # >= 4 nodes x 2 formats

    print("\nALL API SMOKE TESTS PASSED")


if __name__ == "__main__":
    asyncio.run(run())
