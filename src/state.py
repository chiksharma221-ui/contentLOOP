"""
state.py
--------
Central state schema for the Cyclic Multi-Agent Content Pipeline.

LangGraph threads a single mutable state object through every node in the
graph. Because our graph is *cyclic* (Editor / Fact Checker feedback routes
back to Writer), the schema has to get three things right or the graph
silently misbehaves:

1. Accumulation vs. overwrite semantics per field, expressed via
   `Annotated[type, reducer]`. LangGraph merges a node's *partial* return
   dict into state using these reducers — get this wrong and either state
   overwrites itself and clobbers a concurrent branch (e.g. Fact Checker
   and Editor both critiquing the same draft), or a list grows unbounded
   when it should have been reset.
2. A hard loop guard (`revision_count` + `MAX_REVISIONS`), since routing
   conditions living in edge functions are just Python — nothing stops an
   infinite Writer <-> Editor cycle except state we track ourselves.
   `revision_count` is incremented by `writer_node` itself (see nodes.py)
   every time it runs, including the first draft — i.e. it counts "drafts
   produced so far," and `MAX_REVISIONS` is the cap on total Writer
   invocations, not just re-revisions.
3. Per-node telemetry keyed by node name and cycle, not a flat dict, so
   token usage/latency don't get overwritten every time a node re-runs in
   a later revision cycle.

We use `TypedDict` (not a Pydantic `BaseModel`) as the graph-level state
container. This is the idiomatic LangGraph choice: `StateGraph` applies
reducers by inspecting `Annotated` metadata on TypedDict fields, node
functions return partial dicts (`{"current_draft": ...}`), and there's no
validation-on-every-node-hop overhead. Pydantic models are reserved for
things that cross an LLM boundary and need strict parsing/validation —
the Fact Checker / Editor structured verdicts in `schemas.py` — where we
want a `.model_validate()` failure to be loud, not a silent state-merge
bug.
"""

from __future__ import annotations

import operator
from typing import Annotated, Literal, TypedDict

from src.formats import ContentFormat

# --------------------------------------------------------------------------
# Constants
# --------------------------------------------------------------------------

# Hard ceiling on Writer invocations (first draft + revisions combined),
# used as the *default* when a run doesn't specify its own. writer_node
# checks this itself before doing real work, and graph.py's conditional
# edges MUST check `revisions_exhausted(state)` before routing back to the
# Writer.
MAX_REVISIONS: int = 3

# Bounds for the per-run `max_revisions` override (dashboard's "Advanced
# Agent Controls" slider). Kept tight and matching MAX_REVISIONS's own
# scale -- this is a UX knob for demoing the QA loop, not a way to let a
# run spiral into dozens of Writer/critic round-trips.
MIN_ALLOWED_REVISIONS: int = 1
MAX_ALLOWED_REVISIONS: int = 3

FactCheckStrictness = Literal["lenient", "standard", "strict"]
_VALID_STRICTNESS: frozenset[str] = frozenset({"lenient", "standard", "strict"})
DEFAULT_STRICTNESS: FactCheckStrictness = "standard"

# Node identifiers, used as keys into `telemetry` and as routing
# vocabulary. Centralizing this avoids typo'd string literals scattered
# across node functions and conditional-edge functions.
NodeName = Literal[
    "researcher",
    "writer",
    "fact_checker",
    "editor",
]


# --------------------------------------------------------------------------
# Telemetry sub-schema
# --------------------------------------------------------------------------


class TokenUsage(TypedDict, total=False):
    """Normalized token accounting for a single LLM call.

    `total=False` because not every provider/response populates every
    field (e.g. cached-token counts are Gemini-specific extras).
    """

    prompt_tokens: int
    completion_tokens: int
    total_tokens: int


class NodeExecutionRecord(TypedDict):
    """One LLM call, for one pass through the graph.

    A node can make multiple LLM calls in a single invocation (the
    Researcher's tool-calling loop) and can run multiple times across
    revision cycles (the Writer runs once per revision), so telemetry is
    stored as a *list* of records per node, not a single overwritten
    entry.
    """

    cycle: int  # value of revision_count at the time this call happened
    started_at: str  # ISO-8601 UTC timestamp
    latency_ms: float
    token_usage: TokenUsage
    model: str
    success: bool
    error: str | None


def _merge_telemetry(
    left: dict[NodeName, list[NodeExecutionRecord]],
    right: dict[NodeName, list[NodeExecutionRecord]],
) -> dict[NodeName, list[NodeExecutionRecord]]:
    """Reducer for `GraphState.telemetry`.

    LangGraph calls this with `left` = state accumulated so far and
    `right` = the partial value returned by whichever node just ran (e.g.
    `{"telemetry": {"writer": [record]}}`). We append per-node rather than
    replace, so a node's history survives across revision cycles.

    Must be a pure function (no in-place mutation of `left`) — LangGraph
    may hold references to prior state snapshots for checkpointing/replay.
    """
    merged: dict[NodeName, list[NodeExecutionRecord]] = {
        node: list(records) for node, records in left.items()
    }
    for node, records in right.items():
        merged.setdefault(node, [])
        merged[node] = merged[node] + list(records)
    return merged


# --------------------------------------------------------------------------
# Feedback sub-schema
# --------------------------------------------------------------------------


class ClearFeedback(list):
    """Sentinel: a `feedback` update wrapped in this means "replace", not
    "append".

    `operator.add` can express accumulation (Fact Checker/Editor appending
    critiques) but *not* "reset to empty" (Writer consuming and clearing
    feedback at the start of a new revision) — a plain `[]` return would
    just be a no-op under `operator.add`, since `left + [] == left`. The
    custom reducer below special-cases this subclass to mean "discard
    `left`, use `right`" instead of concatenating. Only `writer_node`
    should ever return this; `fact_checker_node`/`editor_node` return
    plain lists so their critiques accumulate normally.
    """


def _merge_feedback(left: list[str], right: list[str]) -> list[str]:
    """Reducer for `GraphState.feedback`. See `ClearFeedback` above."""
    if isinstance(right, ClearFeedback):
        return list(right)
    return left + list(right)


# --------------------------------------------------------------------------
# Graph state
# --------------------------------------------------------------------------


class GraphState(TypedDict):
    """The full state object threaded through every node in the graph.

    Node functions receive this (or a subset via LangGraph's input typing)
    and return a *partial* dict of only the keys they modify. Reducers
    below govern how each partial merges into the accumulated state.
    """

    # --- Core content pipeline ---
    topic: str
    # Which format nodes.py's writer/editor prompts should target -- see
    # formats.py. Set once at run start, never mutated mid-run: each
    # format gets its own graph run (the API layer runs one graph per
    # selected format, not one graph that switches formats mid-flight).
    content_format: ContentFormat
    # User-supplied facts (e.g. "Codeforces rating: 1847, Expert") that no
    # web search can find -- these are NOT optional context, they are
    # ground truth fact_checker_node must treat as authoritative,
    # alongside (never contradicted by) research_notes. Last-write-wins;
    # set once at run start like topic.
    user_provided_facts: str
    # Free-text tone/audience guidance ("casual, for other students" /
    # "professional, for recruiters"). Optional -- writer_node treats an
    # empty string as "use your judgment."
    tone: str
    # Last-write-wins (no reducer). research_node reads the existing value
    # itself and concatenates before returning, so re-invocation still
    # accumulates notes -- the field doesn't need a reducer to do that,
    # the node just needs to not clobber what's already there.
    research_notes: str
    # URLs pulled out of the Researcher's raw tool results (not the LLM's
    # synthesized notes, which may paraphrase away the literal links) --
    # powers the dashboard's "Factual Audit Trail" tab: what sources were
    # actually consulted. Set once by research_node, which only runs once
    # per pipeline run (the revision loop only re-enters at writer_node),
    # so this doesn't need a reducer either.
    sources: list[str]
    # Overwritten wholesale by the Writer on every draft/revision. We
    # intentionally do NOT keep draft history in state to keep the object
    # small; if you need draft diffing later, persist drafts to the DB
    # keyed by (run_id, revision_count) instead of growing this in memory.
    current_draft: str

    # --- Per-run configuration (dashboard's "Advanced Agent Controls") ---
    # Overrides MAX_REVISIONS for this run; see revisions_exhausted() below.
    # Set once at run start, never mutated mid-run, same as content_format.
    max_revisions: int
    # Tunes how aggressively fact_checker_node flags claims -- see its
    # system prompt construction in nodes.py. Set once at run start.
    fact_check_strictness: FactCheckStrictness

    # --- QA loop ---
    # Appended to by Fact Checker/Editor (plain list return); reset to
    # empty by the Writer via `ClearFeedback([])` once it has consumed the
    # prior cycle's critiques into a new draft. See `_merge_feedback`.
    feedback: Annotated[list[str], _merge_feedback]
    # Incremented by writer_node on every invocation (see MAX_REVISIONS
    # note above). operator.add keeps this safe even if something else
    # ever contributes to it concurrently.
    revision_count: Annotated[int, operator.add]
    # Per-cycle critic verdicts. Deliberately NOT accumulated (plain
    # overwrite) -- graph.py's routing needs "did THIS draft pass," not a
    # history of every verdict ever given. The full history still lives
    # in `feedback` (text) and `telemetry` (timing/tokens per call).
    fact_check_passed: bool
    editor_approved: bool
    # One entry appended per fact_checker_node invocation (accumulates
    # across revision cycles, unlike fact_check_passed which is
    # overwritten) -- the dashboard's Audit Trail tab shows the *whole*
    # verification history, not just the final cycle's verdict. Plain
    # `operator.add` is enough here (no "clear" semantics needed like
    # `feedback`): every cycle's verdict is worth keeping.
    fact_check_history: Annotated[list[dict], operator.add]

    # --- Observability ---
    telemetry: Annotated[dict[NodeName, list[NodeExecutionRecord]], _merge_telemetry]


# --------------------------------------------------------------------------
# Factory
# --------------------------------------------------------------------------


def create_initial_state(
    topic: str,
    *,
    content_format: ContentFormat = "linkedin",
    user_provided_facts: str = "",
    tone: str = "",
    max_revisions: int = MAX_REVISIONS,
    fact_check_strictness: str = DEFAULT_STRICTNESS,
) -> GraphState:
    """Build a fresh `GraphState` for a new pipeline run.

    Deliberately returns plain, empty/zeroed containers rather than
    `None`s -- every downstream node can assume these keys exist and are
    the correct type, no `state.get("feedback") or []` defensive checks
    needed. `fact_check_passed`/`editor_approved` start `False` so that if
    a bug ever let routing run before either critic has, it fails closed
    (treated as "not yet approved") rather than open.

    `max_revisions`/`fact_check_strictness` are clamped/normalized here
    rather than left to raise -- these come straight from a dashboard
    slider/dropdown over HTTP, and a stray out-of-range value shouldn't
    500 the whole request when "just use the nearest sane default" is a
    perfectly fine recovery.

    One `GraphState` = one (topic, format) pair. A dashboard run that asks
    for both LinkedIn and blog output calls this twice and runs the graph
    twice (see api/main.py) -- not once with a format that changes
    mid-run.
    """
    if not topic or not topic.strip():
        raise ValueError("create_initial_state: topic must be a non-empty string")

    clamped_revisions = max(MIN_ALLOWED_REVISIONS, min(MAX_ALLOWED_REVISIONS, max_revisions))
    strictness = fact_check_strictness if fact_check_strictness in _VALID_STRICTNESS else DEFAULT_STRICTNESS

    return GraphState(
        topic=topic.strip(),
        content_format=content_format,
        user_provided_facts=user_provided_facts.strip(),
        tone=tone.strip(),
        research_notes="",
        sources=[],
        current_draft="",
        max_revisions=clamped_revisions,
        fact_check_strictness=strictness,  # type: ignore[typeddict-item]
        feedback=[],
        revision_count=0,
        fact_check_passed=False,
        editor_approved=False,
        fact_check_history=[],
        telemetry={},
    )


# --------------------------------------------------------------------------
# Routing helpers
# --------------------------------------------------------------------------
# Small, pure predicates meant to be imported by the conditional-edge
# functions defined in graph.py. Keeping the loop-guard logic here, next
# to the field it guards, means it can't drift out of sync with
# MAX_REVISIONS.


def revisions_exhausted(state: GraphState) -> bool:
    """True once the Writer has produced this run's revision cap worth of
    drafts.

    Reads `state["max_revisions"]` (falling back to the global
    `MAX_REVISIONS` if somehow absent -- e.g. a state object built without
    going through `create_initial_state`) rather than the constant
    directly, so the dashboard's per-run "Max Revisions" slider actually
    changes when the graph stops, not just what it displays.

    Conditional edges should treat this as the signal to route to a
    terminal "fail gracefully" node instead of back to the Writer,
    regardless of whether feedback is still outstanding. writer_node also
    checks this defensively so it never over-runs even if a future
    graph.py routing bug tried to invoke it again.
    """
    return state["revision_count"] >= state.get("max_revisions", MAX_REVISIONS)


def qa_passed(state: GraphState) -> bool:
    """True once both critics have signed off on the current draft."""
    return state["fact_check_passed"] and state["editor_approved"]
