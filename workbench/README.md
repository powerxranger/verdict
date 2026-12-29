# Verdict Eval Workbench

A small interactive workbench on top of Verdict: connect an agent, run eval tasks, inspect results, and compare versions.

- **Agents:** built-in Roamly AI reference agent plus custom HTTP agents (endpoint URL, server-held API key, auth header/scheme, JSON or SSE stream transport, connection test)
- browse the Roamly suite (43 held-out + 4 showcase tasks, search + category filter)
- add and delete custom tasks
- run one task live through the selected agent (LLM judge for Roamly plans, declarative checks for custom HTTP agents)
- inspect deterministic metrics, judge rubric/rationales, trace steps, and the answer/plan
- review saved runs and compare any two runs (regressions, judge deltas, metric deltas)

## Custom HTTP agent contract

Any agent can be connected from the **Agents** tab by exposing a JSON endpoint:

```http
POST <endpoint URL>
Content-Type: application/json
Authorization: Bearer <api_key>   # header/scheme configurable; key optional

{"task_id": "...", "input": {...}, "expected": {...}, "metadata": {...}}
```

Response JSON (must be an object):

```json
{
  "output": {"answer": "..."},
  "steps": [{"name": "plan", "status": "ok"}],
  "tool_calls": [{"name": "search", "status": "ok"}],
  "latency_ms": 123,
  "cost_usd": 0.002,
  "metadata": {"model": "..."}
}
```

Only `output` is required. `steps`, `tool_calls`, `latency_ms`, `cost_usd`, and `metadata` are optional.

### SSE streaming transport

Connect an agent with **Response mode: SSE stream** (stored as `"stream": true`)
to evaluate streaming agents. Verdict sends the same POST with
`Accept: text/event-stream` and expects Server-Sent Events:

```text
data: {"event": "node_start", "node": "router", ...}

data: {"event": "node_complete", "node": "router", "elapsed_ms": 120, ...}

data: {"event": "complete", "result": {"output": {"answer": "..."}, "metadata": {...}}}

data: {"event": "error", "error": "..."}
```

- `node_start` / `node_complete` pairs become trace steps with timings
  (`node_complete` `elapsed_ms` is used when present, otherwise wall-clock).
- `complete.result` may be a generic payload (`output` + optional `steps`,
  `tool_calls`, `latency_ms`, `cost_usd`, `metadata`) or a bare output value.
- An `error` event fails the run with an error trace.
- If a streaming endpoint replies with plain JSON instead, it is parsed with
  the JSON contract above.

Both transports share the same request payload, auth headers, timeouts, SSRF
guard, and evaluation checks. The connection test uses the same mode.

Declarative checks for a task's `expected` block:

| Check | Meaning |
|---|---|
| `must_mention: [...]` | every term appears in the output text (case-insensitive) |
| `must_not_mention: [...]` | no term appears in the output text |
| `regex: "..."` | output text matches the pattern (case-insensitive) |
| `fields: {"meta.servings": 2}` | dotted output paths equal the expected value |

Without checks, the suite verifies that a non-empty output was returned and no agent error was recorded.

API keys are stored server-side in `agents.json` (never returned to the browser). Agent URLs must be `http://` or `https://` with no embedded credentials; private/loopback/link-local targets are blocked unless `WORKBENCH_ALLOW_PRIVATE_AGENT_URLS=true` (useful for local agents).

## Local development

Backend (from repo root):

```bash
uv sync
uv run uvicorn verdict.workbench.app:app --host 127.0.0.1 --port 8000
```

Required server env for live runs (put in `.env` at repo root or export):

```bash
# Backend under test (defaults to the public Roamly demo backend)
ROAMLY_API_BASE_URL=https://roamly-backend-40vo.onrender.com

# Judge key (DEEPSEEK_API_KEY is used automatically when set)
DEEPSEEK_API_KEY=...

# Optional
WORKBENCH_DATA_DIR=runs/workbench        # custom tasks + saved runs (JSON files)
VERDICT_JUDGE_MODEL=deepseek-flash
WORKBENCH_RUNS_PER_HOUR=12               # per client IP
WORKBENCH_GLOBAL_RUNS_PER_HOUR=60
WORKBENCH_MAX_CONCURRENT_RUNS=1
WORKBENCH_CORS_ORIGINS=*
WORKBENCH_AGENT_TIMEOUT=180               # seconds for custom HTTP agents
WORKBENCH_ALLOW_PRIVATE_AGENT_URLS=false  # allow local/private agent endpoints in dev
```

Frontend:

```bash
cd workbench/frontend
npm install
npm run dev
```

Vite proxies `/api` and `/health` to `http://127.0.0.1:8000` in local dev. For a remote API, copy `.env.example` to `.env.local` and set `VITE_WORKBENCH_API_URL=https://your-api.onrender.com`.

## API

| Method | Path | Purpose |
|---|---|---|
| `GET` | `/health` | Service status + judge availability |
| `GET` | `/api/config` | Limits, Roamly URL, judge availability |
| `GET` | `/api/agents` | Built-in Roamly + custom agents (secrets redacted) |
| `POST` | `/api/agents` | Add a custom HTTP agent |
| `DELETE` | `/api/agents/{id}` | Delete a custom agent |
| `POST` | `/api/agents/{id}/test` | Send a ping task and report connection status |
| `GET` | `/api/tasks` | Built-in Roamly tasks + custom tasks |
| `POST` | `/api/tasks` | Add a custom task |
| `DELETE` | `/api/tasks/{id}` | Delete a custom task |
| `GET` | `/api/runs` | Saved run summaries |
| `POST` | `/api/runs` | Run one task live on an agent (`agent_id`, optional judge) |
| `GET` | `/api/runs/{id}` | Full saved run (trace, metrics, output) |
| `GET` | `/api/compare?baseline=&candidate=` | Verdict comparison report |

API keys stay on the server. The public POST run endpoint is protected by in-memory per-IP/hour and global/hour limits plus a max-concurrency gate.

Records are stored as JSON files under `WORKBENCH_DATA_DIR`: custom tasks in `custom_tasks.json`, custom agents (including their API keys) in `agents.json`, and runs in `runs/<run_id>.json`. On Render's free plan `/tmp/verdict-workbench` is ephemeral, so custom tasks/agents/history reset on restarts; connect a persistent disk or database later if needed.

## Deployment

**Backend on Render:** use the root `render.yaml` blueprint (root directory = repo root). Set the secret `DEEPSEEK_API_KEY` in the Render dashboard. The blueprint starts `uvicorn verdict.workbench.app:app` and points at the public Roamly backend.

**Frontend on Vercel:** import the repo, set **Root Directory** to `workbench/frontend` (Vite preset, build `npm run build`, output `dist`), and set `VITE_WORKBENCH_API_URL` to the Render URL. `workbench/frontend/vercel.json` adds the SPA rewrite.

## Tests

```bash
uv run pytest -q tests/test_workbench.py
```

Frontend type-check/build:

```bash
cd workbench/frontend && npm run build
```
