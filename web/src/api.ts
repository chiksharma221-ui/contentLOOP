import type { FormatOption, SSEEvent } from "./types";

export interface GenerateRequest {
  topic: string;
  user_provided_facts: string;
  tone: string;
  formats: string[];
  max_revisions: number;
  fact_check_strictness: string;
}

export async function fetchFormats(): Promise<FormatOption[]> {
  const res = await fetch("/api/formats");
  if (!res.ok) throw new Error(`GET /api/formats failed: ${res.status}`);
  return res.json();
}

export async function startGeneration(req: GenerateRequest): Promise<string> {
  const res = await fetch("/api/generate", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(req),
  });
  if (!res.ok) {
    const body = await res.json().catch(() => ({}));
    const detail = Array.isArray(body?.detail)
      ? body.detail.map((d: { msg?: string }) => d.msg).join("; ")
      : body?.detail;
    throw new Error(detail || `POST /api/generate failed: ${res.status}`);
  }
  const { job_id } = await res.json();
  return job_id;
}

/**
 * Subscribes to a job's SSE stream via the native EventSource API.
 *
 * The backend tags every event with an explicit `event:` field matching
 * its `type` (see api/jobs.py's `_sse_event`), so this dispatches by
 * `addEventListener(type, ...)` per event kind rather than parsing a
 * generic `onmessage` payload and switching on a field -- lets each
 * event type carry its own listener instead of one big union-typed
 * handler.
 *
 * Returns an unsubscribe function that closes the connection -- callers
 * should invoke it on unmount to avoid a leaked connection if the user
 * navigates away mid-stream.
 */
export function subscribeToJob(jobId: string, onEvent: (event: SSEEvent) => void): () => void {
  const source = new EventSource(`/api/generate/stream/${jobId}`);

  const eventTypes: SSEEvent["type"][] = [
    "format_start",
    "node_complete",
    "format_complete",
    "format_error",
    "job_complete",
    "error",
  ];

  for (const type of eventTypes) {
    source.addEventListener(type, (raw: MessageEvent) => {
      try {
        const parsed = JSON.parse(raw.data) as SSEEvent;
        onEvent(parsed);
      } catch (err) {
        console.error("Failed to parse SSE event", type, raw.data, err);
      }
      if (type === "job_complete") {
        source.close();
      }
    });
  }

  source.onerror = () => {
    // EventSource auto-retries on transient network errors by default;
    // if the server already finished and closed the stream cleanly (we
    // called source.close() above on job_complete), this won't fire for
    // that case. If it fires mid-run, surface a synthetic error event so
    // the UI doesn't hang on "running" forever.
    if (source.readyState === EventSource.CLOSED) {
      onEvent({ type: "error", message: "Connection to server lost." });
    }
  };

  return () => source.close();
}
