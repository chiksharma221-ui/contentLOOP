import { useCallback, useEffect, useRef, useState } from "react";
import GenerateForm, { type GenerateFormValues } from "./components/GenerateForm";
import PipelineOverview from "./components/PipelineOverview";
import LiveExecutionPanel from "./components/LiveExecutionPanel";
import ResultTabs from "./components/ResultTabs";
import DemoModeToggle from "./components/DemoModeToggle";
import RateLimitModal from "./components/RateLimitModal";
import { startGeneration, subscribeToJob } from "./api";
import { runDemo } from "./demo";
import {
  initialRunState,
  nextLogId,
  PIPELINE_STAGES,
  type PipelineNode,
  type RunState,
  type SSEEvent,
  type StageStatus,
} from "./types";

// Mirrors GenerateForm's PRIMARY_FORMATS -- used only to turn a format key
// back into a human label for a demo run's title (a live run gets its
// label from the backend's format_start event instead, via /api/formats'
// FORMAT_SPECS, so this lookup only matters for the client-only demo
// path). Falls back to title-casing the raw key for a custom platform.
const FORMAT_LABELS: Record<string, string> = {
  linkedin: "LinkedIn Post",
  twitter: "Twitter Thread",
  technical: "Technical Markdown",
};

function formatLabel(key: string): string {
  return FORMAT_LABELS[key] ?? key.charAt(0).toUpperCase() + key.slice(1);
}

const NODE_NOUN: Record<string, string> = {
  researcher_node: "Researcher",
  writer_node: "Writer",
  fact_checker_node: "Fact Checker",
  editor_node: "Editor",
};

const NODE_START_LOG: Record<PipelineNode, (revision: number) => string> = {
  researcher_node: () => "🔍 Researcher: searching the web…",
  writer_node: (revision) =>
    revision > 0 ? "✍️ Writer: revising based on critic feedback…" : "✍️ Writer: drafting the first version…",
  fact_checker_node: () => "⚖️ Fact Checker: verifying claims against ground truth…",
  editor_node: () => "🪄 Editor: reviewing style & structure…",
};

function describeNodeComplete(
  node: string,
  success: boolean,
  rateLimited: boolean,
  detail?: { sources_count?: number; passed?: boolean; approved?: boolean; issues_count?: number },
): string {
  if (!success) {
    return rateLimited
      ? `🚫 ${NODE_NOUN[node] ?? node}: hit the Gemini rate limit.`
      : `❌ ${NODE_NOUN[node] ?? node}: call failed.`;
  }
  switch (node) {
    case "researcher_node": {
      const n = detail?.sources_count;
      return `🔍 Researcher: gathered ${n ?? "some"} source${n === 1 ? "" : "s"}.`;
    }
    case "writer_node":
      return "✍️ Writer: draft ready.";
    case "fact_checker_node":
      return detail?.passed === false
        ? `⚖️ Fact Checker: flagged ${detail?.issues_count ?? "an"} issue${detail?.issues_count === 1 ? "" : "s"} — sending back for revision.`
        : "⚖️ Fact Checker: all claims verified.";
    case "editor_node":
      return detail?.approved === false
        ? `🪄 Editor: requested ${detail?.issues_count ?? "a"} change${detail?.issues_count === 1 ? "" : "s"}.`
        : "🪄 Editor: approved.";
    default:
      return `${node} completed.`;
  }
}

function pushLog(run: RunState, text: string): RunState {
  return { ...run, log: [...run.log, { id: nextLogId(), text }] };
}

function firstPendingStage(stages: Record<PipelineNode, StageStatus>): PipelineNode | null {
  const found = PIPELINE_STAGES.find((s) => stages[s.node] === "pending");
  return found ? found.node : null;
}

function applyEvent(run: RunState, event: SSEEvent): RunState {
  if (event.type === "job_complete" || event.type === "error") return run;

  if (event.type === "format_start") {
    const fresh = initialRunState(run.format, event.label, run.isDemo, run.maxRevisions);
    return pushLog(fresh, NODE_START_LOG.researcher_node(0));
  }

  if (event.type === "node_complete") {
    const node = event.node as PipelineNode;
    const stages = { ...run.stages };
    let revision = run.revision;

    if (node === "writer_node") {
      if (stages.writer_node === "done" || stages.writer_node === "failed") {
        stages.fact_checker_node = "pending";
        stages.editor_node = "pending";
      }
      revision += 1;
    }
    stages[node] = event.success ? "done" : "failed";

    let next: RunState = {
      ...run,
      stages,
      revision,
      rateLimited: run.rateLimited || event.rate_limited,
      lastFactCheckPassed: node === "fact_checker_node" ? event.detail?.passed : run.lastFactCheckPassed,
    };
    next = pushLog(next, describeNodeComplete(node, event.success, event.rate_limited, event.detail));

    // Predict whether the graph is about to loop back to the Writer --
    // the SSE stream only reports completed nodes, not the router's
    // decision, so this combines the just-received Editor verdict with
    // the last-seen Fact Checker verdict and the submitted revision cap
    // to infer it locally (see RunState.lastFactCheckPassed's comment).
    if (node === "editor_node" && event.success) {
      const editorOk = event.detail?.approved ?? true;
      const factOk = next.lastFactCheckPassed ?? true;
      const approved = editorOk && factOk;
      const exhausted = revision >= run.maxRevisions;
      if (!approved && !exhausted) {
        // Speculatively reset the Writer's own stage back to "pending"
        // too, not just the critics' -- StageStepper's "active" dot is
        // derived as the first pending stage in pipeline order, so
        // leaving writer_node at "done" here would point the live
        // indicator at Fact-checking while the Writer is actually the
        // one running.
        const loopedStages = {
          ...stages,
          writer_node: "pending" as StageStatus,
          fact_checker_node: "pending" as StageStatus,
          editor_node: "pending" as StageStatus,
        };
        next = { ...next, stages: loopedStages };
        next = pushLog(next, NODE_START_LOG.writer_node(revision));
        return next;
      }
    }

    const upcoming = firstPendingStage(stages);
    if (upcoming && node !== "editor_node") {
      next = pushLog(next, NODE_START_LOG[upcoming](revision));
    }
    return next;
  }

  if (event.type === "format_complete") {
    return {
      ...run,
      status: event.status,
      draft: event.draft,
      revisionCount: event.revision_count,
      telemetry: event.telemetry,
      researchNotes: event.research_notes,
      sources: event.sources,
      factCheckHistory: event.fact_check_history,
    };
  }

  if (event.type === "format_error") {
    return { ...run, status: "error", errorMessage: event.message };
  }

  return run;
}

export default function App() {
  const [submitting, setSubmitting] = useState(false);
  const [submitError, setSubmitError] = useState<string | null>(null);
  const [demoMode, setDemoMode] = useState(false);
  const [run, setRun] = useState<RunState | null>(null);
  const [showRateLimitModal, setShowRateLimitModal] = useState(false);
  const cancelRef = useRef<(() => void) | null>(null);
  const lastValuesRef = useRef<GenerateFormValues | null>(null);

  const startDemo = useCallback((formatKey: string, label: string, maxRevisions: number) => {
    cancelRef.current?.();
    const fresh = initialRunState(formatKey, label, true, maxRevisions);
    setRun(fresh);
    cancelRef.current = runDemo(formatKey, label, (event) => {
      setRun((prev) => (prev ? applyEvent(prev, event) : prev));
    });
  }, []);

  const handleSubmit = useCallback(
    async (values: GenerateFormValues) => {
      setSubmitError(null);
      lastValuesRef.current = values;
      const formatKey = values.formats[0];
      cancelRef.current?.();

      if (demoMode) {
        startDemo(formatKey, formatLabel(formatKey), values.max_revisions);
        return;
      }

      const fresh = initialRunState(formatKey, formatLabel(formatKey), false, values.max_revisions);
      setRun(fresh);
      setSubmitting(true);
      try {
        const jobId = await startGeneration(values);
        cancelRef.current = subscribeToJob(jobId, (event) => {
          setRun((prev) => (prev ? applyEvent(prev, event) : prev));
        });
      } catch (err) {
        setSubmitError(err instanceof Error ? err.message : "Failed to start generation.");
        setRun(null);
      } finally {
        setSubmitting(false);
      }
    },
    [demoMode, startDemo],
  );

  // Graceful degradation: a live run that ends "stopped", with zero usable
  // draft, and every failure tagged rate_limited means the free-tier quota
  // is exhausted -- rather than leaving the viewer at a dead end, offer a
  // cached trace of the same architecture instead.
  useEffect(() => {
    if (!run || run.isDemo || run.status !== "stopped" || !run.telemetry) return;
    const hasDraft = Boolean(run.draft && run.draft.trim());
    if (!hasDraft && run.rateLimited) setShowRateLimitModal(true);
  }, [run]);

  const handleModalDismiss = useCallback(() => {
    setShowRateLimitModal(false);
    setDemoMode(true);
    const formatKey = run?.format ?? "linkedin";
    const label = run?.label ?? formatKey;
    startDemo(formatKey, label, run?.maxRevisions ?? 3);
  }, [run, startDemo]);

  useEffect(() => {
    if (!showRateLimitModal) return;
    const timer = setTimeout(handleModalDismiss, 2600);
    return () => clearTimeout(timer);
  }, [showRateLimitModal, handleModalDismiss]);

  const handleRetry = useCallback(() => {
    if (lastValuesRef.current) handleSubmit(lastValuesRef.current);
  }, [handleSubmit]);

  function reset() {
    cancelRef.current?.();
    cancelRef.current = null;
    setRun(null);
    setSubmitError(null);
  }

  return (
    <div className="min-h-screen text-zinc-100">
      <div className="pointer-events-none fixed inset-0 overflow-hidden -z-10">
        <div className="absolute -top-40 left-1/2 -translate-x-1/2 h-[520px] w-[900px] rounded-full bg-violet-700/20 blur-[120px]" />
      </div>

      <header className="border-b border-zinc-900">
        <div className="max-w-6xl mx-auto px-6 py-5 flex items-center justify-between gap-4">
          <div className="flex items-center gap-2.5">
            <div className="h-8 w-8 rounded-lg bg-gradient-to-br from-violet-500 to-fuchsia-500 flex items-center justify-center font-bold text-sm">
              C
            </div>
            <span className="font-semibold text-lg tracking-tight">Contentloop</span>
          </div>
          <div className="flex items-center gap-3">
            <DemoModeToggle enabled={demoMode} onChange={setDemoMode} />
            {run && (
              <button
                onClick={reset}
                className="text-sm text-zinc-400 hover:text-zinc-100 border border-zinc-800 hover:border-zinc-700 rounded-lg px-3.5 py-1.5 transition"
              >
                New generation
              </button>
            )}
          </div>
        </div>
      </header>

      <main className="max-w-6xl mx-auto px-6 py-10">
        <div className="text-center mb-10 space-y-2">
          <h1 className="text-3xl sm:text-4xl font-bold tracking-tight bg-gradient-to-r from-zinc-50 to-zinc-400 bg-clip-text text-transparent">
            Turn one topic into fact-checked content
          </h1>
          <p className="text-zinc-400 max-w-xl mx-auto text-sm">
            A Researcher, Writer, Fact Checker, and Editor iterate on your draft automatically, looping until it
            passes QA or the revision budget runs out.
          </p>
        </div>

        <div className="grid grid-cols-1 lg:grid-cols-[35%_1fr] gap-6 items-start">
          <div className="rounded-2xl border border-zinc-800 bg-zinc-900/40 backdrop-blur-sm p-6">
            <h2 className="text-sm font-semibold text-zinc-200 mb-5">Workflow Configuration</h2>
            <GenerateForm onSubmit={handleSubmit} submitting={submitting || run?.status === "running"} />
            {submitError && (
              <p className="mt-4 text-sm text-red-400 bg-red-500/10 border border-red-500/20 rounded-lg px-3 py-2">
                {submitError}
              </p>
            )}
          </div>

          <div>
            {!run && <PipelineOverview />}
            {run && run.status === "running" && <LiveExecutionPanel run={run} />}
            {run && run.status !== "running" && <ResultTabs run={run} onRetry={handleRetry} />}
          </div>
        </div>
      </main>

      {showRateLimitModal && <RateLimitModal onDismiss={handleModalDismiss} />}

      <footer className="max-w-6xl mx-auto px-6 py-10 text-center text-xs text-zinc-600">
        Researcher → Writer → Fact Checker → Editor, looping until it passes QA or the revision budget runs out.
      </footer>
    </div>
  );
}
