"""
Smoke test for nodes.py, run without a live Gemini/search API key.

This does NOT test prompt quality (that needs a real model). It tests the
thing that's actually easy to get subtly wrong and hard to notice by eye:
does each node's *state contract* -- what keys it returns, and how those
merge via state.py's reducers across a realistic multi-cycle run -- behave
the way nodes.py's own docstrings claim?

get_llm is monkeypatched at its point of use (src.nodes.get_llm) with a
scripted fake that returns canned responses in a fixed sequence, so the
graph runs deterministically: cycle 1 fails both checks, cycle 2 passes
both, loop should stop after exactly 2 Writer invocations.
"""

from __future__ import annotations

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("GOOGLE_API_KEY", "test-key-not-real")

from unittest.mock import patch

from langgraph.graph import END, StateGraph

from src.nodes import editor_node, fact_checker_node, research_node, writer_node
from src.schemas import EditorVerdict, FactCheckVerdict
from src.state import GraphState, create_initial_state, qa_passed, revisions_exhausted


class _FakeMessage:
    def __init__(self, content="", tool_calls=None):
        self.content = content
        self.tool_calls = tool_calls or []
        self.usage_metadata = {"input_tokens": 10, "output_tokens": 5, "total_tokens": 15}


class _FakeStructured:
    """Stands in for `llm.with_structured_output(Schema, include_raw=True)`."""

    def __init__(self, parsed):
        self._parsed = parsed

    def invoke(self, messages):
        return {"raw": _FakeMessage(content="{}"), "parsed": self._parsed}


class _FakeLLM:
    def __init__(self, plain_response=None, structured_result=None):
        self._plain_response = plain_response
        self._structured_result = structured_result

    def bind_tools(self, tools):
        return self

    def with_structured_output(self, schema, include_raw=False):
        return _FakeStructured(self._structured_result)

    def invoke(self, messages):
        return self._plain_response


def run():
    # --- research_node: single no-tool-call response, i.e. model decides
    # it already knows enough and returns notes directly. ---
    with patch(
        "src.nodes.get_llm",
        return_value=_FakeLLM(plain_response=_FakeMessage(content="- Fact A\n- Fact B")),
    ):
        state = create_initial_state("LangGraph cyclic pipelines")
        research_update = research_node(state)
    assert research_update["research_notes"] == "- Fact A\n- Fact B"
    assert research_update["telemetry"]["researcher"][0]["success"] is True
    print("OK: research_node populates research_notes + telemetry")

    # --- Full cyclic run through a minimal graph using the real node
    # functions, faking only the LLM layer. Cycle 1: both critics fail.
    # Cycle 2: both pass. ---
    call_script = {
        "writer_calls": 0,
        "fact_checker_calls": 0,
        "editor_calls": 0,
    }

    def fake_get_llm(*args, **kwargs):
        # Called fresh inside each node; we can't easily tell which node
        # is calling from here, so route via a thread-local-ish trick:
        # nodes.py always calls get_llm() then immediately either
        # .invoke() (writer) or .with_structured_output() (critics). We
        # return an object that lazily decides based on which method is
        # called first.
        return _RoutingFakeLLM(call_script)

    class _RoutingFakeLLM:
        def __init__(self, script):
            self.script = script

        def invoke(self, messages):
            self.script["writer_calls"] += 1
            n = self.script["writer_calls"]
            return _FakeMessage(content=f"Draft version {n}")

        def with_structured_output(self, schema, include_raw=False):
            if schema is FactCheckVerdict:
                self.script["fact_checker_calls"] += 1
                n = self.script["fact_checker_calls"]
                verdict = FactCheckVerdict(
                    is_accurate=(n >= 2),
                    corrections=[] if n >= 2 else ["claim X isn't supported"],
                    confidence=0.9,
                )
                return _FakeStructured(verdict)
            if schema is EditorVerdict:
                self.script["editor_calls"] += 1
                n = self.script["editor_calls"]
                verdict = EditorVerdict(
                    approved=(n >= 2),
                    issues=[] if n >= 2 else ["opening line is a generic greeting"],
                )
                return _FakeStructured(verdict)
            raise AssertionError(f"unexpected schema {schema}")

        def bind_tools(self, tools):
            return self

    def route_after_qa(state):
        if qa_passed(state):
            return "done"
        if revisions_exhausted(state):
            return "failed"
        return "writer"

    graph = StateGraph(GraphState)
    graph.add_node("writer", writer_node)
    graph.add_node("fact_checker", fact_checker_node)
    graph.add_node("editor", editor_node)
    graph.set_entry_point("writer")
    graph.add_edge("writer", "fact_checker")
    graph.add_edge("writer", "editor")
    # fact_checker and editor both need to complete before routing; give
    # them a shared downstream node so LangGraph waits on both (join).
    graph.add_node("qa_gate", lambda s: {})
    graph.add_edge("fact_checker", "qa_gate")
    graph.add_edge("editor", "qa_gate")
    graph.add_conditional_edges(
        "qa_gate", route_after_qa, {"writer": "writer", "done": END, "failed": END}
    )

    app = graph.compile()

    with patch("src.nodes.get_llm", side_effect=fake_get_llm):
        result = app.invoke(create_initial_state("LangGraph cyclic pipelines"))

    assert call_script["writer_calls"] == 2, call_script
    assert call_script["fact_checker_calls"] == 2, call_script
    assert call_script["editor_calls"] == 2, call_script
    assert result["revision_count"] == 2, result["revision_count"]
    assert result["current_draft"] == "Draft version 2"
    assert result["fact_check_passed"] is True
    assert result["editor_approved"] is True
    # Feedback from cycle 1 must have been cleared by the Writer before
    # cycle 2's critics ran, so only cycle-2's (empty) contributions
    # remain -> feedback should be empty, NOT contain cycle-1's items.
    assert result["feedback"] == [], result["feedback"]
    assert len(result["telemetry"]["writer"]) == 2
    assert len(result["telemetry"]["fact_checker"]) == 2
    assert len(result["telemetry"]["editor"]) == 2
    print("OK: full writer<->critic cycle -- revision_count, ClearFeedback reset, "
          "fact_check_passed/editor_approved overwrite, and telemetry accumulation "
          "all behave as documented")

    print("\nALL SMOKE TESTS PASSED")


if __name__ == "__main__":
    run()
