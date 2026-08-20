# Deploying to Render

## What you're deploying

One Docker image, one Render Web Service: a FastAPI backend (the LangGraph pipeline + SSE streaming) that also serves the built React dashboard as static files. No separate frontend host, no CORS to configure in production.

## Prerequisites

- This repo pushed to GitHub (Render deploys from a connected repo, not a local upload).
- A [Render](https://render.com) account.
- A Google Gemini API key: [aistudio.google.com/apikey](https://aistudio.google.com/apikey).
- Optionally, a [Tavily](https://tavily.com) API key. Without one, the Researcher automatically falls back to DuckDuckGo search (no key needed) — see `src/tools.py`.

## Steps

1. **Push this repo to GitHub** if it isn't already there.
2. In the Render dashboard: **New** → **Blueprint**, and select this repo. Render reads `render.yaml` at the repo root and proposes the `content-pipeline` web service defined there.
3. When prompted for the environment variables marked `sync: false`, fill in:
   - `GOOGLE_API_KEY` — required.
   - `TAVILY_API_KEY` — optional, leave blank to use the DuckDuckGo fallback.
   
   If the dashboard doesn't prompt you during Blueprint creation (this varies), set these afterward under the service's **Environment** tab before the first deploy finishes.
4. Click **Apply** / **Deploy**. Render builds the Dockerfile (Node stage builds the React app, Python stage installs `requirements.txt` and copies the built frontend in) and starts the container.
5. Once deployed, open the service URL. You should see the dashboard; submitting the form should stream through Researching → Drafting → Fact-checking → Editing and produce content.

## About the free Gemini tier

Worth knowing before your first real deploy test: Gemini's free tier caps at roughly **20 requests/day per model**. One pipeline run for a single format easily uses 7–13 of those (research's tool-calling loop + up to 3 full writer/fact-checker/editor cycles); two formats in one submission can burn the whole daily quota in one click. `nodes.py` detects `429`/`RESOURCE_EXHAUSTED` responses specifically and tags them (`RATE_LIMITED:` prefix on the telemetry record's error, surfaced to the dashboard as `rate_limited: true` on the SSE event) so the UI shows a clear "you're rate-limited" banner instead of a generic failure — but it can't make the quota bigger. For anything beyond a couple of test runs a day, enable billing on the Gemini API key.

## Scaling beyond one instance

`src/api/jobs.py`'s job store is an in-memory Python dict — deliberately, to keep this deploy-able as a single simple Web Service. That means:

- It only works with **exactly one Render instance**. If you scale to 2+ instances, a client's SSE connection might land on a different instance than the one running its job, and the stream will hang.
- Render's `starter` plan (set in `render.yaml`) runs a single instance by default, so this isn't a problem out of the box — just don't turn on autoscaling/multiple instances without changing this.
- If you do need to scale out: the fix is a Redis-backed pub/sub (publish job events to a Redis channel instead of an in-process `asyncio.Queue`, subscribe from whichever instance holds the SSE connection) — the same shape as the BullMQ+Redis architecture from the other project in this workspace, if the two ever converge.

## Local development

Two processes, since Vite's dev server and FastAPI's dev server are separate during development (they merge into one process only in the built/deployed image):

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

Open the URL Vite prints (usually `http://localhost:5173`) — `vite.config.ts` proxies `/api/*` to `localhost:8000`, so the frontend code doesn't need an environment-dependent API base URL either locally or in production.

To build the frontend and check it's served correctly from FastAPI directly (closer to the real deploy):

```bash
cd web && npm run build && cd ..
uvicorn src.api.main:app --port 8000
# open http://localhost:8000 -- FastAPI now serves the built dashboard itself
```
