# Verdict Eval Workbench

A small interactive workbench on top of Verdict: connect an agent, run eval tasks, inspect results, and compare versions.

- **Agents:** built-in Roamly AI reference agent plus custom HTTP agents (endpoint URL, server-held API key, auth header/scheme, JSON or SSE stream transport, connection test)
- **Suites:** import suite JSON files (tasks, declarative checks, tiers, optional LLM judge rubric) and manage imported suites; built-in Roamly suite included during the transition
- browse tasks by suite/category, search, add and delete custom tasks
- run one task live through the selected agent (declarative checks + suite LLM judge rubric, or legacy Roamly suite/judge)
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

### Declarative checks (`expected.checks`)

Each task's `expected.checks` list contains check objects resolved against
`{"output": trace.output, "metadata": trace.metadata}` dotted paths:

| Check `type` | Fields | Meaning |
|---|---|---|
| `equals` | `path`, `value` | dotted path equals value |
| `last_equals` | `path`, `value` | last item of list path equals value |
| `truthy` | `path` | value exists and is non-empty |
| `min_length` | `path`, `min` | string at path has at least `min` chars |
| `array_length_equals` | `path`, `value` | list length equals value |
| `array_length_min` | `path`, `min` | list length at least `min` |
| `contains_all` | `path` (default `$text`), `values`, `fold` | every value appears in text at path; `fold: true` ignores accents + case; `$text` flattens all output strings |
| `non_empty` | `paths`, `any_of` | all `paths` non-empty and at least one path in each `any_of` group non-empty |

Legacy convenience keys are also supported: `must_mention`, `must_not_mention`,
`regex`, `fields`. A baseline `output_present` metric is always included.

### Suite JSON import

The **Suites** tab imports a suite file:

```json
{
  "name": "my-suite",
  "description": "optional",
  "tiers": {"smoke": ["task-1"]},
  "judge": {
    "metric": "plan_quality",
    "criteria": ["accuracy", "clarity"],
    "system_prompt": "Score the response ... Return JSON scores/rationales.",
    "when": [{"path": "output.response_type", "equals": "plan"}]
  },
  "tasks": [
    {
      "id": "task-1",
      "message": "Plan a trip",
      "expected": {"checks": [{"name": "answer_present", "type": "min_length", "path": "output.answer", "min": 40}]},
      "metadata": {"category": "plan", "public_sample": true}
    }
  ]
}
```

`judge` is optional. `criteria` are the 1-5 rubric criterion names the judge
must return; `system_prompt` is the rubric prompt; `when` (optional) gates which
outputs are judged (all conditions must match). Imported suites are stored under
`suites.json`; re-importing the same suite name replaces it. Multi-turn tasks
use `turns: [...]` instead of `message`.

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
| `GET` | `/api/suites` | Built-in + imported suite summaries |
| `POST` | `/api/suites/import` | Import/replace a suite JSON payload |
| `DELETE` | `/api/suites/{id}` | Delete an imported suite |
| `GET` | `/api/tasks` | Built-in + imported suite tasks + custom tasks |
| `POST` | `/api/tasks` | Add a custom task |
| `DELETE` | `/api/tasks/{id}` | Delete a custom task |
| `GET` | `/api/runs` | Saved run summaries |
| `POST` | `/api/runs` | Run one task live (`task_id`, `suite`, `agent_id`, optional judge) |
| `GET` | `/api/runs/{id}` | Full saved run (trace, metrics, output) |
| `GET` | `/api/compare?baseline=&candidate=` | Verdict comparison report |

API keys stay on the server. The public POST run endpoint is protected by in-memory per-IP/hour and global/hour limits plus a max-concurrency gate.

Records are stored as JSON files under `WORKBENCH_DATA_DIR`: custom tasks in `custom_tasks.json`, custom agents (including their API keys) in `agents.json`, imported suites in `suites.json`, and runs in `runs/<run_id>.json`. On Render's free plan `/tmp/verdict-workbench` is ephemeral, so custom tasks/agents/suites/history reset on restarts; connect a persistent disk or database later if needed.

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
