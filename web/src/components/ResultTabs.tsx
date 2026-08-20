import { useState } from "react";
import type { RunState } from "../types";
import PostPreviewCard from "./PostPreviewCard";

interface Props {
  run: RunState;
  onRetry?: () => void;
}

const STATUS_BADGE: Record<RunState["status"], { label: string; className: string }> = {
  running: { label: "Running", className: "bg-violet-500/15 text-violet-300 border-violet-500/30" },
  approved: { label: "Approved", className: "bg-emerald-500/15 text-emerald-300 border-emerald-500/30" },
  stopped: { label: "Needs review", className: "bg-amber-500/15 text-amber-300 border-amber-500/30" },
  error: { label: "Failed", className: "bg-red-500/15 text-red-300 border-red-500/30" },
};

const NODE_LABELS: Record<string, string> = {
  researcher: "Researcher",
  writer: "Writer",
  fact_checker: "Fact Checker",
  editor: "Editor",
};

function formatMs(ms: number): string {
  return ms >= 1000 ? `${(ms / 1000).toFixed(1)}s` : `${Math.round(ms)}ms`;
}

type Tab = "content" | "audit" | "telemetry";

function MetricCard({ label, value, sub }: { label: string; value: string; sub?: string }) {
  return (
    <div className="rounded-xl border border-zinc-800 bg-zinc-950/40 p-4">
      <p className="text-[11px] font-medium text-zinc-500 uppercase tracking-wide">{label}</p>
      <p className="text-2xl font-semibold text-zinc-100 mt-1.5">{value}</p>
      {sub && <p className="text-[11px] text-zinc-500 mt-1">{sub}</p>}
    </div>
  );
}

export default function ResultTabs({ run, onRetry }: Props) {
  const [copied, setCopied] = useState(false);
  const [tab, setTab] = useState<Tab>("content");
  const badge = STATUS_BADGE[run.status];
  const hasDraft = Boolean(run.draft && run.draft.trim());
  const failedWithNoDraft = run.status !== "running" && run.status !== "error" && !hasDraft;

  async function copyDraft() {
    if (!run.draft) return;
    await navigator.clipboard.writeText(run.draft);
    setCopied(true);
    setTimeout(() => setCopied(false), 1600);
  }

  return (
    <div className="rounded-2xl border border-zinc-800 bg-zinc-900/40 backdrop-blur-sm overflow-hidden animate-fade-in-up">
      <div className="px-6 py-4 border-b border-zinc-800/80 flex items-center justify-between">
        <div>
          <h3 className="font-semibold text-zinc-100">{run.label}</h3>
          {run.isDemo && <p className="text-[11px] text-violet-400 mt-0.5">🎬 Cached demo trace — not a live run</p>}
        </div>
        <span className={`text-xs font-medium px-2.5 py-1 rounded-full border ${badge.className}`}>
          {failedWithNoDraft ? "No output" : badge.label}
        </span>
      </div>

      {run.rateLimited && (
        <div className="mx-6 mt-4 rounded-lg bg-amber-500/10 border border-amber-500/25 px-3 py-2 text-xs text-amber-300">
          ⚠ Hit the Gemini API rate limit during this run — some cycles may have been skipped.
        </div>
      )}

      {run.status === "error" && (
        <div className="mx-6 mt-4 rounded-lg bg-red-500/10 border border-red-500/25 px-3 py-2 text-xs text-red-300">
          {run.errorMessage || "Something went wrong generating this piece."}
        </div>
      )}

      {failedWithNoDraft && (
        <div className="mx-6 my-5 rounded-xl border border-red-500/20 bg-red-500/5 p-4 space-y-2.5">
          <p className="text-sm text-red-300 font-medium">No draft was produced.</p>
          <p className="text-xs text-zinc-400 leading-relaxed">
            The pipeline ran all {run.revisionCount ?? run.revision} revision attempt
            {(run.revisionCount ?? run.revision) === 1 ? "" : "s"} but never got a draft past the QA loop.
          </p>
          {run.telemetry && (
            <ul className="text-xs text-zinc-400 space-y-1">
              {Object.entries(run.telemetry.per_node)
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
              onClick={onRetry}
              className="text-xs font-medium rounded-lg border border-red-500/30 px-3 py-1.5 text-red-300 hover:bg-red-500/10 transition"
            >
              Retry this run
            </button>
          )}
        </div>
      )}

      {hasDraft && (
        <>
          <div className="flex border-b border-zinc-800/80 px-6">
            {(
              [
                ["content", "📄 Generated Content"],
                ["audit", "🔍 Factual Audit Trail"],
                ["telemetry", "📊 Telemetry & Performance"],
              ] as [Tab, string][]
            ).map(([key, tabLabel]) => (
              <button
                key={key}
                onClick={() => setTab(key)}
                className={`text-[13px] font-medium px-3.5 py-3 -mb-px border-b-2 transition ${
                  tab === key
                    ? "border-violet-500 text-violet-300"
                    : "border-transparent text-zinc-500 hover:text-zinc-300"
                }`}
              >
                {tabLabel}
              </button>
            ))}
          </div>

          <div className="px-6 py-5">
            {tab === "content" && (
              <div className="space-y-4">
                <PostPreviewCard format={run.format} draft={run.draft ?? ""} />

                <button
                  onClick={copyDraft}
                  className="w-full rounded-xl bg-gradient-to-r from-violet-600 to-fuchsia-600 hover:from-violet-500 hover:to-fuchsia-500 text-white font-semibold py-3 text-sm transition shadow-lg shadow-violet-900/30"
                >
                  {copied ? "✅ Copied to clipboard" : "📋 Copy Post to Clipboard"}
                </button>

                <div className="flex items-center justify-between flex-wrap gap-2">
                  {run.status === "stopped" && onRetry ? (
                    <button
                      onClick={onRetry}
                      className="text-xs font-medium rounded-lg border border-amber-500/30 px-3 py-1.5 text-amber-300 hover:bg-amber-500/10 transition"
                    >
                      Retry for a cleaner pass
                    </button>
                  ) : (
                    <span />
                  )}
                  <span className="text-[11px] text-zinc-500 font-mono">
                    {run.revisionCount ?? run.revision} draft{(run.revisionCount ?? run.revision) === 1 ? "" : "s"} produced
                  </span>
                </div>
              </div>
            )}

            {tab === "audit" && (
              <div className="space-y-5">
                <div>
                  <p className="text-[11px] font-medium text-zinc-500 uppercase tracking-wide mb-2">
                    Sources pulled ({run.sources?.length ?? 0})
                  </p>
                  {run.sources && run.sources.length > 0 ? (
                    <ul className="space-y-1.5">
                      {run.sources.map((url) => (
                        <li key={url}>
                          <a
                            href={url}
                            target="_blank"
                            rel="noreferrer"
                            className="text-xs text-violet-400 hover:text-violet-300 break-all underline decoration-violet-500/30 underline-offset-2"
                          >
                            {url}
                          </a>
                        </li>
                      ))}
                    </ul>
                  ) : (
                    <p className="text-xs text-zinc-600">No source URLs were captured for this run.</p>
                  )}
                </div>

                <div>
                  <p className="text-[11px] font-medium text-zinc-500 uppercase tracking-wide mb-2">
                    Fact Checker verification history
                  </p>
                  <div className="space-y-2">
                    {(run.factCheckHistory ?? []).map((entry, i) => (
                      <div key={i} className="rounded-lg border border-zinc-800 bg-zinc-950/40 p-3">
                        <div className="flex items-center justify-between mb-1.5">
                          <span className="text-xs font-medium text-zinc-300">
                            Cycle {entry.cycle + 1}
                            <span className="text-zinc-600 font-normal"> · confidence {(entry.confidence * 100).toFixed(0)}%</span>
                          </span>
                          <span
                            className={`text-[10.5px] font-medium px-2 py-0.5 rounded-full border ${
                              entry.is_accurate
                                ? "bg-emerald-500/15 text-emerald-300 border-emerald-500/30"
                                : "bg-red-500/15 text-red-300 border-red-500/30"
                            }`}
                          >
                            {entry.is_accurate ? "Passed" : "Flagged"}
                          </span>
                        </div>
                        {entry.corrections.length > 0 ? (
                          <ul className="space-y-1 mt-1.5">
                            {entry.corrections.map((c, j) => (
                              <li key={j} className="text-xs text-zinc-400 leading-relaxed">
                                • {c}
                              </li>
                            ))}
                          </ul>
                        ) : (
                          <p className="text-xs text-zinc-500">No issues found — every claim checked out.</p>
                        )}
                      </div>
                    ))}
                    {(run.factCheckHistory ?? []).length === 0 && (
                      <p className="text-xs text-zinc-600">No fact-check history recorded for this run.</p>
                    )}
                  </div>
                </div>

                {run.researchNotes && (
                  <div>
                    <p className="text-[11px] font-medium text-zinc-500 uppercase tracking-wide mb-2">Research notes</p>
                    <div className="rounded-lg bg-zinc-950/40 border border-zinc-800 p-3 max-h-48 overflow-y-auto">
                      <pre className="whitespace-pre-wrap font-sans text-xs text-zinc-400 leading-relaxed">
                        {run.researchNotes}
                      </pre>
                    </div>
                  </div>
                )}
              </div>
            )}

            {tab === "telemetry" && run.telemetry && (
              <div className="space-y-5">
                <div className="grid grid-cols-3 gap-3">
                  <MetricCard label="Total latency" value={formatMs(run.telemetry.total.latency_ms)} />
                  <MetricCard
                    label="Token usage"
                    value={run.telemetry.total.total_tokens.toLocaleString()}
                    sub={`${run.telemetry.total.prompt_tokens.toLocaleString()} in · ${run.telemetry.total.completion_tokens.toLocaleString()} out`}
                  />
                  <MetricCard
                    label="Revision cycles"
                    value={String(run.revisionCount ?? run.revision)}
                    sub={run.telemetry.total.failures > 0 ? `${run.telemetry.total.failures} failed call(s)` : undefined}
                  />
                </div>

                <div className="overflow-x-auto">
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
                      {Object.entries(run.telemetry.per_node).map(([node, stats]) => (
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
                    </tbody>
                  </table>
                </div>
              </div>
            )}
          </div>
        </>
      )}
    </div>
  );
}
