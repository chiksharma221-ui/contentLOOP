// Mirrors the backend's dataclasses/TypedDicts (src/state.py's
// NodeExecutionRecord, src/telemetry.py's summarize_telemetry output,
// src/api/jobs.py's SSE event payloads). Kept as a hand-written parallel
// type rather than codegen from the Python side -- the surface is small
// and stable enough that the duplication is cheaper than a codegen step.

export interface TokenUsage {
  prompt_tokens?: number;
  completion_tokens?: number;
  total_tokens?: number;
}

export interface NodeExecutionRecord {
  cycle: number;
  started_at: string;
  latency_ms: number;
  token_usage: TokenUsage;
  model: string;
  success: boolean;
  error: string | null;
}

export interface TelemetryNodeStats {
  calls: number;
  failures: number;
  prompt_tokens: number;
  completion_tokens: number;
  total_tokens: number;
  latency_ms: number;
  last_error?: string | null;
}

export interface TelemetrySummary {
  per_node: Record<string, TelemetryNodeStats>;
  total: TelemetryNodeStats;
}

// One fact_checker_node pass -- state.py's `fact_check_history` accumulates
// one of these per revision cycle, so the Audit Trail tab can show the
// whole verification history, not just the final cycle's verdict.
export interface FactCheckHistoryEntry {
  cycle: number;
  is_accurate: boolean;
  confidence: number;
  corrections: string[];
}

// Node-specific summary attached to a node_complete event -- lets the live
// log feed say something real ("2 issues found") instead of a generic
// "node finished" line, without shipping the full verdict mid-run.
export interface NodeDetail {
  sources_count?: number; // researcher_node
  passed?: boolean; // fact_checker_node
  approved?: boolean; // editor_node
  issues_count?: number; // fact_checker_node / editor_node
}

export type FormatStatus = "approved" | "stopped";

export type SSEEvent =
  | { type: "format_start"; format: string; label: string }
  | {
      type: "node_complete";
      format: string;
      node: string;
      telemetry: NodeExecutionRecord[];
      rate_limited: boolean;
      success: boolean;
      detail?: NodeDetail;
    }
  | {
      type: "format_complete";
      format: string;
      label: string;
      status: FormatStatus;
      draft: string;
      revision_count: number;
      telemetry: TelemetrySummary;
      research_notes: string;
      sources: string[];
      fact_check_history: FactCheckHistoryEntry[];
    }
  | { type: "format_error"; format: string; label: string; message: string }
  | { type: "job_complete" }
  | { type: "error"; message: string };

export interface FormatOption {
  key: string;
  label: string;
  description: string;
}

// The four graph nodes, in pipeline order -- used to drive the stepper UI.
export const PIPELINE_STAGES = [
  { node: "researcher_node", label: "Researcher", verb: "Researching" },
  { node: "writer_node", label: "Writer", verb: "Drafting" },
  { node: "fact_checker_node", label: "Fact Checker", verb: "Fact-checking" },
  { node: "editor_node", label: "Editor", verb: "Editing" },
] as const;

export type PipelineNode = (typeof PIPELINE_STAGES)[number]["node"];

export type StageStatus = "pending" | "active" | "done" | "failed";

export type RunStatus = "running" | "approved" | "stopped" | "error";

export interface LogEntry {
  id: string;
  text: string;
}

// One in-flight or completed pipeline run, live or demo -- the single
// source of truth the right-hand execution/results panel renders from.
// Replaces the old per-format-card model now that the dashboard runs one
// format at a time via the segmented control.
export interface RunState {
  format: string;
  label: string;
  status: RunStatus;
  stages: Record<PipelineNode, StageStatus>;
  revision: number;
  rateLimited: boolean;
  draft?: string;
  revisionCount?: number;
  telemetry?: TelemetrySummary;
  errorMessage?: string;
  researchNotes?: string;
  sources?: string[];
  factCheckHistory?: FactCheckHistoryEntry[];
  log: LogEntry[];
  isDemo: boolean;
  // Drives App.tsx's client-side prediction of "is this about to loop back
  // to the Writer" for the live log feed -- the SSE stream only tells us
  // when a node finished, not what the graph will do next, so this pairs
  // the submitted revision cap with the most recent Fact Checker verdict
  // to infer it locally instead of guessing.
  maxRevisions: number;
  lastFactCheckPassed?: boolean;
}

let _logIdCounter = 0;
export function nextLogId(): string {
  _logIdCounter += 1;
  return `log-${_logIdCounter}`;
}

export function initialRunState(format: string, label: string, isDemo = false, maxRevisions = 3): RunState {
  return {
    format,
    label,
    status: "running",
    stages: {
      researcher_node: "pending",
      writer_node: "pending",
      fact_checker_node: "pending",
      editor_node: "pending",
    },
    revision: 0,
    rateLimited: false,
    log: [],
    isDemo,
    maxRevisions,
  };
}
