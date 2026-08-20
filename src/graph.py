"""
graph.py
--------
Phase 3: wires nodes.py's four agent functions into a single cyclic
LangGraph `StateGraph`, plus a rich-powered CLI for running it.

Topology (linear chain with one conditional loop-back):

    START -> researcher_node -> writer_node -> fact_checker_node -> editor_node
                                     ^                                    |
                                     |         should_continue()          |
                                     +---------- "writer_node" -----------+
                                                       |
                                                    "END"
                                                       v
                                                      END

Deliberately sequential (fact_checker_node -> editor_node), not a
fan-out/join of the two critics: running the Editor even when the Fact
Checker already failed means the Writer gets BOTH critics' feedback in a
single revision prompt, instead of burning a whole extra MAX_REVISIONS
cycle discovering style issues only after the facts are fixed. The
tradeoff is one extra sequential LLM call on an already-doomed draft,
which is cheap next to an extra full Writer round-trip. (nodes.py's own
smoke test proves a parallel fan-out/join wiring of the two critics also
works, if latency ever matters more than that tradeoff -- see
tests/test_nodes_smoke.py.)

Note on naming: nodes.py exports the Researcher's node function as
`research_node` (not `researcher_node`); the graph node id below is still
"researcher_node" for symmetry with the other three, since add_node's
first argument is just a string key, independent of the callable's actual
name.
"""

from __future__ import annotations

import argparse
import sys
import time

from langgraph.errors import GraphRecursionError
from langgraph.graph import END, START, StateGraph
from rich.console import Console
from rich.panel import Panel
from rich.table import Table

from src.nodes import editor_node, fact_checker_node, research_node, writer_node
from src.state import (
    MAX_REVISIONS,
    GraphState,
    create_initial_state,
    qa_passed,
    revisions_exhausted,
)
from src.telemetry import summarize_telemetry

console = Console()


# ==========================================================================
# Conditional routing
# ==========================================================================


def should_continue(state: GraphState) -> str:
    """Conditional edge attached after editor_node.

    Three outcomes, checked in order:
      1. Both critics approved this draft -> stop, success.
      2. At least one critic didn't, but the Writer still has budget left
         -> loop back to writer_node for another revision.
      3. At least one critic didn't, AND the budget is exhausted -> stop,
         but loudly, since silently returning a draft nobody approved is
         exactly the kind of failure a demo/production system should
         never paper over.

    Uses `qa_passed`/`revisions_exhausted` from state.py rather than
    re-deriving the comparison against MAX_REVISIONS here, so the cap
    can't drift out of sync between the two modules.
    """
    if qa_passed(state):
        return "END"

    if not revisions_exhausted(state):
        return "writer_node"

    run_cap = state.get("max_revisions", MAX_REVISIONS)
    console.print(
        Panel(
            f"Stopping after {state['revision_count']}/{run_cap} Writer attempts "
            "without full QA approval.\n"
            f"fact_check_passed=[bold]{state['fact_check_passed']}[/bold]   "
            f"editor_approved=[bold]{state['editor_approved']}[/bold]",
            title="[bold red]MAX REVISIONS REACHED[/bold red]",
            border_style="red",
        )
    )
    return "END"


# ==========================================================================
# Graph construction
# ==========================================================================

workflow = StateGraph(GraphState)

workflow.add_node("researcher_node", research_node)
workflow.add_node("writer_node", writer_node)
workflow.add_node("fact_checker_node", fact_checker_node)
workflow.add_node("editor_node", editor_node)

workflow.add_edge(START, "researcher_node")
workflow.add_edge("researcher_node", "writer_node")
workflow.add_edge("writer_node", "fact_checker_node")
workflow.add_edge("fact_checker_node", "editor_node")
workflow.add_conditional_edges(
    "editor_node",
    should_continue,
    {"END": END, "writer_node": "writer_node"},
)

app = workflow.compile()


# ==========================================================================
# CLI: streaming execution + telemetry summary
# ==========================================================================

_NODE_LABELS = {
    "researcher_node": "Researching",
    "writer_node": "Drafting",
    "fact_checker_node": "Fact-checking",
    "editor_node": "Editing",
}

# Defense-in-depth, independent of should_continue()'s own MAX_REVISIONS
# check: the expected worst case is researcher(1) + MAX_REVISIONS * 3
# nodes-per-cycle (~10 supersteps total), so 30 leaves ample headroom
# while still being a hard, finite ceiling. This is NOT meant to be the
# thing that normally stops the loop -- should_continue()/revision_count
# should always trip first. It exists so that if that application-level
# guard is ever broken by a future change (as it briefly was: see the
# revision_count comment in nodes.py's writer_node except-block), the
# graph fails loudly with GraphRecursionError instead of spinning
# forever, the way an earlier version of this file did against a
# persistently failing LLM call.
_RECURSION_LIMIT = 30


def _print_telemetry_line(records: list) -> None:
    for record in records:
        status = "[green]ok[/green]" if record["success"] else "[bold red]FAILED[/bold red]"
        usage = record["token_usage"]
        detail = f"    latency={record['latency_ms']:.0f}ms  tokens={usage.get('total_tokens', 0)}  {status}"
        if not record["success"] and record.get("error"):
            detail += f"  [dim]({record['error']})[/dim]"
        console.print(detail)


def _build_summary_table(state: GraphState, wall_elapsed_ms: float) -> Table:
    """Render `summarize_telemetry(state)` as a rich Table. The
    aggregation itself lives in telemetry.py, shared with the API layer's
    SSE `format_complete` event -- this function is purely presentation.
    """
    summary = summarize_telemetry(state)

    table = Table(title="Telemetry Summary", show_lines=False)
    table.add_column("Node")
    table.add_column("Calls", justify="right")
    table.add_column("Failures", justify="right")
    table.add_column("Prompt Tokens", justify="right")
    table.add_column("Completion Tokens", justify="right")
    table.add_column("Total Tokens", justify="right")
    table.add_column("Total Latency (ms)", justify="right")

    for node_name, stats in summary["per_node"].items():
        table.add_row(
            node_name,
            str(stats["calls"]),
            str(stats["failures"]),
            str(stats["prompt_tokens"]),
            str(stats["completion_tokens"]),
            str(stats["total_tokens"]),
            f"{stats['latency_ms']:.0f}",
        )

    total = summary["total"]
    table.add_section()
    table.add_row(
        "[bold]TOTAL[/bold]",
        f"[bold]{total['calls']}[/bold]",
        f"[bold]{total['failures']}[/bold]",
        f"[bold]{total['prompt_tokens']}[/bold]",
        f"[bold]{total['completion_tokens']}[/bold]",
        f"[bold]{total['total_tokens']}[/bold]",
        f"[bold]{total['latency_ms']:.0f}[/bold]",
    )
    table.caption = (
        f"Wall-clock time for the whole run: {wall_elapsed_ms:.0f}ms "
        "(includes graph scheduling/tool-loop overhead not captured by summed call latency above)"
    )
    return table


def run_pipeline(
    topic: str,
    *,
    content_format: str = "linkedin",
    user_provided_facts: str = "",
    tone: str = "",
    max_revisions: int = MAX_REVISIONS,
    fact_check_strictness: str = "standard",
) -> GraphState:
    """Run the full graph for `topic`, streaming node transitions to the
    console as they happen, then print the final draft and a telemetry
    summary. Returns the final `GraphState`.

    Split out from the `__main__` block so it's callable directly --
    from tests, from the FastAPI/SSE layer (api/jobs.py runs one call per
    selected format), from a REPL -- without going through `input()`.

    Uses combined stream_mode=["updates", "values"]: "updates" chunks
    (per-node partial diffs) drive the live narration and per-call
    telemetry lines; "values" chunks (full state snapshots) are used
    purely to capture the final merged state without a second, redundant
    `.invoke()` call (which would re-run every LLM call a second time).
    """
    initial_state = create_initial_state(
        topic,
        content_format=content_format,
        user_provided_facts=user_provided_facts,
        tone=tone,
        max_revisions=max_revisions,
        fact_check_strictness=fact_check_strictness,
    )

    console.rule("[bold cyan]Cyclic Content Pipeline[/bold cyan]")
    console.print(f"Topic: [bold]{topic}[/bold]   Format: [bold]{content_format}[/bold]\n")

    wall_start = time.monotonic()
    final_state: GraphState = initial_state

    try:
        stream = app.stream(
            initial_state,
            stream_mode=["updates", "values"],
            config={"recursion_limit": _RECURSION_LIMIT},
        )
        for mode, chunk in stream:
            if mode == "values":
                final_state = chunk
                continue
            # mode == "updates": {node_name: partial_update}
            for node_name, partial in chunk.items():
                label = _NODE_LABELS.get(node_name, node_name)
                console.print(f"[dim]→[/dim] [bold yellow]{label}[/bold yellow] ([cyan]{node_name}[/cyan])")
                for records in partial.get("telemetry", {}).values():
                    _print_telemetry_line(records)
    except GraphRecursionError:
        console.print(
            Panel(
                f"Hit the hard recursion ceiling ({_RECURSION_LIMIT} supersteps) without "
                "should_continue() ever routing to END. This means the application-level "
                "loop guard (revision_count / MAX_REVISIONS) failed to trip -- that's a bug "
                "to investigate in state.py/nodes.py, not an expected outcome. The state "
                "captured below is from the last completed superstep before the ceiling hit.",
                title="[bold red]GRAPH RECURSION LIMIT HIT[/bold red]",
                border_style="red",
            )
        )

    wall_elapsed_ms = (time.monotonic() - wall_start) * 1000

    console.print()
    status = "[bold green]APPROVED[/bold green]" if qa_passed(final_state) else "[bold red]STOPPED (not fully approved)[/bold red]"
    console.print(
        Panel(
            final_state["current_draft"] or "[dim](no draft produced)[/dim]",
            title=f"Final Draft -- {status}",
            border_style="green" if qa_passed(final_state) else "red",
        )
    )
    console.print()
    console.print(_build_summary_table(final_state, wall_elapsed_ms))

    return final_state


def main() -> None:
    parser = argparse.ArgumentParser(description="Run the cyclic multi-agent content pipeline.")
    parser.add_argument(
        "topic",
        nargs="?",
        default=None,
        help="Topic to write about. If omitted, you'll be prompted interactively.",
    )
    parser.add_argument(
        "--format",
        dest="content_format",
        default="linkedin",
        help="Target platform/format: linkedin, twitter, instagram, facebook, threads, blog, "
        "or any other platform name (falls back to a generic template). Default: linkedin.",
    )
    parser.add_argument(
        "--facts",
        dest="user_provided_facts",
        default="",
        help="User-supplied facts the web can't find (e.g. 'Codeforces Expert, rating 1847').",
    )
    parser.add_argument(
        "--tone",
        dest="tone",
        default="",
        help="Tone/audience guidance (e.g. 'casual, for fellow students').",
    )
    parser.add_argument(
        "--max-revisions",
        dest="max_revisions",
        type=int,
        default=MAX_REVISIONS,
        choices=[1, 2, 3],
        help="Cap on Writer invocations for this run (1-3). Default: 3.",
    )
    parser.add_argument(
        "--strictness",
        dest="fact_check_strictness",
        default="standard",
        choices=["lenient", "standard", "strict"],
        help="How aggressively the Fact Checker flags claims. Default: standard.",
    )
    args = parser.parse_args()

    topic = args.topic or input("Enter a topic for the content pipeline: ").strip()
    if not topic:
        console.print("[bold red]No topic provided, exiting.[/bold red]")
        sys.exit(1)

    run_pipeline(
        topic,
        content_format=args.content_format,
        user_provided_facts=args.user_provided_facts,
        tone=args.tone,
        max_revisions=args.max_revisions,
        fact_check_strictness=args.fact_check_strictness,
    )


if __name__ == "__main__":
    main()
