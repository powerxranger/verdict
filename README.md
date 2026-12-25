# Verdict

A lightweight, local-first evaluation harness for LLM agents.

[![Eval gate](https://github.com/powerxranger/verdict/actions/workflows/eval-gate.yml/badge.svg?branch=main)](https://github.com/powerxranger/verdict/actions/workflows/eval-gate.yml)
[![Live demo](https://img.shields.io/badge/Live_demo-Visit-4F46E5?style=flat-square)](https://powerxranger.github.io/verdict/)
[![Python 3.11+](https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)

Verdict turns agent behavior into repeatable, comparable eval runs. It is designed to stay small: tasks in, traces out, deterministic metrics first, and reports you can read without a dashboard.

## Why

Most agent evals are either a one-off script or a heavy platform. Verdict sits in between:

- **Local-first:** JSONL and Markdown reports, no database required.
- **Official metrics first:** Natural Plan uses the benchmark's constraint validator, not exact string matching.
- **Benchmark-agnostic:** the same runner works for static benchmarks and multi-step agent traces.
- **CI-friendly:** run a small suite on every pull request and a larger suite nightly.

## Status

- [x] Core schemas: `Task`, `Trace`, `MetricResult`, `RunResult`
- [x] Suite runner with optional concurrency
- [x] JSONL + Markdown reports
- [x] Echo suite and agent for testing the harness
- [x] Natural Plan adapter with official-style meeting and calendar metrics
- [x] Calendar hard-constraint validity metric
- [x] Repeated trials and pass^k
- [x] `verdict compare` with metric and task-level regressions
- [x] OpenAI-compatible baseline agent (OpenAI, DeepSeek, OpenRouter, Groq, etc.)
- [x] Token-based cost estimation (latency, tokens, and USD per run)
- [x] `--dry-run` mode for inspecting tasks without spending tokens
- [x] Self-contained HTML reports (`report.html`, `compare.html`)
- [x] Trajectory rendering: step timelines and tool calls in reports
- [x] Roamly AI adapter: HTTP/SSE agent with node-level steps + deterministic suite
- [x] LLM-as-judge plan quality rubric + human calibration tooling
- [x] GitHub Action regression gate
- [ ] τ-bench retail adapter (pass^k, multi-turn, tool use)
- [ ] Minimal read-only dashboard

## Quickstart

```bash
cd verdict
uv sync
uv run python scripts/download_natural_plan.py
```

Copy `.env.example` to `.env` and fill in one provider. DeepSeek is used automatically when `DEEPSEEK_API_KEY` is set.

Inspect the tasks without calling a model:

```bash
uv run verdict run --suite natural_plan --subset meeting --limit 2 --dry-run
```

Run a real eval:

```bash
uv run verdict run --suite natural_plan --subset meeting --limit 10
```

Reports are written to `runs/results.jsonl`, `runs/report.md`, and
`runs/report.html`. Regenerate the Markdown and HTML reports from an existing
run with `uv run verdict report --input runs/results.jsonl --output runs/`.

## Compare runs

Run a baseline, change your agent, run again, then compare:

```bash
uv run verdict compare \
  --baseline runs/baseline.jsonl \
  --candidate runs/candidate.jsonl \
  --output runs/compare
```

The comparison reports:

- metric pass-rate deltas with confidence intervals
- task-level regressions and improvements
- new failed metrics per regressed task
- added and removed tasks
- mean latency and cost deltas

Add `--fail-on-regression` to exit with code 1 when any task regresses. That is
the CI gate:

```bash
uv run verdict compare \
  --baseline runs/baseline.jsonl \
  --candidate runs/candidate.jsonl \
  --fail-on-regression
```

## HTML reports

Every `verdict run` and `verdict report` writes a single self-contained
`report.html`; every `verdict compare` writes `compare.html` next to
`compare.json` and `compare.md`.

- Inline CSS, no external requests: the file works offline and from `file://`.
- Summary cards (pass rate with 95% Wilson CI, pass^k, latency, cost, failed runs).
- Metric tables, breakdowns by `num_people` / `num_days` / `category`, and
  per-task consistency.
- Expandable traces: metrics, output, expected answer, prompt, and metadata.
- Agentic traces: a step timeline (status, timing, metadata) and tool-call
  tables with latency and error details.
- Comparison pages with a regression banner, metric deltas, and side-by-side
  baseline vs candidate trace inspection.
- Machine-readable data is embedded as JSON in
  `<script type="application/json" id="verdict-data">`.

Because it is a static file, `report.html` / `compare.html` can be published
as-is on GitHub Pages or any static host for a public demo.

Use `--baseline-label` / `--candidate-label` on `verdict compare` to give runs
readable names in the reports instead of file paths.

## Public demo

A ready-to-publish static demo lives in [`docs/`](docs/index.html):

- `docs/index.html` — landing page with headline numbers and links
- `docs/compare/regression.html` — regression report with side-by-side traces
- `docs/reports/meeting100.html` — 100-task meeting planning run
- `docs/reports/calendar-pass3.html` — calendar run with pass^3 and trials
- `docs/reports/roamly-11.html` — live Roamly AI run with trajectories and judge scores
- `docs/reports/echo.html` — deterministic harness self-check

Rebuild it from the recorded runs in `runs/`:

```bash
uv run python scripts/build_demo.py
```

To publish with GitHub Pages, push the repository and set **Settings → Pages →
Build and deployment → Source: Deploy from a branch → `main` / `/docs`**.

## CI gate

The workflow at `.github/workflows/eval-gate.yml` runs on every pull request and
push to `main`:

1. `uv run pytest -q`
2. Deterministic echo suite + `verdict compare --fail-on-regression`
3. Live Natural Plan gate: 10 stratified meeting tasks and 10 stratified
   calendar tasks, compared against the stored baselines in `ci/baseline/`,
   failing the job on any regression
4. Uploads results and HTML reports as the `verdict-reports` artifact

Add a `DEEPSEEK_API_KEY` (or `OPENAI_API_KEY` / `VERDICT_LLM_API_KEY`) repository
secret to enable the live gate. Without a key, or on pull requests from forks,
the live gate is skipped with a notice while tests and the deterministic gate
still run. See [`ci/README.md`](ci/README.md) for baseline refresh steps.

## Natural Plan

[Natural Plan](https://github.com/google-deepmind/natural-plan) is a planning benchmark from Google DeepMind with trip planning, meeting planning, and calendar scheduling tasks. Verdict uses **meeting planning** and **calendar scheduling** so the public benchmark stays non-travel.

The adapter reads the official JSON files directly:

```text
data/natural_plan/meeting_planning.json
data/natural_plan/calendar_scheduling.json
```

### Metrics

Verdict adapts the official evaluation logic:

- **Meeting planning:** parse the proposed schedule, count valid meetings, and compare that count with the golden plan's valid-meeting count. A different valid schedule can earn the same score.
- **Calendar scheduling:** parse the proposed day and time range, then compare it with the golden solution.

Verdict also adds a `calendar_constraints_valid` metric that checks hard
scheduling constraints independently of the golden answer:

- day is one of the allowed days
- start and end fall inside the work window
- duration matches the request
- the slot does not overlap any participant's busy interval

This separates "different from the golden answer" from "actually invalid."

### Repeated trials and pass^k

Use `--trials N` to repeat each task. The report then includes:

- **Pass^k:** the fraction of tasks where all k trials passed
- **Consistency by task:** per-task pass rates across trials

```bash
uv run verdict run --suite natural_plan --subset calendar --limit 5 --trials 3 --concurrency 2
```

### Prompting

The default is `prompt_5shot`, matching the benchmark's few-shot setting. Use `--prompt-field prompt_0shot` for a cheaper baseline.

## Roamly AI (own agent)

[Roamly AI](https://github.com/powerxranger/roamly-ai) is a separate LangGraph
travel-planning project (FastAPI backend + React frontend). The `roamly` suite
evaluates the deployed agent end to end over its HTTP API:

```bash
uv run verdict run --suite roamly --concurrency 2 --output runs/roamly-11
```

- **Agent:** `RoamlyAgent` creates a guest profile, calls `/api/travel/stream`,
  and records every `node_complete` LangGraph event as a trace step with a
  timestamp. Reports show a 7-node timeline per plan (router → research →
  flights / hotels / weather / essentials → itinerary). Agent failures become
  failed traces instead of crashing the run.
- **Tasks:** [`data/roamly/tasks.json`](data/roamly/tasks.json) — 8 trip
  requests with explicit origins, plus off-topic, travel-advice, and
  missing-origin routing cases.
- **Deterministic metrics:** `response_type_ok`, `answer_present`,
  `plan_present`, `itinerary_day_count` (partial-credit score),
  `destinations_covered` (accent-folded), and `plan_sections_complete`
  (overview, budget, days, hotels, transit, weather, recommendations, follow-ups).

### LLM-as-judge

Open-ended plan quality is scored by an LLM judge with a fixed rubric:
`itinerary_quality`, `grounding`, `personalization`, `completeness`, and
`clarity` (1-5 each). The judge sees the traveler request plus a compact JSON
view of the structured plan.

```bash
# judge an existing run without re-running the agent
uv run verdict judge --input runs/roamly-11/results.jsonl --output runs/roamly-11-judged

# or judge during a run
uv run verdict run --suite roamly --judge
```

- Five `judge_<criterion>` metrics carry normalized sub-scores and rationales.
- `plan_quality` is the headline metric: pass when the mean of the five
  criteria is at least `--threshold` (default 3.5), score normalized to 0..1.
- Judge token usage and estimated cost are stored in metric metadata.
- Judge settings fall back to `VERDICT_LLM_*`; override with
  `VERDICT_JUDGE_API_KEY`, `VERDICT_JUDGE_BASE_URL`, `VERDICT_JUDGE_MODEL`.

### Human calibration

Build a browser label sheet from any run, rate the plans yourself, then compare
your labels with the judge:

```bash
uv run python scripts/make_label_sheet.py \
  --input runs/roamly-11/results.jsonl \
  --output runs/roamly-11-judged/label_sheet.html
# download human_labels.json from the page, save it as data/roamly/human_labels.json
uv run verdict calibrate \
  --labels data/roamly/human_labels.json \
  --predictions runs/roamly-11-judged/results.jsonl \
  --output runs/roamly-11-calibration
```

The calibration report includes mean absolute error, exact and within-one
agreement, Spearman rank correlation, and quadratic weighted kappa. A schema
example lives in [`data/roamly/human_labels.example.json`](data/roamly/human_labels.example.json).

## Core concepts

```text
Task ──> Agent ──> Trace ──> Suite.score() ──> MetricResult ──> RunResult
```

- **Task:** an input plus expected behavior and metadata.
- **Agent:** anything that turns a task into a trace.
- **Trace:** the agent's output plus optional steps, tool calls, latency, and cost.
  The baseline LLM agent records prompt/completion tokens (including DeepSeek
  cache-hit tokens) and estimates `cost_usd` from provider list prices. Override
  rates with `VERDICT_INPUT_PRICE_PER_MTOK`, `VERDICT_OUTPUT_PRICE_PER_MTOK`, and
  `VERDICT_CACHE_HIT_PRICE_PER_MTOK` when prices change.
- **Suite:** loads tasks and scores traces.
- **MetricResult:** a named pass/fail or score with an explanation.

The `Trace` schema intentionally supports both static benchmarks (empty `steps`) and agentic runs (steps + tool calls).

## Repository layout

```text
src/verdict/
  schemas.py          # Task, Trace, MetricResult, RunResult
  runner.py           # run a suite, optional concurrency
  metrics.py          # exact match, contains, numeric helpers
  pricing.py          # token-based cost estimation
  report.py           # JSONL + Markdown summaries
  html_report.py      # self-contained HTML run and compare reports
  compare.py          # run-to-run diffs and regressions
  judge.py            # LLM-as-judge rubric scoring for Roamly plans
  calibration.py      # human vs judge agreement statistics
  cli.py              # verdict run / report / compare / judge / calibrate
  agents/
    echo.py           # deterministic test agent
    llm.py            # OpenAI-compatible baseline agent
    roamly.py         # Roamly AI HTTP + streaming agent adapter
  suites/
    echo.py           # deterministic smoke suite
    natural_plan.py   # official dataset adapter
    roamly.py         # Roamly AI deterministic checks
  benchmarks/
    natural_plan.py   # official-style validators
data/roamly/
  tasks.json          # Roamly eval tasks
  human_labels.example.json
scripts/
  download_natural_plan.py
  make_label_sheet.py # self-contained human labeling page
  build_demo.py       # rebuild the static public demo under docs/
ci/
  baseline/           # stored CI baselines for the 10-task stratified gates
  README.md
docs/                 # static public demo (GitHub Pages ready)
.github/
  workflows/
    eval-gate.yml     # tests + deterministic gate + live Natural Plan gate
tests/
```

## Sample baseline

A baseline with `deepseek-chat` on 2026-12-13. This is one model and one run;
treat it as a starting point, not a benchmark claim.

| Run | Tasks | Metric | Result |
|---|---:|---|---:|
| Meeting, stratified | 100 | meeting accuracy | 52.0% (95% CI 42-62%) |
| Meeting, stratified | 100 | meeting recall | 71.8% |
| Meeting, stratified | 100 | mean missed meetings | 1.8 |
| Calendar, stratified | 10 | calendar accuracy | 40.0% |
| Calendar, stratified | 10 | hard constraints valid | 50.0% |
| Meeting, 3 trials | 5 | pass^3 | 80.0% |
| Calendar, 3 trials | 5 | pass^3 | 40.0% |

Meeting accuracy by number of people (10 tasks per group):

| People | Pass rate |
|---:|---:|
| 1 | 100% |
| 2 | 90% |
| 3 | 80% |
| 4 | 90% |
| 5 | 50% |
| 6 | 60% |
| 7 | 30% |
| 8 | 20% |
| 9 | 0% |
| 10 | 0% |

The decline is gradual, not a single cliff. The model usually still produces a
valid partial schedule: average recall is 71.8%, so the binary score hides real
progress. Use `meeting_recall` and `meeting_gap` to see partial credit.

### Roamly AI baseline

Live run against the deployed Roamly backend on 2026-12-25 (11 tasks, 8 plans);
judge model `deepseek-chat`, threshold 3.5.

| Run | Tasks | Metric | Result |
|---|---:|---|---:|
| Roamly live | 11 | response type correct | 100% (11/11) |
| Roamly live | 8 plans | structural checks (days, destinations, sections) | 100% (8/8) |
| Roamly live | 8 plans | judge `plan_quality` pass rate | 87.5% (7/8) |
| Roamly live | 8 plans | judge mean quality | 3.85 / 5 |
| Roamly live | 8 plans | mean latency | 31.8 s (7-node trajectory per plan) |

The judge's one failure is the 6-day Iceland Ring Road plan: it flags
unrealistic driving days and an implausible July temperature range. Judge
sub-scores show grounding (3.4/5) is the weakest dimension, versus clarity
(4.0/5) and completeness (4.4/5).

## Design principles

1. **Make the metric trustworthy before making it pretty.** No dashboard until the scoring is reproducible.
2. **Keep the core generic.** Benchmark-specific logic belongs in adapters.
3. **Prefer deterministic checks.** Use an LLM judge only where exact match cannot work.
4. **Report uncertainty.** Run repeated trials for nondeterministic agents and report pass^k.
5. **Stay local-first.** Add infrastructure only when the eval loop demands it.

## Roadmap

1. ~~Natural Plan adapter + baseline LLM agent + official-style report.~~
2. ~~`verdict compare` with regression exit codes.~~
3. ~~Self-contained HTML report.~~
4. ~~GitHub Action regression gate.~~
5. ~~Trajectory rendering + Roamly AI adapter + deterministic suite.~~
6. ~~LLM-as-judge rubric + calibration tooling.~~ Run a human labeling study and tune the judge.
7. τ-bench retail adapter + multi-turn tool-use traces.
8. Minimal read-only dashboard.

## License

Verdict is released under the [MIT License](LICENSE).

The Natural Plan benchmark data used by the `natural_plan` suite — including the
test fixtures under `tests/fixtures/` and the stored CI baselines under
`ci/baseline/` — is licensed CC-BY 4.0 by Google DeepMind. See
[google-deepmind/natural-plan](https://github.com/google-deepmind/natural-plan)
for details.
