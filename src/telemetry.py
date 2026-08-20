"""
telemetry.py
------------
Small, pure helpers shared by every node in nodes.py to turn "I just made
an LLM call" into a `NodeExecutionRecord` (see state.py) without each node
reimplementing timing/token-extraction by hand.

Deliberately NOT a decorator wrapping whole node functions: several nodes
(the Researcher's tool-calling loop) make more than one LLM call per
invocation, each of which should produce its own record. A per-call
context manager composes better than a per-node decorator for that case.
"""

from __future__ import annotations

import time
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Iterator

from src.state import NodeExecutionRecord, TokenUsage


@dataclass
class _CallTimer:
    """Mutable scratch space filled in by the `timed_llm_call` context body."""

    started_at: str
    model: str = "unknown"
    token_usage: TokenUsage = field(default_factory=dict)
    error: str | None = None
    _t0: float = field(default_factory=time.monotonic, repr=False)
    _frozen_elapsed_ms: float | None = field(default=None, repr=False)

    def elapsed_ms(self) -> float:
        """Elapsed time in ms. Returns the frozen value captured when the
        owning `timed_llm_call` context exited, if available, rather than
        recomputing against "now" -- callers may build the record slightly
        after the `with` block closes, and that gap shouldn't count as
        part of the LLM call's latency.
        """
        if self._frozen_elapsed_ms is not None:
            return self._frozen_elapsed_ms
        return (time.monotonic() - self._t0) * 1000

    def _freeze(self) -> None:
        self._frozen_elapsed_ms = (time.monotonic() - self._t0) * 1000


def extract_token_usage(message) -> TokenUsage:
    """Pull normalized prompt/completion/total tokens off a LangChain
    `AIMessage`. Gemini responses (via langchain-google-genai) populate
    `usage_metadata` with `input_tokens`/`output_tokens`/`total_tokens`;
    this normalizes that into our own `TokenUsage` shape so nothing
    downstream needs to know the provider-specific field names.
    """
    usage_metadata = getattr(message, "usage_metadata", None)
    if not usage_metadata:
        return TokenUsage()
    prompt = usage_metadata.get("input_tokens", 0) or 0
    completion = usage_metadata.get("output_tokens", 0) or 0
    total = usage_metadata.get("total_tokens", prompt + completion) or (prompt + completion)
    return TokenUsage(prompt_tokens=prompt, completion_tokens=completion, total_tokens=total)


def merge_token_usage(a: TokenUsage, b: TokenUsage) -> TokenUsage:
    """Sum two `TokenUsage` dicts. Used when a node makes multiple LLM
    calls in one invocation and wants a single rolled-up figure in
    addition to (not instead of) the per-call records.
    """
    return TokenUsage(
        prompt_tokens=a.get("prompt_tokens", 0) + b.get("prompt_tokens", 0),
        completion_tokens=a.get("completion_tokens", 0) + b.get("completion_tokens", 0),
        total_tokens=a.get("total_tokens", 0) + b.get("total_tokens", 0),
    )


@contextmanager
def timed_llm_call(model: str) -> Iterator[_CallTimer]:
    """Context manager around a single LLM invocation.

    Usage::

        with timed_llm_call(llm.model) as t:
            response = llm.invoke(messages)
            t.token_usage = extract_token_usage(response)

        record = t.to_record(cycle=state["revision_count"])

    If the body raises, the timer still captures elapsed time and the
    exception's message, and `to_record(success=False, ...)` reflects
    that -- callers should catch around `with timed_llm_call(...)` if they
    want to recover rather than propagate.
    """
    timer = _CallTimer(started_at=datetime.now(timezone.utc).isoformat(), model=model)
    try:
        yield timer
    except Exception as exc:
        timer.error = f"{type(exc).__name__}: {exc}"
        raise
    finally:
        timer._freeze()


def build_record(timer: _CallTimer, *, cycle: int) -> NodeExecutionRecord:
    """Turn a completed `_CallTimer` into a `NodeExecutionRecord`."""
    return NodeExecutionRecord(
        cycle=cycle,
        started_at=timer.started_at,
        latency_ms=round(timer.elapsed_ms(), 2),
        token_usage=timer.token_usage,
        model=timer.model,
        success=timer.error is None,
        error=timer.error,
    )


def summarize_telemetry(state) -> dict:
    """Aggregate `state["telemetry"]` into per-node and grand-total token/
    latency/failure figures.

    Shared by graph.py's CLI summary table and api/jobs.py's SSE
    `format_complete` event, so the two surfaces (terminal, dashboard)
    can't drift apart on what "total tokens" or "failures" means -- one
    aggregation, two presentations.
    """
    per_node: dict[str, dict] = {}
    total = {
        "calls": 0,
        "failures": 0,
        "prompt_tokens": 0,
        "completion_tokens": 0,
        "total_tokens": 0,
        "latency_ms": 0.0,
    }

    for node_name, records in state["telemetry"].items():
        prompt = sum(r["token_usage"].get("prompt_tokens", 0) for r in records)
        completion = sum(r["token_usage"].get("completion_tokens", 0) for r in records)
        total_tokens = sum(r["token_usage"].get("total_tokens", 0) for r in records)
        latency = sum(r["latency_ms"] for r in records)
        failures = sum(1 for r in records if not r["success"])

        # Most recent error message for this node, if any -- lets a caller
        # (the dashboard) show *why* a node failed rather than just a
        # failure count. `reversed` so a later success doesn't hide an
        # earlier failure's message; we want the last thing that actually
        # went wrong, which is most relevant to "why is there no draft."
        last_error = next((r["error"] for r in reversed(records) if r["error"]), None)

        per_node[node_name] = {
            "calls": len(records),
            "failures": failures,
            "prompt_tokens": prompt,
            "completion_tokens": completion,
            "total_tokens": total_tokens,
            "latency_ms": round(latency, 2),
            "last_error": last_error,
        }

        total["calls"] += len(records)
        total["failures"] += failures
        total["prompt_tokens"] += prompt
        total["completion_tokens"] += completion
        total["total_tokens"] += total_tokens
        total["latency_ms"] += latency

    total["latency_ms"] = round(total["latency_ms"], 2)
    return {"per_node": per_node, "total": total}
