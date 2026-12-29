# Verdict Roamly Eval Workbench

A small interactive workbench on top of Verdict's Roamly suite:

- browse the 43-task Roamly suite (search + category filter)
- add and delete custom tasks
- run one task live through Roamly, with optional LLM judge
- inspect deterministic metrics, judge rubric/rationales, trace steps, and the answer/plan
- review saved runs and compare any two runs (regressions, judge deltas, metric deltas)

It is deliberately Roamly-first: React/Vite frontend + thin FastAPI wrapper around the existing Verdict runner.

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
| `GET` | `/api/tasks` | Built-in Roamly tasks + custom tasks |
| `POST` | `/api/tasks` | Add a custom task |
| `DELETE` | `/api/tasks/{id}` | Delete a custom task |
| `GET` | `/api/runs` | Saved run summaries |
| `POST` | `/api/runs` | Run one task live (optional judge) |
| `GET` | `/api/runs/{id}` | Full saved run (trace, metrics, output) |
| `GET` | `/api/compare?baseline=&candidate=` | Verdict comparison report |

API keys stay on the server. The public POST run endpoint is protected by in-memory per-IP/hour and global/hour limits plus a max-concurrency gate.

Records are stored as JSON files under `WORKBENCH_DATA_DIR`: custom tasks in `custom_tasks.json` and runs in `runs/<run_id>.json`. On Render's free plan `/tmp/verdict-workbench` is ephemeral, so custom tasks/history reset on restarts; connect a persistent disk or database later if needed.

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
