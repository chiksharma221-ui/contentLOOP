# Contentloop — Cyclic Multi-Agent Content Pipeline

Turn one topic into a fact-checked, platform-ready post. Four LangGraph agents — Researcher, Writer, Fact Checker, Editor — run in a cyclic graph: the two critics can route a draft back to the Writer for revision, capped at a configurable revision limit, until it passes QA or the pipeline gives up gracefully.

## What it actually does

You give it a topic (and, optionally, facts about yourself the web can't find — "Codeforces rating 1847, Expert" — plus a tone and a target platform). The graph then:

1. **Researcher** — runs a bounded web-search tool loop to gather current, specific facts, and keeps the raw source URLs it pulled them from.
2. **Writer** — drafts a first version shaped for the target platform (LinkedIn post, X/Twitter thread, technical Markdown write-up, or any platform you name).
3. **Fact Checker** — verifies every claim against the research notes *and* your own stated facts (treated as authoritative — the Fact Checker won't accept a web result that contradicts something you said about yourself). Fails closed: an unverifiable draft is never silently approved.
4. **Editor** — checks style, structure, and format-fit against a per-platform rubric.

If either critic rejects the draft, both critics' feedback routes back to the Writer in a single revision prompt, and the cycle repeats up to the configured revision cap. The result — approved or not — ships with a full audit trail: every source pulled, every fact-check verdict across every cycle, and per-node token/latency telemetry.

## Architecture

```
START → Researcher → Writer → Fact Checker → Editor
                        ↑                        │
                        └──── should_continue() ──┘
                         (loops back to Writer, or ends)
```

- **LangGraph `StateGraph`** with a genuinely cyclic topology, not a linear chain — the conditional edge after Editor is the actual routing decision (`approved → END`, `budget left → Writer`, `budget exhausted → END, loudly`).
- **A hard loop guard**, not just a suggestion: `revision_count` increments on every Writer invocation — including a *failed* one. An earlier version only incremented it on success, which meant a sustained failure (rate limit, provider outage) never tripped the guard and looped indefinitely; found via live testing, fixed, and covered by a regression test (`tests/test_sustained_failure.py`) that simulates total outage and asserts the graph still stops at the cap.
- **Fail-closed critics** — a Fact Checker or Editor call that errors out or fails to parse its structured verdict is treated as "not approved," never a silent pass.
- **Per-call telemetry**, not per-node — the Researcher's tool-calling loop can make several LLM calls in one pass, each recorded separately with token usage, latency, and success/failure, aggregated for both a CLI summary table and the dashboard's Telemetry tab.
- **A sync-to-async bridge for streaming**: the LangGraph pipeline itself is synchronous (`app.stream()`), but the dashboard needs to stream live progress over Server-Sent Events on an async FastAPI server. Each run executes in a worker thread (`asyncio.to_thread`) and pushes JSON events into an `asyncio.Queue` via `loop.call_soon_threadsafe` — the standard pattern for handing data from a worker thread back to the event loop — which the SSE endpoint drains and formats.
- **Demo Mode** as a real graceful-degradation path, not just a toggle: a live run that exhausts its revision budget with zero usable output and every failure tagged as a rate limit automatically offers a cached replay of the same architecture instead of dead-ending on a 429.

## Tech stack

`LangGraph` · `Gemini` (via `langchain-google-genai`) · `Pydantic` (structured critic verdicts) · `FastAPI` + Server-Sent Events · `React` + `Vite` + `TypeScript` + `Tailwind CSS v4` · `Docker` (multi-stage build) · `Render` (deploy target)

## Running locally

```bash
# Terminal 1 -- backend
cp .env.example .env   # fill in GOOGLE_API_KEY
python -m venv .venv && .venv\Scripts\activate   # or source .venv/bin/activate on macOS/Linux
pip install -r requirements.txt
uvicorn src.api.main:app --reload --port 8000

# Terminal 2 -- frontend
cd web
npm install
npm run dev
```

Open the URL Vite prints (usually `http://localhost:5173`). Gemini's free tier is easy to exhaust with a multi-revision QA loop (roughly 20 requests/day/model) — Demo Mode (top-right toggle) replays a cached run with zero API calls if you just want to see the interface.

The CLI also works standalone, without the dashboard:

```bash
python -m src.graph "How quantum entanglement is used in secure communication" --format linkedin
```

## Testing

```bash
python tests/test_nodes_smoke.py       # node-level state contracts
python tests/dry_run_graph.py          # full graph wiring, scripted fail-then-pass cycle
python tests/test_sustained_failure.py # regression test for the revision-count loop-guard bug
python tests/test_api_smoke.py         # FastAPI + SSE end-to-end
```

All four use a mocked LLM (no API key required, no network calls) and run as plain scripts rather than through `pytest` discovery.

## Deployment

One Docker image, one Render Web Service — the FastAPI backend also serves the built React dashboard, so there's no separate frontend host and no CORS to configure in production. Full walkthrough in [`DEPLOYMENT.md`](DEPLOYMENT.md).

## Known limitations

- The job store (`src/api/jobs.py`) is in-memory, which only works with exactly one running instance — noted in `DEPLOYMENT.md` along with what a Redis-backed version would need.
- No image generation — output is text only, styled to look like the target platform's post format in the dashboard, but there's no attached graphic yet.
- No auth on the API — anyone with the URL can trigger a generation (and burn your Gemini quota). Fine for a personal demo; add auth before sharing the link widely.
