// Idle-state view of the right-hand "Live Graph Execution" panel: styled
// status cards for the 4 LangGraph nodes plus the revision-loop
// annotation, so the architecture is legible before anyone submits a run.
const NODES = [
  {
    label: "Researcher",
    detail: "Bounded web-search tool loop -- gathers facts, drops raw source URLs for the audit trail.",
    icon: "🔍",
  },
  {
    label: "Writer",
    detail: "Drafts (or revises) the piece from research notes, user facts, and prior critic feedback.",
    icon: "✍️",
  },
  {
    label: "Fact Checker",
    detail: "Verifies claims against ground truth. Fails closed -- an unverifiable draft never passes.",
    icon: "⚖️",
  },
  {
    label: "Editor",
    detail: "Checks style/structure against the target format's rubric.",
    icon: "🪄",
  },
];

const STACK = ["LangGraph", "Gemini 3.6", "FastAPI + SSE", "Pydantic verdicts", "Per-call telemetry"];

export default function PipelineOverview() {
  return (
    <div className="rounded-2xl border border-zinc-800 bg-zinc-900/30 backdrop-blur-sm p-6 space-y-6">
      <div>
        <h3 className="text-sm font-semibold text-zinc-200">Live Graph Execution</h3>
        <p className="text-xs text-zinc-500 mt-1">Idle -- run the pipeline to watch it execute node by node.</p>
      </div>

      <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
        {NODES.map((node, i) => (
          <div key={node.label} className="rounded-xl border border-zinc-800 bg-zinc-950/40 p-4 relative">
            <div className="flex items-start gap-3">
              <div className="h-8 w-8 rounded-lg bg-zinc-800/80 flex items-center justify-center text-sm shrink-0">
                {node.icon}
              </div>
              <div className="min-w-0">
                <div className="flex items-center gap-1.5">
                  <span className="text-[10px] font-mono text-zinc-600">{i + 1}</span>
                  <span className="text-sm font-medium text-zinc-200">{node.label}</span>
                </div>
                <p className="text-[11px] text-zinc-500 mt-1 leading-snug">{node.detail}</p>
              </div>
            </div>
          </div>
        ))}
      </div>

      <div className="flex items-center justify-center">
        <div className="flex items-center gap-1.5 text-[11px] text-violet-400/80 border border-violet-500/20 bg-violet-500/5 rounded-full px-3 py-1.5">
          <span>↺</span>
          <span>Fact Checker / Editor can route back to Writer, capped at a configurable revision limit</span>
        </div>
      </div>

      <div className="flex flex-wrap items-center gap-2 pt-1 border-t border-zinc-800/70">
        {STACK.map((item) => (
          <span
            key={item}
            className="text-[10.5px] font-mono text-zinc-500 border border-zinc-800 rounded-full px-2.5 py-1 bg-zinc-950/40"
          >
            {item}
          </span>
        ))}
      </div>
    </div>
  );
}
