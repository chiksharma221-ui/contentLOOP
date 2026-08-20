import { PIPELINE_STAGES, type PipelineNode, type StageStatus } from "../types";

interface Props {
  stages: Record<PipelineNode, StageStatus>;
  revision: number;
  terminal: boolean; // true once the format has reached a final status (approved/stopped/error)
}

export default function StageStepper({ stages, revision, terminal }: Props) {
  // The "active" stage is the first pending one, scanning in pipeline
  // order -- see App.tsx's reducer comment for why this derivation is
  // safe even though writer/fact_checker/editor can cycle more than once.
  const activeIndex = terminal
    ? -1
    : PIPELINE_STAGES.findIndex((s) => stages[s.node] === "pending");

  return (
    <div className="space-y-2">
      <div className="flex items-center gap-1.5">
        {PIPELINE_STAGES.map((stage, i) => {
          // A node that errored out keeps that "failed" flag even once
          // the run is terminal -- unlike "done", it must never be
          // silently downgraded to "pending", or the UI would claim a
          // node never ran when it actually ran and errored.
          const status: StageStatus =
            stages[stage.node] === "failed"
              ? "failed"
              : terminal
                ? stages[stage.node] === "done"
                  ? "done"
                  : "pending"
                : i === activeIndex
                  ? "active"
                  : stages[stage.node];

          return (
            <div key={stage.node} className="flex items-center flex-1 last:flex-none">
              <div className="flex flex-col items-center gap-1.5 min-w-[64px]">
                <div
                  className={`h-2.5 w-2.5 rounded-full transition-colors ${
                    status === "done"
                      ? "bg-emerald-500"
                      : status === "failed"
                        ? "bg-red-500"
                        : status === "active"
                          ? "bg-violet-500 pulse-ring"
                          : "bg-zinc-700"
                  }`}
                />
                <span
                  className={`text-[11px] whitespace-nowrap ${
                    status === "done"
                      ? "text-emerald-400"
                      : status === "failed"
                        ? "text-red-400"
                        : status === "active"
                          ? "text-violet-300 font-medium"
                          : "text-zinc-600"
                  }`}
                >
                  {stage.verb}
                </span>
              </div>
              {i < PIPELINE_STAGES.length - 1 && (
                <div
                  className={`h-px flex-1 mx-1 mb-4 ${
                    status === "done" ? "bg-emerald-500/40" : status === "failed" ? "bg-red-500/30" : "bg-zinc-800"
                  }`}
                />
              )}
            </div>
          );
        })}
      </div>
      {revision > 0 && (
        <div className="text-[11px] text-zinc-500 text-center">
          Revision {revision}
          {!terminal && <span className="text-zinc-600"> / up to 3</span>}
        </div>
      )}
    </div>
  );
}
