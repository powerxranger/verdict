<p align="center">
  <img src="frontend/public/verdict-mark.svg" width="64" height="64" alt="Verdict mark" />
</p>

# Verdict Eval Workbench

A small interactive workbench on top of Verdict: connect an agent, import a suite, run tasks live, inspect results, and compare versions.

- **Navbar + public registry:** persistent top navigation has `Home`, an **Agents** menu (All Agents directory + every public agent with pass rate, populated live from `/api/agents`), and `Methodology`; `/agents` is the public directory of all agents with pass rate, judge average, and last run, plus search and sort (name, pass rate, judge avg, runs, last run) and transport/access filters; `/methodology` explains the contract, checks, judge rubric, batch/compare model, and how registry metrics are calculated
- **Home (`/`):** centered headline and one-line pitch, then the publish form as the main card beside a short "What you get" card (deterministic checks, rubric judge, trace & compare) with a small example verdict, followed at the bottom by a compact list of public agents (flagship first) with description, tasks, runs, pass rate, judge avg, and previous-batch delta; the form covers name, endpoint URL, server-held API key, auth header/scheme, SSE or JSON, and a one-time owner token stored in the browser
- **Per-agent public workspaces (`/agents/<agent_id>/...`):** four tabs — **Overview**, **Tasks**, **Runs** (with a History | Compare toggle), and **Batches**; clicking any task opens the focused **Run & Inspect** workspace (`/agents/<id>/run`). Every workspace and its results are public, and agents/suites/tasks/runs/batches are never mixed across agents
- **Public read, owner-only writes:** reads and judge-free single runs stay open; judge-scored single runs require the agent owner token. There is no global admin account: every agent is managed only by its owner. Connecting via `/api/agents/submit` is public (rate-limited per IP) and returns a one-time owner token (hashed at rest). Owners manage only their own agent's edit/delete, suite import, custom tasks, run deletion, batches, and judge runs via `X-Agent-Owner-Tokens`; the agent page's **Owner Token** button lets an owner enter that token on another browser/device.
- **Suites:** import suite JSON files (tasks, declarative checks, tiers, optional LLM judge rubric) and manage imported suites
- **Tasks:** filter by suite/category, search, add and delete custom tasks
- **Run & inspect workspace:** opened from any task (or `/agents/<id>/run`); task sidebar, compact run bar (judge toggle for the owner, optional label), and a result-first view with deterministic metrics, judge rubric/rationales, trace steps, and output; on narrow screens the task sidebar collapses behind **← All Tasks**
- **Batch runs:** execute a whole suite (or a named tier like `smoke`) sequentially against the selected agent with live progress, per-task inspect links, pass rate, judge average, cancel/delete, and persisted batch history
- **Runs (History | Compare):** saved runs (inspect, export JSON, delete) plus run-to-run comparisons that auto-run for the selected pair and deep-link via `?baseline=&candidate=` (regressions, judge deltas, metric/split deltas)
- **Durable storage:** agents, suites, custom tasks, runs, and batches persist in Postgres via `DATABASE_URL` (SQLite fallback for local dev); agent API keys are encrypted at rest when `WORKBENCH_ENCRYPTION_KEY` is set

## Workspace URLs

| Route | Purpose |
|---|---|
| `/` | Home — publish an agent and read the contract |
| `/agents` | Public directory of all agents with public pass rate / judge metrics |
| `/methodology` | How Verdict scores agents: contract, checks, judge rubric, batches/compare, registry metrics |
| `/agents/{agent_id}` | Public agent overview — description, website link, stats, latest runs/batches |
| `/agents/{agent_id}/tasks` | Agent suites, suite JSON import, task library, custom tasks (e.g. `/agents/roamly-ai/tasks`); clicking a task opens Run & Inspect |
| `/agents/{agent_id}/run` | Focused Run & Inspect workspace (task sidebar + compact run bar + result); the Tasks tab stays active |
| `/agents/{agent_id}/history` | Runs — History view (inspect/export/delete) with the History | Compare toggle |
| `/agents/{agent_id}/compare` | Runs — Compare view; auto-runs for the selected pair and accepts `?baseline=&candidate=` deep links |
| `/agents/{agent_id}/batch` | Batches — batch runs for the agent with live progress |

## Custom HTTP agent contract

Any agent can be connected from the home page by exposing a JSON endpoint:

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
data: {"event": "node_start", "node": "plan", ...}

data: {"event": "node_complete", "node": "plan", "elapsed_ms": 420, ...}

data: {"event": "complete", "result": {"output": {"answer": "..."}, "metadata": {...}}}

data: {"event": "error", "error": "..."}
```

- `node_start` / `node_complete` pairs become trace steps with timings
  (`node_complete` `elapsed_ms` / `_elapsed_ms` is used when present, otherwise wall-clock).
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
| `array_length_max` | `path`, `max` | list length at most `max` |
| `max_value` | `path`, `value` | numeric value at path is at most `value` |
| `contains_all` | `path` (default `$text`), `values`, `fold` | every value appears in text at path; `fold: true` ignores accents + case; `$text` flattens all output strings |
| `not_contains` | `path` (default `$text`), `values`, `fold` | none of `values` appears in text at path |
| `non_empty` | `paths`, `any_of` | all `paths` non-empty and at least one path in each `any_of` group non-empty |

Legacy convenience keys are also supported: `must_mention`, `must_not_mention`,
`regex`, `fields`. A baseline `output_present` metric is always included.

### Suite JSON import

The **Tasks** tab inside an agent workspace imports a suite file for that agent (the UI attaches the current `agent_id`; the API requires it):

```json
{
  "name": "my-suite",
  "description": "optional",
  "tiers": {"smoke": ["task-1"]},
  "judge": {
    "metric": "answer_quality",
    "criteria": ["accuracy", "clarity"],
    "system_prompt": "Score the response ... Return JSON scores/rationales.",
    "when": [{"path": "output.answer", "truthy": true}]
  },
  "tasks": [
    {
      "id": "task-1",
      "message": "Answer the question",
      "expected": {"checks": [{"name": "answer_present", "type": "min_length", "path": "output.answer", "min": 40}]},
      "metadata": {"category": "general", "public_sample": true}
    }
  ]
}
```

`judge` is optional. `criteria` are the 1-5 rubric criterion names the judge
must return; `system_prompt` is the rubric prompt; `when` (optional) gates which
outputs are judged (all conditions must match); `metric` sets the headline
metric name (default `plan_quality`). Imported suites are stored in
`suites.json`; re-importing the same suite name replaces it. Multi-turn tasks
use `turns: [...]` instead of `message`.

API keys are stored server-side in `agents.json` (never returned to the browser). Agent URLs must be `http://` or `https://` with no embedded credentials; private/loopback/link-local targets are blocked unless `WORKBENCH_ALLOW_PRIVATE_AGENT_URLS=true` (useful for local agents).

## Local development

Backend (from repo root):

```bash
uv sync
uv run uvicorn verdict.workbench.app:app --host 127.0.0.1 --port 8000
```

Optional server env (put in `.env` at repo root or export):

```bash
# Judge key (DEEPSEEK_API_KEY is used automatically when set)
DEEPSEEK_API_KEY=...

# Optional: durable Postgres storage (Neon/managed Postgres). When unset,
# the Workbench uses local SQLite under WORKBENCH_DATA_DIR.
DATABASE_URL=postgresql://user:password@host/db?sslmode=require

# Optional: Fernet key that encrypts agent API keys at rest in the database.
# Generate: python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
WORKBENCH_ENCRYPTION_KEY=

# Optional
WORKBENCH_DATA_DIR=runs/workbench        # local SQLite + legacy JSON location
VERDICT_JUDGE_MODEL=deepseek-flash
WORKBENCH_RUNS_PER_HOUR=12               # per client IP
WORKBENCH_GLOBAL_RUNS_PER_HOUR=60
WORKBENCH_MAX_CONCURRENT_RUNS=1
WORKBENCH_MAX_CUSTOM_TASKS=50
WORKBENCH_MAX_TASK_CHARS=4000
WORKBENCH_BATCH_MAX_TASKS=50             # max tasks in one batch
WORKBENCH_BATCHES_PER_HOUR=8             # batches per client IP per hour
WORKBENCH_GLOBAL_BATCHES_PER_HOUR=12
WORKBENCH_MAX_CONCURRENT_BATCHES=1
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
| `GET` | `/api/config` | Limits + judge availability + storage backend |
| `GET` | `/api/agents/{id}/verify-owner` | Validate an owner token for one agent (`X-Agent-Owner-Tokens`) |
| `GET` | `/api/agents` | Connected agents with per-agent suite/task/run counts (secrets redacted) |
| `GET` | `/api/agents/{id}` | Single agent details + counts |
| `POST` | `/api/agents/submit` | Public agent submission (rate-limited per IP) — returns a one-time `owner_token` and its public workspace |
| `PUT` | `/api/agents/{id}` | Update an agent (name, URL, auth, stream mode, rotate/clear key) |
| `DELETE` | `/api/agents/{id}` | Delete an agent |
| `POST` | `/api/agents/{id}/test` | Send a ping task and report connection status |
| `GET` | `/api/suites?agent_id=` | Imported suite summaries (scoped by agent when filtered) |
| `POST` | `/api/suites/import` | Import/replace a suite JSON payload (`agent_id` required) |
| `DELETE` | `/api/suites/{id}` | Delete an imported suite |
| `GET` | `/api/tasks?agent_id=` | Imported suite tasks + custom tasks (scoped by agent when filtered) |
| `POST` | `/api/tasks` | Add a custom task (`agent_id` required) |
| `DELETE` | `/api/tasks/{id}` | Delete a custom task |
| `GET` | `/api/runs?agent_id=&limit=` | Saved run summaries (filtered by agent) |
| `POST` | `/api/runs` | Run one task live (`task_id`, `suite`, `agent_id`, optional judge; agent must own the task; judge scoring requires the agent owner token) |
| `GET` | `/api/runs/{id}` | Full saved run (trace, metrics, output) |
| `DELETE` | `/api/runs/{id}` | Delete a saved run |
| `GET` | `/api/compare?baseline=&candidate=` | Verdict comparison report |
| `POST` | `/api/batches` | Start a background batch run (`suite`, `agent_id`, optional `tier` / `task_ids` / `judge`; suite must belong to the agent) |
| `GET` | `/api/batches?agent_id=` | Recent batch summaries (filtered by agent) |
| `GET` | `/api/batches/{id}` | Batch progress, results, and summary |
| `POST` | `/api/batches/{id}/cancel` | Request cancellation of a running/queued batch |
| `DELETE` | `/api/batches/{id}` | Delete a completed/cancelled/failed batch record (task runs stay) |

Agent and judge API keys stay on the server. Live runs are protected by in-memory per-IP/hour and global/hour limits plus a max-concurrency gate; these limits apply to everyone (there is no admin bypass). Public submissions are rate-limited per IP (`WORKBENCH_SUBMISSIONS_PER_HOUR`, default 5) and the owner token is stored only as a SHA-256 hash; the plaintext token is returned once. Per-agent mutation endpoints (edit/delete agent, test connection, suite import/delete, custom task create/delete, run deletion, batches/cancel/delete) require the matching owner token in `X-Agent-Owner-Tokens` (comma-separated list allowed). Reads and judge-free single task runs stay public; judge-scored single runs require the owner token. Agent HTTP requests retry briefly on gateway or connection errors (free-tier cold starts) before recording a failed run.

All state lives in a portable `records` table managed by SQLAlchemy:

- **Postgres** when `DATABASE_URL` is set (`postgres://` and `postgresql://` URLs are normalized to `postgresql+psycopg://`); this is the production path and survives restarts/deploys.
- **SQLite** at `WORKBENCH_DATA_DIR/workbench.sqlite3` otherwise (local development/tests). Legacy JSON files (`agents.json`, `suites.json`, `custom_tasks.json`, `runs/*.json`) are migrated automatically on first startup.
- Agent API keys are stored server-side and never returned to the browser. When `WORKBENCH_ENCRYPTION_KEY` is set (Fernet key), keys are encrypted at rest (`api_key_enc`); without it they are stored server-side only.
- Batch runs execute tasks sequentially in a background task (one active batch by default), save one `RunResult` per task, and persist progress/results so completed batches and runs survive restarts. Batches left running during a restart are marked `interrupted`.

## Deployment

**Backend on Render:** use the root `render.yaml` blueprint (root directory = repo root). Set the secrets in the Render dashboard:

- `DEEPSEEK_API_KEY` (required for the judge)
- `DATABASE_URL` (a managed Postgres URL, e.g. Neon free tier, for durable storage; without it the service falls back to ephemeral SQLite in `/tmp`)
- `WORKBENCH_ENCRYPTION_KEY` (recommended Fernet key so stored agent API keys are encrypted at rest)

The health/config endpoints expose `storage` (`postgres` / `sqlite`) and `durable` (`true` / `false`), and the Workbench top bar shows the active storage badge.

**Frontend on Vercel:** import the repo, set **Root Directory** to `workbench/frontend` (Vite preset, build `npm run build`, output `dist`), and set `VITE_WORKBENCH_API_URL` to the Render URL. `workbench/frontend/vercel.json` adds the SPA rewrite.

## Tests

```bash
uv run pytest -q tests/test_workbench.py
```

Frontend type-check/build:

```bash
cd workbench/frontend && npm run build
```
