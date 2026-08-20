import { useEffect, useRef } from "react";
import type { RunState } from "../types";
import StageStepper from "./StageStepper";

interface Props {
  run: RunState;
}

export default function LiveExecutionPanel({ run }: Props) {
  const logEndRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    logEndRef.current?.scrollIntoView({ behavior: "smooth", block: "end" });
  }, [run.log.length]);

  return (
    <div className="rounded-2xl border border-zinc-800 bg-zinc-900/30 backdrop-blur-sm overflow-hidden">
      <div className="px-6 py-4 border-b border-zinc-800/80 flex items-center justify-between">
        <div>
          <h3 className="text-sm font-semibold text-zinc-200">{run.label}</h3>
          <p className="text-xs text-zinc-500 mt-0.5">Live Graph Execution</p>
        </div>
        <span className="flex items-center gap-2 text-xs text-violet-400">
          <span className="h-1.5 w-1.5 rounded-full bg-violet-500 pulse-ring" />
          running
        </span>
      </div>

      <div className="px-6 py-5 border-b border-zinc-800/60">
        <StageStepper stages={run.stages} revision={run.revision} terminal={false} />
      </div>

      {run.revision > 1 && (
        <div className="mx-6 mt-4 rounded-lg bg-amber-500/10 border border-amber-500/25 px-3 py-2 text-xs text-amber-300 flex items-center gap-2">
          <span>🔁</span>
          <span>Revision loop triggered — a critic sent this draft back to the Writer.</span>
        </div>
      )}

      {run.rateLimited && (
        <div className="mx-6 mt-3 rounded-lg bg-amber-500/10 border border-amber-500/25 px-3 py-2 text-xs text-amber-300">
          ⚠ Hit the Gemini API rate limit during this run.
        </div>
      )}

      <div className="px-6 py-4">
        <p className="text-[11px] font-medium text-zinc-500 mb-2 uppercase tracking-wide">Live log</p>
        <div className="rounded-xl bg-zinc-950/60 border border-zinc-800 p-3.5 h-56 overflow-y-auto font-mono text-[12px] leading-relaxed">
          {run.log.length === 0 && <p className="text-zinc-600">Waiting for the graph to start…</p>}
          {run.log.map((entry) => (
            <div key={entry.id} className="text-zinc-300 animate-fade-in-up">
              {entry.text}
            </div>
          ))}
          <div ref={logEndRef} />
        </div>
      </div>
    </div>
  );
}
