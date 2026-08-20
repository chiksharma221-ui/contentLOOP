import { useState } from "react";
import type { FormatRunState } from "../types";
import StageStepper from "./StageStepper";

interface Props {
  state: FormatRunState;
  onRetry?: (key: string) => void;
}

const STATUS_BADGE: Record<FormatRunState["status"], { label: string; className: string }> = {
  running: { label: "Running", className: "bg-violet-500/15 text-violet-300 border-violet-500/30" },
  approved: { label: "Approved", className: "bg-emerald-500/15 text-emerald-300 border-emerald-500/30" },
  stopped: { label: "Needs review", className: "bg-amber-500/15 text-amber-300 border-amber-500/30" },
  error: { label: "Failed", className: "bg-red-500/15 text-red-300 border-red-500/30" },
};

// Telemetry is keyed by node.py's internal node names (researcher, writer,
// fact_checker, editor) -- distinct from the "*_node" identifiers the
// stepper uses for LangGraph's node registration. Kept as two vocabularies
// on purpose (see types.ts/state.py comments); this just bridges them for
// display.
const NODE_LABELS: Record<string, string> = {
  researcher: "Researcher",
  writer: "Writer",
  fact_checker: "Fact Checker",
  editor: "Editor",
};

function formatMs(ms: number): string {
  return ms >= 1000 ? `${(ms / 1000).toFixed(1)}s` : `${Math.round(ms)}ms`;
}

export default function FormatCard({ state, onRetry }: Props) {
  const [copied, setCopied] = useState(false);
  const [showTelemetry, setShowTelemetry] = useState(false);
  const badge = STATUS_BADGE[state.status];
  const terminal = state.status !== "running";
  const hasDraft = Boolean(state.draft && state.draft.trim());
  const failedWithNoDraft = terminal && state.status !== "error" && !hasDraft;

  async function copyDraft() {
    if (!state.draft) return;
    await navigator.clipboard.writeText(state.draft);
    setCopied(true);
    setTimeout(() => setCopied(false), 1600);
  }

  return (
    <div className="rounded-2xl border border-zinc-800 bg-zinc-900/40 backdrop-blur-sm overflow-hidden animate-fade-in-up">
      <div className="px-5 py-4 border-b border-zinc-800/80 flex items-center justify-between">
        <h3 className="font-semibold text-zinc-100">{state.label}</h3>
        <span className={`text-xs font-medium px-2.5 py-1 rounded-full border ${badge.className}`}>
          {failedWithNoDraft ? "No output" : badge.label}
        </span>
      </div>

      <div className="px-5 py-4">
        <StageStepper stages={state.stages} revision={state.revision} terminal={terminal} />
      </div>

      {state.rateLimited && (
        <div className="mx-5 mb-4 rounded-lg bg-amber-500/10 border border-amber-500/25 px-3 py-2 text-xs text-amber-300">
          ⚠ Hit the Gemini API rate limit during this run — some cycles may have been skipped. Free-tier quotas are
          low (often 20 requests/day per model); consider enabling billing or trying again later.
        </div>
      )}

      {state.status === "error" && (
        <div className="mx-5 mb-4 rounded-lg bg-red-500/10 border border-red-500/25 px-3 py-2 text-xs text-red-300">
          {state.errorMessage || "Something went wrong generating this piece."}
        </div>
      )}

      {/* The pipeline ran to a terminal state but never produced usable
          content -- e.g. every Writer attempt across all 3 revisions hit a
          rate limit. Showing nothing here (the old behavior) looked like a
          silent success: every stage dot was green with no explanation for
          the missing draft. This makes the actual failure legible. */}
      {failedWithNoDraft && (
        <div className="mx-5 mb-5 rounded-xl border border-red-500/20 bg-red-500/5 p-4 space-y-2.5">
          <p className="text-sm text-red-300 font-medium">No draft was produced.</p>
          <p className="text-xs text-zinc-400 leading-relaxed">
            The pipeline ran all {state.revisionCount ?? state.revision} revision attempt
            {(state.revisionCount ?? state.revision) === 1 ? "" : "s"} but never got a draft past the QA loop.
          </p>
          {state.telemetry && (
            <ul className="text-xs text-zinc-400 space-y-1">
              {Object.entries(state.telemetry.per_node)
                .filter(([, stats]) => stats.failures > 0)
                .map(([node, stats]) => (
                  <li key={node} className="flex flex-col gap-0.5">
                    <span>
                      <span className="text-red-400 font-medium">{NODE_LABELS[node] ?? node}</span>: {stats.failures}/
                      {stats.calls} call{stats.calls === 1 ? "" : "s"} failed
                    </span>
                    {stats.last_error && (
                      <span className="text-zinc-500 font-mono text-[10.5px] break-words">{stats.last_error}</span>
                    )}
                  </li>
                ))}
            </ul>
          )}
          {onRetry && (
            <button
              onClick={() => onRetry(state.key)}
              className="text-xs font-medium rounded-lg border border-red-500/30 px-3 py-1.5 text-red-300 hover:bg-red-500/10 transition"
            >
              Retry this format
            </button>
          )}
        </div>
      )}

      {hasDraft && (
        <div className="px-5 pb-5 space-y-3">
          <div className="rounded-xl bg-zinc-950/60 border border-zinc-800 p-4 max-h-80 overflow-y-auto">
            <pre className="whitespace-pre-wrap font-sans text-sm text-zinc-200 leading-relaxed">{state.draft}</pre>
          </div>

          <div className="flex items-center justify-between flex-wrap gap-2">
            <div className="flex items-center gap-2">
              <button
                onClick={copyDraft}
                className="text-xs font-medium rounded-lg border border-zinc-700 px-3 py-1.5 text-zinc-300 hover:bg-zinc-800 transition"
              >
                {copied ? "Copied ✓" : "Copy to clipboard"}
              </button>
              {state.status === "stopped" && onRetry && (
                <button
                  onClick={() => onRetry(state.key)}
                  className="text-xs font-medium rounded-lg border border-amber-500/30 px-3 py-1.5 text-amber-300 hover:bg-amber-500/10 transition"
                >
                  Retry for a cleaner pass
                </button>
              )}
            </div>
            {state.telemetry && (
              <div className="text-[11px] text-zinc-500 font-mono">
                {state.telemetry.total.total_tokens.toLocaleString()} tokens · {(state.telemetry.total.latency_ms / 1000).toFixed(1)}s
                {" "}· {state.revisionCount ?? state.revision} draft{(state.revisionCount ?? state.revision) === 1 ? "" : "s"}
              </div>
            )}
          </div>
        </div>
      )}

      {state.telemetry && (
        <div className="border-t border-zinc-800/80">
          <button
            onClick={() => setShowTelemetry((v) => !v)}
            className="w-full px-5 py-2.5 flex items-center justify-between text-xs text-zinc-500 hover:text-zinc-300 transition"
          >
            <span className="font-medium">Pipeline telemetry</span>
            <span>{showTelemetry ? "hide ▲" : "show ▼"}</span>
          </button>
          {showTelemetry && (
            <div className="px-5 pb-4 overflow-x-auto">
              <table className="w-full text-[11px] font-mono text-zinc-400 border-collapse">
                <thead>
                  <tr className="text-zinc-500 border-b border-zinc-800">
                    <th className="text-left font-medium py-1.5 pr-3">node</th>
                    <th className="text-right font-medium py-1.5 px-3">calls</th>
                    <th className="text-right font-medium py-1.5 px-3">fail</th>
                    <th className="text-right font-medium py-1.5 px-3">prompt tok</th>
                    <th className="text-right font-medium py-1.5 px-3">out tok</th>
                    <th className="text-right font-medium py-1.5 pl-3">latency</th>
                  </tr>
                </thead>
                <tbody>
                  {Object.entries(state.telemetry.per_node).map(([node, stats]) => (
                    <tr key={node} className="border-b border-zinc-900">
                      <td className="py-1.5 pr-3 text-zinc-300">{NODE_LABELS[node] ?? node}</td>
                      <td className="text-right py-1.5 px-3">{stats.calls}</td>
                      <td className={`text-right py-1.5 px-3 ${stats.failures > 0 ? "text-red-400" : ""}`}>
                        {stats.failures}
                      </td>
                      <td className="text-right py-1.5 px-3">{stats.prompt_tokens.toLocaleString()}</td>
                      <td className="text-right py-1.5 px-3">{stats.completion_tokens.toLocaleString()}</td>
                      <td className="text-right py-1.5 pl-3">{formatMs(stats.latency_ms)}</td>
                    </tr>
                  ))}
                  <tr className="text-zinc-300 font-medium">
                    <td className="py-1.5 pr-3">total</td>
                    <td className="text-right py-1.5 px-3">{state.telemetry.total.calls}</td>
                    <td className="text-right py-1.5 px-3">{state.telemetry.total.failures}</td>
                    <td className="text-right py-1.5 px-3">{state.telemetry.total.prompt_tokens.toLocaleString()}</td>
                    <td className="text-right py-1.5 px-3">
                      {state.telemetry.total.completion_tokens.toLocaleString()}
                    </td>
                    <td className="text-right py-1.5 pl-3">{formatMs(state.telemetry.total.latency_ms)}</td>
                  </tr>
                </tbody>
              </table>
            </div>
          )}
        </div>
      )}
    </div>
  );
}
