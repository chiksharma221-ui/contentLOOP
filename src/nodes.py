"""
nodes.py
--------
The four agent node functions that make up the graph: research_node,
writer_node, fact_checker_node, editor_node. Each is a plain
`Callable[[GraphState], dict]` -- the shape LangGraph's `StateGraph.add_node`
expects -- and each returns only the keys it changes; the reducers in
state.py handle merging.

Format-aware since the dashboard added format selection (LinkedIn post /
blog): writer_node and editor_node pull format-specific prompt fragments
from formats.py's FORMAT_SPECS rather than hardcoding one social-post
shape. research_node and fact_checker_node are format-agnostic --
gathering/verifying facts doesn't depend on how the final piece is shaped.

Error-handling policy, consistent across all four:
  - A transient failure (network blip, API error, rate limit) during an
    LLM call is caught, recorded in telemetry as a failed call, and the
    node returns a *safe* partial update instead of letting the exception
    crash the whole graph run. "Safe" means: critics fail CLOSED (treat
    an unverifiable draft as not-yet-approved rather than silently
    passing it), and the Writer simply leaves `current_draft` untouched
    rather than overwriting a good draft with nothing.
  - This is deliberately independent of LangGraph's own per-node
    `RetryPolicy` (wired up in graph.py): RetryPolicy handles "try the
    call again, it was probably a blip"; this handles "we've given up on
    this attempt, don't take the whole pipeline down with it."
  - Rate-limit errors (HTTP 429 / RESOURCE_EXHAUSTED) are tagged
    distinctly (`error` string prefixed "RATE_LIMITED: ") so the API
    layer (api/main.py) can tell a user "you're rate-limited, retry in
    Ns" apart from "the AI critics rejected your draft" -- very different
    user-facing messages for a SaaS dashboard, same underlying "node
    failed" mechanics otherwise. Discovered the need for this the hard
    way: Gemini's free tier caps at 20 requests/day per model, and one
    3-cycle pipeline run burns well over half that.
"""

from __future__ import annotations

import re
from datetime import datetime, timezone

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage

from src.formats import format_spec
from src.llm import DEFAULT_MODEL, get_llm
from src.schemas import EditorVerdict, FactCheckVerdict
from src.state import (
    ClearFeedback,
    GraphState,
    NodeExecutionRecord,
    TokenUsage,
    revisions_exhausted,
)
from src.telemetry import build_record, extract_token_usage, timed_llm_call
from src.tools import web_search

RATE_LIMIT_ERROR_PREFIX = "RATE_LIMITED: "


def _extract_text(message: AIMessage) -> str:
    """Normalize an `AIMessage.content` to plain text.

    `AIMessage.content` is typed as `str | list[str | dict]` in
    langchain-core, not always a plain string -- and it's a list in
    practice for newer Gemini models (3.x) that attach extended-thinking
    "thought signatures" to their response: `.content` comes back as
    `[{'type': 'text', 'text': '...', 'extras': {'signature': '<blob>'}}]`
    rather than a bare string.

    Found this the hard way: a naive `str(response.content)` stringifies
    that whole structure -- Python dict/list repr, base64 signature blob
    and all -- straight into the draft text, which then gets fed to the
    Fact Checker and Editor as "the draft to review." Confirmed against a
    real gemini-3.6-flash response during live testing. This extracts
    just the text parts, in order, and drops non-text blocks (thinking,
    tool-use, signatures, etc.) and their metadata.
    """
    content = message.content
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts: list[str] = []
        for block in content:
            if isinstance(block, str):
                parts.append(block)
            elif isinstance(block, dict) and block.get("type") == "text":
                parts.append(block.get("text", ""))
        return "".join(parts)
    return str(content)  # last-resort fallback for an unexpected shape


_URL_RE = re.compile(r'https?://[^\s<>"\')\]]+')


def _extract_urls(text: str) -> set[str]:
    """Pull source URLs out of a raw web_search tool result.

    Deliberately reads the *raw* tool output (see `_search_tavily`/
    `_search_duckduckgo` in tools.py, which format each hit as
    `[i] title\\nurl\\nsnippet`), not the Researcher LLM's synthesized
    notes -- the model's own summary paraphrases findings into a bullet
    list and doesn't reliably preserve the literal links, so grabbing URLs
    post-synthesis would silently drop most of them. Strips common
    trailing punctuation a URL regex tends to over-capture (closing
    parens, periods ending a sentence, etc.).
    """
    found = set()
    for match in _URL_RE.findall(text):
        found.add(match.rstrip(".,;:!?"))
    return found


def _is_rate_limit_error(exc: Exception) -> bool:
    """True if `exc` looks like a Gemini/Google API rate-limit response.

    google-genai/langchain-google-genai wrap these in different exception
    types across versions (seen in practice: a class named
    `GoogleRateLimitError`), so this matches on class name + message
    content rather than importing a specific exception class that might
    not exist in every version -- more robust than being exactly right
    about the type hierarchy.
    """
    name = type(exc).__name__
    text = str(exc)
    return (
        "RateLimit" in name
        or "ResourceExhausted" in name
        or "429" in text
        or "RESOURCE_EXHAUSTED" in text
    )


def _format_error(exc: Exception) -> str:
    """Build the `error` string stored on a `NodeExecutionRecord`, tagging
    rate-limit errors with `RATE_LIMIT_ERROR_PREFIX` so callers (the API
    layer) can distinguish them from ordinary failures without re-parsing
    exception text themselves.
    """
    message = f"{type(exc).__name__}: {exc}"
    if _is_rate_limit_error(exc):
        return f"{RATE_LIMIT_ERROR_PREFIX}{message}"
    return message


# ==========================================================================
# System prompts
# ==========================================================================

RESEARCHER_SYSTEM_PROMPT = """You are the Researcher in a content pipeline. \
Your only job is to gather accurate, specific, current information on the \
given topic using the web_search tool -- you do not write any part of the \
final content yourself.

Rules:
- Call web_search for anything time-sensitive, numeric, or specific enough \
that you could be wrong from memory alone. Prefer 2-4 targeted queries over \
one broad one.
- Once you have enough to brief a writer, stop calling tools and respond \
with plain text research notes: a tight, factual bullet list of the \
concrete claims, numbers, names, and dates you found, each one traceable \
to a source you saw in the search results.
- Do not editorialize, do not draft any content yourself, do not pad with \
generic background the search results didn't actually surface.
- You will NOT be given the user's own personal facts/stats (e.g. their \
competitive programming rank) -- that's supplied separately as ground \
truth later in the pipeline. Focus purely on the general/public-facts \
side of the topic.
"""

_WRITER_SYSTEM_PROMPT_BASE = """You are the Writer in a content pipeline. \
You turn research notes (and, when given, the user's own facts about \
themselves) into a single piece of content on the given topic.

Rules:
- Every factual claim you make must be traceable to the research notes or \
the user-provided facts you were given. Do not invent statistics, quotes, \
or events.
- If user-provided facts are given, they are the heart of the piece --\
this is personal/first-person content, not a generic explainer. Use the \
research notes for supporting context, not as the main subject.
- When you are given prior reviewer feedback, treat it as non-negotiable: \
address every point, don't just restate the old draft with cosmetic \
changes.
- Respect the tone/audience guidance if given.
- Output ONLY the draft text itself. No preamble like "Here's the draft," \
no meta-commentary about what you changed.

{writer_brief}
"""

FACT_CHECKER_SYSTEM_PROMPT = """You are the Fact Checker in a content \
pipeline. You verify a draft's factual claims against a fixed set of \
ground truth -- you do not judge style, tone, or writing quality, only \
accuracy.

Ground truth has two parts, both authoritative:
1. User-provided facts (things the user told us about themselves -- e.g. \
their own competitive-programming rank). These CANNOT be contradicted; \
if the draft states a number or fact that conflicts with what the user \
provided, that is always an error, full stop.
2. Research notes (general/public facts gathered by web search). A claim \
about the general topic is accurate only if directly supported here.

Rules:
- Flag: numbers that don't match either ground truth source, claims \
neither source mentions at all, claims that contradict either source, \
and misattributed quotes or sources.
- Do not flag stylistic choices, phrasing, or claims that are clearly \
framed as the Writer's own opinion/commentary rather than a factual \
assertion.
- Be specific enough in each correction that the Writer can fix it \
without asking a follow-up question: quote the claim, say what's wrong, \
say what the ground truth actually supports instead.
"""

_EDITOR_SYSTEM_PROMPT_BASE = """You are the Editor in a content pipeline. \
You check a draft's style, tone, and structure against a fixed rubric for \
its target format -- you do not judge factual accuracy, that is the Fact \
Checker's job.

Rubric (a draft is approved only if it satisfies ALL of these):
{style_guidelines}
Be specific enough in each issue that the Writer can fix it without \
asking a follow-up question -- quote the offending part and say what to \
do instead.
"""


# Appended to FACT_CHECKER_SYSTEM_PROMPT based on the dashboard's
# "Fact-Check Strictness" control. "standard" adds nothing -- the base
# prompt above already describes standard behavior; lenient/strict are
# framed as adjustments to it, not restatements, so they can't drift out
# of sync with the base rules.
_STRICTNESS_ADDENDUM: dict[str, str] = {
    "lenient": """

Strictness override: LENIENT. Only flag a claim if it is clearly and \
materially wrong -- a number that's actually different, an event that \
didn't happen, a claim the ground truth directly contradicts. Do NOT flag \
reasonable paraphrasing, rounding (e.g. "about 1800" for 1847), or minor \
imprecision that doesn't change the substance of the claim.""",
    "standard": "",
    "strict": """

Strictness override: STRICT. Flag any claim that isn't explicitly and \
precisely supported by the ground truth -- including rounded numbers \
("about 1800" when the source says 1847), vague attributions ("experts \
say" without a specific source), and reasonable-sounding inferences the \
ground truth doesn't actually state outright. When genuinely unsure \
whether a claim is supported, flag it rather than let it pass.""",
}


def _fact_checker_system_prompt(strictness: str) -> str:
    return FACT_CHECKER_SYSTEM_PROMPT + _STRICTNESS_ADDENDUM.get(strictness, "")


def _writer_system_prompt(content_format) -> str:
    return _WRITER_SYSTEM_PROMPT_BASE.format(writer_brief=format_spec(content_format).writer_brief)


def _editor_system_prompt(content_format) -> str:
    return _EDITOR_SYSTEM_PROMPT_BASE.format(style_guidelines=format_spec(content_format).style_guidelines)


# ==========================================================================
# research_node
# ==========================================================================

_MAX_SEARCH_CALLS = 3


def research_node(state: GraphState) -> dict:
    """Gather context on `state["topic"]` via a bounded tool-calling loop,
    then append the synthesized findings onto `research_notes`.

    Format-agnostic and unaware of `user_provided_facts` by design: public
    research and the user's personal facts are deliberately kept as two
    separate ground-truth sources (see FACT_CHECKER_SYSTEM_PROMPT) rather
    than merged, so the Fact Checker can tell "the user says X" apart from
    "the web says Y" when they'd otherwise blur together.

    Bounded (`_MAX_SEARCH_CALLS`) so a model that keeps deciding to search
    "just one more time" can't stall the graph indefinitely; if the budget
    is exhausted without a final answer, one last untooled call forces a
    synthesis of whatever was found so far.
    """
    cycle = state["revision_count"]
    records: list[NodeExecutionRecord] = []
    sources: set[str] = set()

    try:
        llm = get_llm(temperature=0.2).bind_tools([web_search])
        messages: list = [
            SystemMessage(content=RESEARCHER_SYSTEM_PROMPT),
            HumanMessage(
                content=(
                    f"Topic: {state['topic']}\n\n"
                    "Gather the facts, data points, and context needed to "
                    "write an accurate, specific piece of content on this topic."
                )
            ),
        ]
        findings: list[str] = []

        for _ in range(_MAX_SEARCH_CALLS):
            with timed_llm_call(DEFAULT_MODEL) as t:
                response: AIMessage = llm.invoke(messages)
                t.token_usage = extract_token_usage(response)
            records.append(build_record(t, cycle=cycle))
            messages.append(response)

            if not response.tool_calls:
                if response.content:
                    findings.append(_extract_text(response))
                break

            for call in response.tool_calls:
                result = web_search.invoke(call["args"])
                sources |= _extract_urls(result)
                messages.append(ToolMessage(content=result, tool_call_id=call["id"]))
        else:
            # Loop exhausted without the model ever stopping on its own --
            # force one final untooled call so we still get usable notes.
            plain_llm = get_llm(temperature=0.2)
            wrap_up = HumanMessage(
                content="Stop searching now. Summarize everything found so far as research notes."
            )
            with timed_llm_call(DEFAULT_MODEL) as t:
                final = plain_llm.invoke(messages + [wrap_up])
                t.token_usage = extract_token_usage(final)
            records.append(build_record(t, cycle=cycle))
            findings.append(_extract_text(final))

    except Exception as exc:  # network/API failure mid-loop
        error_record = NodeExecutionRecord(
            cycle=cycle,
            started_at=datetime.now(timezone.utc).isoformat(),
            latency_ms=0.0,
            token_usage=TokenUsage(),
            model=DEFAULT_MODEL,
            success=False,
            error=_format_error(exc),
        )
        # Degrade gracefully: leave research_notes as whatever it already
        # was (possibly empty on a first-draft failure) rather than
        # crashing the run. The Writer can still attempt a draft from
        # general knowledge / user-provided facts; the Fact Checker will
        # simply have less research-side ground truth to verify against.
        # Still surface any sources gathered before the failure -- a
        # partial audit trail beats none.
        return {
            "sources": sorted(sources),
            "telemetry": {"researcher": records + [error_record]},
        }

    new_notes = "\n\n".join(f for f in findings if f.strip())
    existing = state.get("research_notes") or ""
    combined = f"{existing}\n\n{new_notes}".strip() if existing else new_notes

    return {
        "research_notes": combined,
        "sources": sorted(sources),
        "telemetry": {"researcher": records},
    }


# ==========================================================================
# writer_node
# ==========================================================================


def writer_node(state: GraphState) -> dict:
    """Draft or revise `current_draft` from topic + research_notes +
    user_provided_facts (+ feedback, on a revision), targeting
    `state["content_format"]`'s shape, and increment `revision_count`.

    `revision_count` counts total Writer invocations (first draft
    included), not just re-revisions -- see the note in state.py. This
    node checks `revisions_exhausted` defensively even though graph.py's
    conditional edges are the real gate, so it can never be made to
    over-run.
    """
    cycle = state["revision_count"]

    if revisions_exhausted(state):
        skipped = NodeExecutionRecord(
            cycle=cycle,
            started_at=datetime.now(timezone.utc).isoformat(),
            latency_ms=0.0,
            token_usage=TokenUsage(),
            model=DEFAULT_MODEL,
            success=False,
            error="skipped: MAX_REVISIONS already reached",
        )
        return {"telemetry": {"writer": [skipped]}}

    is_revision = cycle > 0 and bool(state["current_draft"])

    facts_block = state["user_provided_facts"] or "(none provided -- write from research notes only)"
    tone_block = state["tone"] or "(no specific guidance -- use your judgment for the format/topic)"
    # Restated in the user turn, not just the system prompt (see
    # FormatSpec.explicit_instruction's docstring in formats.py) -- a
    # revision prompt in particular gets long (research notes + previous
    # draft + feedback all competing for the model's attention), so the
    # format constraint gets repeated right up front where it's hardest
    # to miss, not just once in the system message.
    format_directive = format_spec(state["content_format"]).explicit_instruction

    if is_revision:
        feedback_block = "\n".join(f"- {item}" for item in state["feedback"])
        user_prompt = (
            f"FORMAT REQUIREMENT: {format_directive}\n\n"
            f"Topic: {state['topic']}\n\n"
            f"User-provided facts about themselves:\n{facts_block}\n\n"
            f"Tone/audience guidance:\n{tone_block}\n\n"
            f"Research notes:\n{state['research_notes']}\n\n"
            f"Previous draft:\n{state['current_draft']}\n\n"
            f"Reviewer feedback to address:\n{feedback_block}\n\n"
            "Revise the draft to fully address every piece of feedback above "
            "while keeping what already works, and while still satisfying "
            "the FORMAT REQUIREMENT above. Output only the revised draft text."
        )
    else:
        user_prompt = (
            f"FORMAT REQUIREMENT: {format_directive}\n\n"
            f"Topic: {state['topic']}\n\n"
            f"User-provided facts about themselves:\n{facts_block}\n\n"
            f"Tone/audience guidance:\n{tone_block}\n\n"
            f"Research notes:\n{state['research_notes']}\n\n"
            "Write the first draft, satisfying the FORMAT REQUIREMENT above. "
            "Output only the draft text."
        )

    messages = [
        SystemMessage(content=_writer_system_prompt(state["content_format"])),
        HumanMessage(content=user_prompt),
    ]

    try:
        with timed_llm_call(DEFAULT_MODEL) as t:
            response = get_llm(temperature=0.7).invoke(messages)
            t.token_usage = extract_token_usage(response)
    except Exception as exc:
        # `t` is still bound: timed_llm_call stamps t.error/elapsed before
        # re-raising, and the `as t` binding survives past the `with`
        # because this except clause is what actually catches it.
        record = build_record(t, cycle=cycle)
        record["error"] = _format_error(exc)
        # Leave current_draft/feedback untouched -- a failed attempt
        # shouldn't blank out a previously good draft. But `revision_count`
        # MUST still increment here: this is the pipeline's only loop
        # guard, and it lives on writer_node's return value. A prior
        # version left it untouched "so a failure doesn't waste a
        # revision slot" -- which sounds considerate but is actually a bug:
        # under a *sustained* failure (rate limit, provider outage, bad
        # key), revision_count would freeze forever, revisions_exhausted()
        # would never become True, and should_continue would route back to
        # writer_node indefinitely. Confirmed empirically: a live run
        # against a proxy-blocked endpoint looped 100+ cycles before being
        # killed manually. Counting a failed attempt against the budget is
        # exactly what "auto-retry up to 3 times before failing
        # gracefully" requires.
        return {"revision_count": 1, "telemetry": {"writer": [record]}}

    record = build_record(t, cycle=cycle)

    return {
        "current_draft": _extract_text(response).strip(),
        "revision_count": 1,  # additive reducer -> cumulative count
        "feedback": ClearFeedback([]),  # consumed into this draft; reset
        "telemetry": {"writer": [record]},
    }


# ==========================================================================
# fact_checker_node
# ==========================================================================


def fact_checker_node(state: GraphState) -> dict:
    """Check `current_draft`'s factual claims against research_notes AND
    user_provided_facts via a strict Pydantic-validated verdict
    (`FactCheckVerdict`).

    Fails CLOSED: any exception, or a response that fails to parse into
    the schema, is treated as `fact_check_passed=False` with a
    system-error feedback entry -- an unverifiable draft never silently
    passes.
    """
    cycle = state["revision_count"]
    strictness = state.get("fact_check_strictness", "standard")
    llm = get_llm(temperature=0.0).with_structured_output(FactCheckVerdict, include_raw=True)

    facts_block = state["user_provided_facts"] or "(none provided)"
    user_prompt = (
        f"User-provided facts (authoritative, cannot be contradicted):\n{facts_block}\n\n"
        f"Research notes (general/public facts):\n{state['research_notes']}\n\n"
        f"Draft to check:\n{state['current_draft']}\n\n"
        "Check every factual claim in the draft against both ground-truth sources above."
    )
    messages = [SystemMessage(content=_fact_checker_system_prompt(strictness)), HumanMessage(content=user_prompt)]

    try:
        with timed_llm_call(DEFAULT_MODEL) as t:
            result = llm.invoke(messages)
            t.token_usage = extract_token_usage(result["raw"])
    except Exception as exc:
        record = build_record(t, cycle=cycle)
        record["error"] = _format_error(exc)
        return {
            "fact_check_passed": False,
            "feedback": [f"[Fact Checker] system error, could not verify draft: {record['error']}"],
            "fact_check_history": [
                {
                    "cycle": cycle,
                    "is_accurate": False,
                    "confidence": 0.0,
                    "corrections": [f"system error, could not verify draft: {record['error']}"],
                }
            ],
            "telemetry": {"fact_checker": [record]},
        }

    record = build_record(t, cycle=cycle)
    verdict: FactCheckVerdict | None = result["parsed"]

    if verdict is None:
        record["success"] = False
        record["error"] = f"structured output parse failed: {result.get('parsing_error')}"
        return {
            "fact_check_passed": False,
            "feedback": ["[Fact Checker] system error, could not parse verdict"],
            "fact_check_history": [
                {"cycle": cycle, "is_accurate": False, "confidence": 0.0, "corrections": ["system error, could not parse verdict"]}
            ],
            "telemetry": {"fact_checker": [record]},
        }

    corrections = [f"[Fact Checker] {c}" for c in verdict.corrections]

    return {
        "fact_check_history": [
            {
                "cycle": cycle,
                "is_accurate": verdict.is_accurate,
                "confidence": verdict.confidence,
                "corrections": verdict.corrections,
            }
        ],
        "fact_check_passed": verdict.is_accurate,
        "feedback": corrections,
        "telemetry": {"fact_checker": [record]},
    }


# ==========================================================================
# editor_node
# ==========================================================================


def editor_node(state: GraphState) -> dict:
    """Check `current_draft` against `state["content_format"]`'s style
    rubric (formats.py) via a strict Pydantic-validated verdict
    (`EditorVerdict`).

    Same fail-closed policy as `fact_checker_node`: an exception or a
    parse failure means `editor_approved=False`, never a silent pass.
    """
    cycle = state["revision_count"]
    llm = get_llm(temperature=0.0).with_structured_output(EditorVerdict, include_raw=True)

    user_prompt = f"Draft to review:\n{state['current_draft']}"
    messages = [
        SystemMessage(content=_editor_system_prompt(state["content_format"])),
        HumanMessage(content=user_prompt),
    ]

    try:
        with timed_llm_call(DEFAULT_MODEL) as t:
            result = llm.invoke(messages)
            t.token_usage = extract_token_usage(result["raw"])
    except Exception as exc:
        record = build_record(t, cycle=cycle)
        record["error"] = _format_error(exc)
        return {
            "editor_approved": False,
            "feedback": [f"[Editor] system error, could not review draft: {record['error']}"],
            "telemetry": {"editor": [record]},
        }

    record = build_record(t, cycle=cycle)
    verdict: EditorVerdict | None = result["parsed"]

    if verdict is None:
        record["success"] = False
        record["error"] = f"structured output parse failed: {result.get('parsing_error')}"
        return {
            "editor_approved": False,
            "feedback": ["[Editor] system error, could not parse verdict"],
            "telemetry": {"editor": [record]},
        }

    issues = [f"[Editor] {i}" for i in verdict.issues]

    return {
        "editor_approved": verdict.approved,
        "feedback": issues,
        "telemetry": {"editor": [record]},
    }
