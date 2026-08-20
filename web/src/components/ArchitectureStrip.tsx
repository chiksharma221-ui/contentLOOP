// A compact, static visualization of the underlying LangGraph pipeline --
// shown on the landing page before anyone submits a topic. The point isn't
// decoration: it's showing, at a glance, that this is a real cyclic
// multi-agent graph with a bounded QA loop and per-call telemetry, not a
// single prompt wrapped in a form.
const NODES = [
  { label: "Researcher", detail: "web search, bounded tool loop" },
  { label: "Writer", detail: "drafts / revises" },
  { label: "Fact Checker", detail: "fails closed" },
  { label: "Editor", detail: "format rubric" },
];

const STACK = [
  "LangGraph",
  "Gemini 3.6",
  "FastAPI + SSE",
  "Pydantic verdicts",
  "Per-call telemetry",
];

export default function ArchitectureStrip() {
  return (
    <div className="max-w-3xl mx-auto mb-12 space-y-5">
      <div className="rounded-2xl border border-zinc-800 bg-zinc-900/30 backdrop-blur-sm px-5 py-6">
        <div className="flex items-center justify-between gap-1">
          {NODES.map((node, i) => (
            <div key={node.label} className="flex items-center flex-1 last:flex-none">
              <div className="flex flex-col items-center gap-1 min-w-[76px]">
                <div className="h-8 w-8 rounded-full bg-zinc-800 border border-zinc-700 flex items-center justify-center text-xs font-semibold text-zinc-300">
                  {i + 1}
                </div>
                <span className="text-xs font-medium text-zinc-200 text-center">{node.label}</span>
                <span className="text-[10px] text-zinc-500 text-center leading-tight">{node.detail}</span>
              </div>
              {i < NODES.length - 1 && <div className="h-px flex-1 mx-1 mb-6 bg-zinc-800" />}
            </div>
          ))}
        </div>
        <div className="flex justify-center mt-2">
          <div className="flex items-center gap-1.5 text-[11px] text-violet-400/80 border border-violet-500/20 bg-violet-500/5 rounded-full px-3 py-1">
            <span>↺</span>
            <span>Fact Checker / Editor route back to Writer, capped at 3 revisions</span>
          </div>
        </div>
      </div>

      <div className="flex flex-wrap items-center justify-center gap-2">
        {STACK.map((item) => (
          <span
            key={item}
            className="text-[11px] font-mono text-zinc-400 border border-zinc-800 rounded-full px-2.5 py-1 bg-zinc-900/40"
          >
            {item}
          </span>
        ))}
      </div>
    </div>
  );
}
