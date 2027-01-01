<p align="center">
  <img src="workbench/frontend/public/verdict-mark.svg" width="84" height="84" alt="Verdict logo" />
</p>

<h1 align="center">Verdict</h1>

<p align="center">An agent-agnostic evaluation harness for LLM agents: connect an HTTP agent, import a task suite, run it, inspect traces/metrics/judge scores, then compare versions.</p>

<p align="center">
  <a href="https://github.com/powerxranger/verdict/actions/workflows/ci.yml"><img src="https://github.com/powerxranger/verdict/actions/workflows/ci.yml/badge.svg?branch=main" alt="CI" /></a>
  <a href="https://verdict-workbench.vercel.app"><img src="https://img.shields.io/badge/Live_workbench-Visit-2F5D4A?style=flat-square" alt="Live workbench" /></a>
  <a href="https://www.python.org/"><img src="https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&logoColor=white" alt="Python 3.11+" /></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/License-MIT-green.svg" alt="License: MIT" /></a>
</p>

Verdict contains no agent-specific adapters, suites, or rubrics in the codebase. Agents are connected through the Workbench (or CLI) over a generic JSON / SSE HTTP contract, and suites — tasks, declarative checks, tiers, judge rubric — are imported as JSON through the UI. The live registry features Roamly AI (LLM, streaming) through that flow — its eval endpoint and suite file live in the [Roamly repo](https://github.com/powerxranger/roamly-ai/tree/main/eval) — alongside the lightweight, LLM-backed [Recipe Agent](https://github.com/powerxranger/recipe-agent). Two very different agents on the same UI contract prove portability; [Support Agent](https://github.com/powerxranger/support-agent) and [Study Agent](https://github.com/powerxranger/study-agent) are ready-to-add extras for the same flow. See [DEMO.md](DEMO.md) for the interview walkthrough.

## Features

- **Agent-agnostic transport:** JSON (`POST` task → `{output, ...}`) or SSE streaming (`node_start` / `node_complete` / `complete` events → trace steps + output)
- **Declarative suites:** import suite JSON with tasks, checks, tiers, and an optional LLM judge rubric
- **Trace-aware:** captures step timelines, timings, tool calls, latency, usage, and optional `cost_usd`
- **Deterministic first:** declarative checks (`equals`, `contains_all`, `non_empty`, ...) plus an optional rubric judge
- **UI + CLI:** interactive Workbench (React/Vite + FastAPI) and the same runner from the CLI
- **Workbench production path:** durable Postgres/SQLite storage, encrypted agent keys at rest, background batch suite runs with live progress, edit/delete agents and runs, export run JSON
- **Reports + comparison:** JSONL, Markdown, self-contained HTML, regression comparison, pass^k trials, judge calibration

## Workbench

Live: [verdict-workbench.vercel.app](https://verdict-workbench.vercel.app) · [Methodology](https://verdict-workbench.vercel.app/methodology) · [Public Agents](https://verdict-workbench.vercel.app/agents) (API: [verdict-workbench-api.onrender.com](https://verdict-workbench-api.onrender.com))

The Workbench is organized around agents and their own workspaces:

1. **Navbar + public registry** — top navigation has `Home`, an `Agents` menu (All Agents directory + every public agent with pass rate), and `Methodology`; `/agents` is the public directory with search, sort, and transport/access filters, and `/methodology` explains the contract, checks, judge, batches, and metrics
2. **Home (`/`)** — centered headline and one-line pitch, then the publish form as the main card (beside a short "What you get" card with an example verdict), followed at the bottom by a compact list of public agents (flagship agent first, with pass rate, judge avg, and previous-batch delta)
3. **Per-agent public workspace (`/agents/<agent_id>/...`)** — four tabs built around a simple loop (pick a task → run → inspect → compare):
   - **Overview** (`/agents/<id>`) — public summary: description, website link, pass rate, judge average, latest runs/batches
   - **Tasks** (`/agents/<id>/tasks`) — suites, task library, suite JSON import, custom tasks, and batch triggers; clicking any task opens the focused **Run & Inspect** workspace (`/agents/<id>/run?task=...`), where the owner can enable judge scoring and public visitors get judge-free runs
   - **Runs** (`/agents/<id>/history`) — saved runs with inspect/delete, export JSON, and a **History | Compare** toggle; comparisons auto-run and deep-link via `/agents/<id>/compare?baseline=<run>&candidate=<run>`
   - **Batches** (`/agents/<id>/batch`) — full-suite or tier batch runs with live progress, per-task results, judge averages, cancel/delete

Agents, suites, custom tasks, runs, and batches are strictly scoped per agent; importing a suite or creating a task requires the agent id, and cross-agent runs/batches are rejected. Results are public by default. Anyone can publish an agent from the home page and receives a one-time owner token (stored in the browser; re-enter it on any device via **Owner Token** on the agent page) to manage that agent. There is no global admin account: every agent is managed only by its owner. See `/methodology` for how checks, the rubric judge, and registry metrics work.

```bash
uv sync
uv run uvicorn verdict.workbench.app:app --host 127.0.0.1 --port 8000
cd workbench/frontend && npm install && npm run dev
```

See [`workbench/README.md`](workbench/README.md) for contracts, suite schema, API reference, environment variables, and deployment notes.

## CLI

```bash
# Dry-run: load tasks from a suite JSON
uv run verdict run --suite-file path/to/suite.json --agent-url https://agent.example/eval --dry-run

# Run a suite against an HTTP/SSE agent
uv run verdict run --suite-file path/to/suite.json --agent-url https://agent.example/eval --stream --task task-1

# Re-score saved results with the suite's judge rubric
uv run verdict judge --input runs/results.jsonl --suite-file path/to/suite.json
```

Other commands: `verdict report --input runs/results.jsonl`, `verdict compare --baseline a.jsonl --candidate b.jsonl`, `verdict calibrate --labels labels.json --predictions judged.jsonl`.

## Connect an agent

Any HTTP agent can be evaluated by exposing an endpoint that accepts:

```http
POST <endpoint URL>
Content-Type: application/json
Authorization: Bearer <api_key>   # header/scheme configurable; key optional

{"task_id": "...", "input": {"message": "...", "turns"?: ["..."]}, "expected": {...}, "metadata": {...}}
```

**JSON mode** — return:

```json
{
  "output": {"answer": "..."},
  "steps": [{"name": "step", "status": "ok"}],
  "tool_calls": [{"name": "tool", "status": "ok"}],
  "latency_ms": 123,
  "cost_usd": 0.002,
  "metadata": {"model": "..."}
}
```

Only `output` is required.

**SSE stream mode** — send `Accept: text/event-stream` and emit:

```text
data: {"event": "node_start", "node": "plan", "_elapsed_ms": 2}

data: {"event": "node_complete", "node": "plan", "_elapsed_ms": 420}

data: {"event": "complete", "result": {"output": {"answer": "..."}, "latency_ms": 730, "metadata": {...}}}

data: {"event": "error", "error": "..."}
```

`node_start` / `node_complete` pairs become trace steps; `complete.result` is a generic payload (`output` + optional `metadata`) or a bare output value. If a streaming endpoint returns plain JSON, Verdict falls back to the JSON contract. Agent API keys are stored server-side and never returned to the browser; private/loopback URLs are blocked unless `WORKBENCH_ALLOW_PRIVATE_AGENT_URLS=true`.

## Declarative checks

A task's `expected.checks` list is evaluated against `{output, metadata}` dotted paths:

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
| `contains_all` | `path` (`$text` default), `values`, `fold` | every value appears in text at path; `fold: true` ignores accents + case |
| `not_contains` | `path` (`$text` default), `values`, `fold` | none of `values` appears in text at path |
| `non_empty` | `paths`, `any_of` | all `paths` non-empty and at least one path in each `any_of` group non-empty |

Legacy convenience keys are also supported: `must_mention`, `must_not_mention`, `regex`, `fields`. A baseline `output_present` metric is always included.

## Suite JSON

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
      "expected": {
        "checks": [
          {"name": "answer_present", "type": "min_length", "path": "output.answer", "min": 40}
        ]
      },
      "metadata": {"category": "general", "public_sample": true}
    }
  ]
}
```

- `judge` is optional; `criteria` are the 1-5 rubric criterion names, `system_prompt` is the rubric prompt, `when` gates which outputs are judged (all conditions must match), `metric` sets the headline metric name (default `plan_quality`)
- Multi-turn tasks use `turns: ["...", "..."]` instead of `message`
- `metadata.public_sample: true` marks showcase tasks for split reporting (other tasks in the suite default to held-out)

## Core concepts

- **Task** — id, input (`message` or `turns`), expected checks, metadata
- **Trace** — output, steps, tool calls, latency, cost, metadata
- **MetricResult / RunResult** — named per-task checks/scores, stored as JSONL
- **Agent** — anything implementing `async run(task) -> Trace`; `verdict.agents.http.HttpAgent` handles JSON and SSE endpoints
- **Suite** — tasks + scoring; `verdict.suites.loader.DeclarativeSuite` loads suite JSON and scores with `verdict.suites.generic.GenericSuite`
- **Judge** — optional `verdict.judge.RubricJudge` configured by the suite

## Repository layout

```text
src/verdict/
  schemas.py            # Task, Trace, MetricResult, RunResult
  runner.py             # run a suite, concurrency, trials/pass^k
  metrics.py            # metric helpers
  pricing.py            # token-based cost estimation
  report.py             # JSONL + Markdown reports, pass^k, splits
  html_report.py        # self-contained HTML run/compare reports
  compare.py            # run-to-run deltas and regressions
  splits.py             # showcase vs held-out split helpers
  judge.py              # generic rubric judge + judge_results
  calibration.py        # human vs judge agreement statistics
  cli.py                # verdict run / report / compare / judge / calibrate
  agents/
    http.py             # generic HTTP JSON + SSE agent adapter
  suites/
    generic.py          # declarative checks engine
    loader.py           # suite JSON validation + DeclarativeSuite
  workbench/
    app.py              # FastAPI backend for the Workbench
workbench/
  frontend/             # React + Vite Workbench UI
tests/
.github/workflows/
  ci.yml                # backend tests + workbench frontend build
```

## CI

The workflow at `.github/workflows/ci.yml` runs on every pull request and push to `main`:

1. `uv run pytest -q`
2. Workbench frontend `npm ci && npm run build`

No live LLM key or external agent is required in CI.

## Roadmap

1. ~~Generic HTTP JSON + SSE agent adapter~~ (done)
2. ~~Declarative checks engine + suite JSON import + rubric judge~~ (done)
3. Remove all agent-specific code from Verdict; agents are configured purely through the UI (done)
4. Durable storage for agents, suites, runs, and batches (Postgres/SQLite) + encrypted API keys at rest (done)
5. Batch suite runs with live progress (done)
6. ~~Small second reference agent ([Recipe Agent](https://github.com/powerxranger/recipe-agent)) proving portability end-to-end~~ (done)
7. ~~More deterministic public reference agents ([Support Agent](https://github.com/powerxranger/support-agent), [Study Agent](https://github.com/powerxranger/study-agent)) with suites and public smoke batches~~ (done)

## License

MIT
