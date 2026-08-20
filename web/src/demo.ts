// Demo / Simulation Mode -- replays a fixed, pre-recorded pipeline run
// through the exact same event shape (`SSEEvent`) a live run produces, at
// a realistic pace, so the dashboard's execution UI can be driven by it
// without touching `App.tsx`'s event-handling code at all: `runDemo`
// below is a drop-in stand-in for `subscribeToJob`.
//
// Why hardcode a scenario instead of trying to fake a response to
// whatever topic the user typed: this is meant to (a) work with zero API
// quota, on demand, for a recruiter/interviewer clicking around, and
// (b) reliably show the interesting part of the system -- a fact-check
// failure that triggers a real revision loop -- which isn't guaranteed to
// happen on any given live run. The UI labels every demo run clearly
// ("Demo Trace") so it's never mistaken for real output.
import { detectKind, type Kind } from "./components/PostPreviewCard";
import type { FactCheckHistoryEntry, SSEEvent, TelemetrySummary } from "./types";

const DEMO_RESEARCH_NOTES = `- Codeforces rating tiers: Newbie (<1200), Pupil (1200-1399), Specialist (1400-1599), Expert (1600-1899), Candidate Master (1900-2099) and above.
- Reaching Expert typically correlates with reliably solving Div. 2 A-C and a meaningful share of Div. 2 D under contest time pressure.
- Programmers who progress fastest do structured upsolving -- reviewing every failed problem after a contest, not just the ones they solved.
- ICPC regional rounds are team-based (3 programmers, 1 shared computer), which rewards communication and problem-triage as much as raw solving speed.`;

const DEMO_SOURCES = [
  "https://codeforces.com/blog/entry/68288",
  "https://cp-algorithms.com/",
  "https://usaco.guide/general/getting-started",
];

// One draft pair (flawed v1 / corrected v2) per platform "kind" -- written
// in that platform's native shape, not just the same prose re-labeled, so
// Demo Mode actually exercises all three PostPreviewCard templates
// (LinkedIn card, threaded X card, rendered Markdown card) rather than
// stuffing LinkedIn prose into whichever card happens to be selected.
const DRAFTS: Record<Kind, { v1: string; v2: string }> = {
  linkedin: {
    v1: `Two years ago I couldn't solve a Div. 2 B problem in under 40 minutes.

Last week I broke 2100 on Codeforces -- International Master territory.

Here's what actually moved the needle, in order of impact:

1. Upsolving. Every contest, I went back and solved every problem I didn't finish -- not just read the editorial, actually solved it cold a few days later.
2. Pattern libraries over memorization. I stopped trying to remember algorithms and started building a personal reference I could adapt under pressure.
3. Virtual contests on a strict clock. Practicing untimed teaches you to solve. Practicing timed teaches you to finish.

None of this was fast. It was two years of unglamorous repetition.

If you're stuck in the same 200-point range for months: it's not talent, it's reps. Keep going.

#CompetitiveProgramming #Codeforces #DSA #ICPC`,
    v2: `Two years ago I couldn't solve a Div. 2 B problem in under 40 minutes.

Last week I hit a Codeforces rating of 1847 -- Expert.

Here's what actually moved the needle, in order of impact:

1. Upsolving. Every contest, I went back and solved every problem I didn't finish -- not just read the editorial, actually solved it cold a few days later.
2. Pattern libraries over memorization. I stopped trying to remember algorithms and started building a personal reference I could adapt under pressure.
3. Virtual contests on a strict clock. Practicing untimed teaches you to solve. Practicing timed teaches you to finish.

None of this was fast. It was two years of unglamorous repetition.

If you're stuck in the same rating range for months: it's not talent, it's reps. Keep going.

#CompetitiveProgramming #Codeforces #DSA #ICPC`,
  },
  twitter: {
    v1: `1/ Two years ago I couldn't solve a Div. 2 B problem in under 40 minutes.

2/ Last week I broke 2100 on Codeforces -- International Master territory.

3/ What actually moved the needle: upsolving every contest, a personal pattern library instead of memorized algorithms, and virtual contests on a strict clock.

4/ None of it was fast. Two years of unglamorous reps. If you're stuck, it's not talent -- it's reps.`,
    v2: `1/ Two years ago I couldn't solve a Div. 2 B problem in under 40 minutes.

2/ Last week I hit a Codeforces rating of 1847 -- Expert.

3/ What actually moved the needle: upsolving every contest, a personal pattern library instead of memorized algorithms, and virtual contests on a strict clock.

4/ None of it was fast. Two years of unglamorous reps. If you're stuck, it's not talent -- it's reps.`,
  },
  technical: {
    v1: `## From Newbie to (almost) Expert: a practice system that worked

Two years ago I couldn't solve a Div. 2 B problem in under 40 minutes. Last week I broke a Codeforces rating of 2100 -- International Master territory.

## What changed

Three things, in order of impact:

- Upsolving: every contest, revisit every unsolved problem within 48 hours and solve it cold, not just read the editorial.
- Pattern library over memorization: a personal reference (\`patterns.md\`) of adaptable templates instead of memorized algorithms.
- Timed virtual contests: practicing untimed teaches you to solve; timed teaches you to finish.

## Takeaway

None of this was fast -- it was two years of consistent repetition. If you're plateaued, it's a process problem, not a talent ceiling.`,
    v2: `## From Newbie to Expert: a practice system that worked

Two years ago I couldn't solve a Div. 2 B problem in under 40 minutes. Last week I hit a Codeforces rating of 1847 -- Expert.

## What changed

Three things, in order of impact:

- Upsolving: every contest, revisit every unsolved problem within 48 hours and solve it cold, not just read the editorial.
- Pattern library over memorization: a personal reference (\`patterns.md\`) of adaptable templates instead of memorized algorithms.
- Timed virtual contests: practicing untimed teaches you to solve; timed teaches you to finish.

## Takeaway

None of this was fast -- it was two years of consistent repetition. If you're plateaued, it's a process problem, not a talent ceiling.`,
  },
  generic: {
    v1: `Two years ago I couldn't solve a Div. 2 B problem in under 40 minutes. Last week I broke 2100 on Codeforces -- International Master territory. Two years of upsolving, pattern libraries over memorization, and timed virtual contests got me here. If you're stuck, it's not talent -- it's reps.`,
    v2: `Two years ago I couldn't solve a Div. 2 B problem in under 40 minutes. Last week I hit a Codeforces rating of 1847 -- Expert. Two years of upsolving, pattern libraries over memorization, and timed virtual contests got me here. If you're stuck, it's not talent -- it's reps.`,
  },
};

const FACT_CHECK_HISTORY: FactCheckHistoryEntry[] = [
  {
    cycle: 0,
    is_accurate: false,
    confidence: 0.93,
    corrections: [
      'Draft states a Codeforces rating of "2100 -- International Master territory," but the user-provided facts state 1847 (Expert). These are two different tiers -- correct both the number and the tier name.',
    ],
  },
  { cycle: 1, is_accurate: true, confidence: 0.97, corrections: [] },
];

const EDITOR_ISSUES_CYCLE_0 = [
  "The achievement (the rating number) is buried after a scene-setting first line -- for this format, lead with the specific, verifiable claim, not the framing.",
];

function rec(prompt: number, completion: number, latency: number) {
  return {
    cycle: 0,
    started_at: new Date().toISOString(),
    latency_ms: latency,
    token_usage: { prompt_tokens: prompt, completion_tokens: completion, total_tokens: prompt + completion },
    model: "gemini-3.6-flash (cached demo)",
    success: true,
    error: null,
  };
}

const DEMO_TELEMETRY: TelemetrySummary = {
  per_node: {
    researcher: { calls: 1, failures: 0, prompt_tokens: 980, completion_tokens: 460, total_tokens: 1440, latency_ms: 2140, last_error: null },
    writer: { calls: 2, failures: 0, prompt_tokens: 2460, completion_tokens: 700, total_tokens: 3160, latency_ms: 3900, last_error: null },
    fact_checker: { calls: 2, failures: 0, prompt_tokens: 1760, completion_tokens: 210, total_tokens: 1970, latency_ms: 1890, last_error: null },
    editor: { calls: 2, failures: 0, prompt_tokens: 1580, completion_tokens: 190, total_tokens: 1770, latency_ms: 1700, last_error: null },
  },
  total: { calls: 7, failures: 0, prompt_tokens: 6780, completion_tokens: 1560, total_tokens: 8340, latency_ms: 9630 },
};

function buildEvents(formatKey: string, label: string): SSEEvent[] {
  const demoLabel = `${label} · Demo Trace`;
  const draft = DRAFTS[detectKind(formatKey)];
  return [
    { type: "format_start", format: formatKey, label: demoLabel },
    {
      type: "node_complete",
      format: formatKey,
      node: "researcher_node",
      success: true,
      rate_limited: false,
      telemetry: [rec(980, 460, 2140)],
      detail: { sources_count: DEMO_SOURCES.length },
    },
    {
      type: "node_complete",
      format: formatKey,
      node: "writer_node",
      success: true,
      rate_limited: false,
      telemetry: [rec(1120, 340, 1890)],
    },
    {
      type: "node_complete",
      format: formatKey,
      node: "fact_checker_node",
      success: true,
      rate_limited: false,
      telemetry: [rec(860, 150, 980)],
      detail: { passed: false, issues_count: 1 },
    },
    {
      type: "node_complete",
      format: formatKey,
      node: "editor_node",
      success: true,
      rate_limited: false,
      telemetry: [rec(780, 120, 860)],
      detail: { approved: false, issues_count: EDITOR_ISSUES_CYCLE_0.length },
    },
    // Revision loop: Fact Checker + Editor feedback sent back to the
    // Writer for a second pass.
    {
      type: "node_complete",
      format: formatKey,
      node: "writer_node",
      success: true,
      rate_limited: false,
      telemetry: [rec(1340, 360, 2010)],
    },
    {
      type: "node_complete",
      format: formatKey,
      node: "fact_checker_node",
      success: true,
      rate_limited: false,
      telemetry: [rec(900, 60, 910)],
      detail: { passed: true, issues_count: 0 },
    },
    {
      type: "node_complete",
      format: formatKey,
      node: "editor_node",
      success: true,
      rate_limited: false,
      telemetry: [rec(800, 70, 840)],
      detail: { approved: true, issues_count: 0 },
    },
    {
      type: "format_complete",
      format: formatKey,
      label: demoLabel,
      status: "approved",
      draft: draft.v2,
      revision_count: 2,
      telemetry: DEMO_TELEMETRY,
      research_notes: DEMO_RESEARCH_NOTES,
      sources: DEMO_SOURCES,
      fact_check_history: FACT_CHECK_HISTORY,
    },
  ];
}

/**
 * Replays a fixed, realistic pipeline run at `stepDelayMs` per event --
 * same event shape `App.tsx`'s reducer already knows how to consume from
 * a live SSE stream, so no separate rendering path is needed for demo
 * mode. Returns a cancel function (called on "New generation" / unmount)
 * so an abandoned demo doesn't keep firing events into stale state.
 */
export function runDemo(
  formatKey: string,
  label: string,
  onEvent: (event: SSEEvent) => void,
  stepDelayMs = 800,
): () => void {
  const sequence = buildEvents(formatKey, label);
  let cancelled = false;
  let index = 0;
  let timer: ReturnType<typeof setTimeout>;

  function step() {
    if (cancelled) return;
    if (index >= sequence.length) {
      onEvent({ type: "job_complete" });
      return;
    }
    onEvent(sequence[index]);
    index += 1;
    timer = setTimeout(step, stepDelayMs);
  }

  timer = setTimeout(step, stepDelayMs);
  return () => {
    cancelled = true;
    clearTimeout(timer);
  };
}
