"""
schemas.py
----------
Pydantic models for structured LLM output. Unlike `state.py` (TypedDict,
used purely for LangGraph's own state-merge machinery), these cross an
actual LLM boundary via `.with_structured_output(...)`, so we want
`ValidationError` to be loud and specific rather than a node silently
receiving malformed data.

Both critic models are intentionally *structural* (booleans + typed lists)
rather than freeform text, so `fact_checker_node`/`editor_node` in
`nodes.py` never have to parse or regex a model's prose to decide whether
the draft passed -- that decision comes straight off the schema.
"""

from __future__ import annotations

from pydantic import BaseModel, Field


class FactCheckVerdict(BaseModel):
    """Structured output for the Fact Checker agent.

    `is_accurate` is the sole routing signal graph.py needs. `corrections`
    is empty iff `is_accurate` is True -- validated below rather than left
    as an implicit convention, since a model that says "accurate" but
    still lists corrections is exactly the kind of inconsistency a strict
    schema is supposed to catch.
    """

    is_accurate: bool = Field(
        description=(
            "True only if every factual claim in the draft is directly "
            "supported by the research notes. False if any claim is "
            "unsupported, contradicted, or fabricated."
        )
    )
    corrections: list[str] = Field(
        default_factory=list,
        description=(
            "One entry per factual problem found, each specific enough for "
            "the Writer to act on directly (quote the claim, state what's "
            "wrong, and what the research notes actually say). Empty if "
            "is_accurate is True."
        ),
    )
    confidence: float = Field(
        ge=0.0,
        le=1.0,
        description="Model's confidence in this verdict, 0.0-1.0.",
    )


class EditorVerdict(BaseModel):
    """Structured output for the Editor agent.

    Checks style/tone/structure -- orthogonal to the Fact Checker's
    accuracy check. `approved` is the routing signal; `issues` drives the
    next revision prompt when it isn't.
    """

    approved: bool = Field(
        description=(
            "True only if the draft satisfies every constraint in "
            "EDITOR_STYLE_GUIDELINES (see nodes.py) with no changes needed."
        )
    )
    issues: list[str] = Field(
        default_factory=list,
        description=(
            "One entry per style/structure/tone problem, each actionable "
            "on its own (e.g. 'Opening line is a generic greeting, not a "
            "hook -- cut it'). Empty if approved is True."
        ),
    )
