"""
Structural dry run of graph.py's compiled `app`, using the requested
topic ("How quantum entanglement is used in secure communication.") but
with `src.nodes.get_llm` mocked -- there is no real GOOGLE_API_KEY in
this environment, so this cannot call Gemini. What it DOES prove: the
actual `workflow`/`should_continue`/`run_pipeline` wiring in graph.py
(START/END sentinels, the conditional edge, combined stream_mode
narration, and the telemetry summary table) executes correctly end to
end, including one real loop-back cycle -- not just that the nodes
functions in isolation behave (already covered by
tests/test_nodes_smoke.py).

Script: cycle 1 fails fact-check ("orbital angular momentum" claim
flagged), cycle 2 passes both critics -> exactly one writer_node ->
fact_checker_node -> editor_node -> writer_node loop-back, then a clean
stop.
"""

from __future__ import annotations

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("GOOGLE_API_KEY", "test-key-not-real")

from unittest.mock import patch

from src.schemas import EditorVerdict, FactCheckVerdict

TOPIC = "How quantum entanglement is used in secure communication."


class _FakeMessage:
    def __init__(self, content=""):
        self.content = content
        self.tool_calls = []
        self.usage_metadata = {"input_tokens": 120, "output_tokens": 60, "total_tokens": 180}


class _FakeStructured:
    def __init__(self, parsed):
        self._parsed = parsed

    def invoke(self, messages):
        return {"raw": _FakeMessage(content="{}"), "parsed": self._parsed}


class _FakeLLM:
    """One fake LLM instance per get_llm() call, deciding its behavior
    from a shared call-count script so writer/fact_checker/editor each
    see a plausible, evolving sequence instead of static canned text."""

    def __init__(self, script):
        self.script = script

    def bind_tools(self, tools):
        return self

    def invoke(self, messages):
        # research_node's single call is flagged separately so it doesn't
        # share (and skew) the writer draft counter below.
        if self.script.get("_is_research_call"):
            self.script["_is_research_call"] = False
            return _FakeMessage(
                content=(
                    "- Quantum key distribution (QKD) uses entangled photon pairs so any "
                    "eavesdropping attempt disturbs the quantum state and is detectable.\n"
                    "- BB84 and E91 are the two most cited QKD protocols; E91 (Ekert 1991) "
                    "relies directly on entanglement and Bell inequality violation.\n"
                    "- China's Micius satellite demonstrated entanglement-based QKD over "
                    "1,200 km in 2017."
                )
            )
        self.script["writer_calls"] += 1
        n = self.script["writer_calls"]
        return _FakeMessage(content=f"Draft v{n} about quantum entanglement in secure communication.")

    def with_structured_output(self, schema, include_raw=False):
        if schema is FactCheckVerdict:
            self.script["fact_checker_calls"] += 1
            n = self.script["fact_checker_calls"]
            if n == 1:
                verdict = FactCheckVerdict(
                    is_accurate=False,
                    corrections=[
                        "Draft claims entanglement allows faster-than-light data "
                        "transfer -- research notes don't support this; QKD only "
                        "detects eavesdropping, it doesn't transmit information "
                        "faster than light."
                    ],
                    confidence=0.85,
                )
            else:
                verdict = FactCheckVerdict(is_accurate=True, corrections=[], confidence=0.95)
            return _FakeStructured(verdict)
        if schema is EditorVerdict:
            self.script["editor_calls"] += 1
            n = self.script["editor_calls"]
            if n == 1:
                verdict = EditorVerdict(approved=False, issues=["Opening line is a generic greeting -- cut it."])
            else:
                verdict = EditorVerdict(approved=True, issues=[])
            return _FakeStructured(verdict)
        raise AssertionError(f"unexpected schema {schema}")


def run():
    script = {"writer_calls": 0, "fact_checker_calls": 0, "editor_calls": 0}

    call_index = {"n": 0}

    def fake_get_llm(*args, **kwargs):
        call_index["n"] += 1
        llm = _FakeLLM(script)
        # research_node's very first get_llm() call in this run is call #1
        # (before any writer/critic calls happen); mark it so invoke()
        # returns research notes instead of draft text.
        if call_index["n"] == 1:
            llm.script["_is_research_call"] = True
        return llm

    with patch("src.nodes.get_llm", side_effect=fake_get_llm):
        # Import graph.py AFTER the patch is active isn't required since
        # the patch targets src.nodes.get_llm by reference at call time,
        # not import time -- but we still import here, inside the patch
        # context, to keep everything self-contained in one place.
        from src.graph import qa_passed, run_pipeline

        final_state = run_pipeline(TOPIC)

    assert script["writer_calls"] == 2, script
    assert script["fact_checker_calls"] == 2, script
    assert script["editor_calls"] == 2, script
    assert final_state["revision_count"] == 2
    assert qa_passed(final_state)
    assert final_state["feedback"] == []
    print("\nOK: graph.py dry run -- one full loop-back cycle via the real compiled "
          "`app`, correct final state, streaming narration and summary table rendered above.")


if __name__ == "__main__":
    run()
