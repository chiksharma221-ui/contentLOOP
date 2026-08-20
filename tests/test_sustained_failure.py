"""
Regression test for the infinite-loop bug found during Phase 3 live
testing: a sustained LLM failure (network block, provider outage, bad
key) must still cause the graph to stop at MAX_REVISIONS, not loop
forever. Every fake LLM call below raises, simulating a total outage.
"""

from __future__ import annotations

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("GOOGLE_API_KEY", "test-key-not-real")

from unittest.mock import patch


class _AlwaysFailsLLM:
    def bind_tools(self, tools):
        return self

    def invoke(self, messages):
        raise ConnectionError("simulated: proxy blocked (403 Forbidden)")

    def with_structured_output(self, schema, include_raw=False):
        return self  # .invoke() below raises regardless of schema


def run():
    from src.graph import MAX_REVISIONS, app
    from src.state import create_initial_state, qa_passed, revisions_exhausted

    with patch("src.nodes.get_llm", return_value=_AlwaysFailsLLM()):
        result = app.invoke(
            create_initial_state("test topic under total outage"),
            config={"recursion_limit": 30},
        )

    print(f"revision_count = {result['revision_count']} (MAX_REVISIONS = {MAX_REVISIONS})")
    print(f"fact_check_passed = {result['fact_check_passed']}")
    print(f"editor_approved = {result['editor_approved']}")
    print(f"writer telemetry calls recorded = {len(result['telemetry'].get('writer', []))}")

    assert result["revision_count"] == MAX_REVISIONS, (
        f"expected the loop to stop exactly at MAX_REVISIONS={MAX_REVISIONS}, "
        f"got revision_count={result['revision_count']} -- infinite-loop bug is back"
    )
    assert revisions_exhausted(result)
    assert not qa_passed(result)  # never succeeded, correctly reported as not-approved
    assert all(not r["success"] for r in result["telemetry"]["writer"])

    print("\nOK: sustained failure correctly stops at MAX_REVISIONS instead of looping forever")


if __name__ == "__main__":
    run()
