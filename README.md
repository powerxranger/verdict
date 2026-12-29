# Verdict

A lightweight, local-first evaluation harness for LLM agents.

[![Eval gate](https://github.com/powerxranger/verdict/actions/workflows/eval-gate.yml/badge.svg?branch=main)](https://github.com/powerxranger/verdict/actions/workflows/eval-gate.yml)
[![Live workbench](https://img.shields.io/badge/Live_workbench-Visit-4F46E5?style=flat-square)](https://verdict-workbench.vercel.app)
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
- [x] Roamly AI adapter: HTTP/SSE agent with node timing, multi-turn tasks, and a 43-task deterministic suite
- [x] LLM-as-judge plan quality rubric + human calibration tooling (12-plan study; rubric v2 tightened for leniency)
- [x] GitHub Action regression gate
- [x] Roamly Eval Workbench: task browser, live single-task runs, trace/judge inspector, history, and run compare (React/Vite + FastAPI)
- [ ] τ-bench retail adapter (pass^k, multi-turn, tool use)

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

Because it is a static file, `report.html` / `compare.html` can be opened
locally or published as-is on any static host.

Use `--baseline-label` / `--candidate-label` on `verdict compare` to give runs
readable names in the reports instead of file paths.

## Static report artifacts

Archived static report pages live in [`docs/`](docs/index.html). GitHub Pages
hosting has been retired; the live interactive demo is the Roamly Eval
Workbench below.

- `docs/index.html` — landing page with headline numbers and links
- `docs/compare/regression.html` — regression report with side-by-side traces
- `docs/compare/roamly-fix.html` — before/after comparison proving the Roamly router fix
- `docs/compare/roamly-quality.html` — before/after judge comparison for the Roamly quality fixes
- `docs/reports/meeting100.html` — 100-task meeting planning run
- `docs/reports/calendar-pass3.html` — calendar run with pass^3 and trials
- `docs/reports/roamly.html` — live Roamly AI run with trajectories and judge scores (rubric v1)
- `docs/reports/roamly-calibration.html` — human calibration study: judge rubric v1 vs v2 on the same 12 saved plans
- `docs/reports/echo.html` — deterministic harness self-check

Rebuild it from the recorded runs in `runs/`:

```bash
uv run python scripts/build_demo.py
```

## Roamly Eval Workbench

Live: https://verdict-workbench.vercel.app (API: https://verdict-workbench-api.onrender.com)

[`workbench/`](workbench/README.md) contains a small interactive workbench on
top of the Roamly suite: browse tasks, add custom tasks, run one task live,
inspect trace/metrics/judge output, and compare saved runs. It is a React/Vite
frontend plus a thin FastAPI wrapper (`verdict.workbench.app`) around the same
Verdict runner; API keys stay on the server.

```bash
uv run uvicorn verdict.workbench.app:app --host 127.0.0.1 --port 8000
cd workbench/frontend && npm install && npm run dev
```

Deploy target: FastAPI on Render (root `render.yaml`) + React/Vite on Vercel
(root directory `workbench/frontend`). See [`workbench/README.md`](workbench/README.md).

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

[Roamly AI](https://github.com/powerxranger/roamly-ai) ([live app](https://roamly-frontend-eight.vercel.app/)) is a separate LangGraph
travel-planning project (FastAPI backend + React frontend). It streams two
parallel planning lanes: a `trip_branch` subgraph (flights / hotels / weather →
itinerary) and an `essentials` lane, joined by a `finalize` step. The `roamly`
suite evaluates the deployed agent end to end over its HTTP API:

```bash
uv run verdict run --suite roamly --concurrency 2 --output runs/roamly-43
```

- **Agent:** `RoamlyAgent` creates a fresh guest profile per task (so a large
  suite does not exhaust one guest's planning quota; set `ROAMLY_API_TOKEN` to
  reuse a static token instead), calls `/api/travel/stream`, and pairs
  `node_start` with `node_complete` events so every trace step records its
  start, completion, and duration. Plans show a 6-node timeline with real
  per-node durations (router → flights / hotels / weather / essentials →
  itinerary). Agent failures become failed traces instead of crashing the run.
- **Multi-turn tasks:** a task may define `turns` instead of a single `message`.
  Every turn is sent on the same Roamly thread, and
  `trace.metadata["response_types"]` records each turn's response type. This
  covers the clarification flow (missing origin or duration → conversation →
  complete details → plan) and follow-up edits ("add a day trip to Pompeii on
  Day 3").
- **Tasks:** [`data/roamly/tasks.json`](data/roamly/tasks.json) — 43 live tasks:
  27 single-turn plans (including Roamly's landing-page sample prompts, a
  date-range duration case, open-jaw and multi-city routes, road trips, strict
  party-total budgets, and 9 India-focused requests such as Delhi-Varanasi by
  train, Mumbai-Goa in INR, Bangalore-Coorg, the Golden Triangle, Ladakh,
  Delhi-Bali in INR, and Kerala in monsoon), 8 routing/advice/boundary cases
  (off-topic, prompt injection, travel advice, no-destination advice, missing
  origin, missing duration, driving across an ocean, and a 3-day London-Sydney
  round trip), and 8 multi-turn conversations (clarify origin or duration then
  plan; add a day trip; switch to train; change hotel; relax one day; generic
  long-haul short-trip infeasibility; Delhi-Sydney 3-day short-trip
  infeasibility across turns).
- **Deterministic metrics:** `response_type_ok`, `answer_present`,
  `plan_present`, `itinerary_day_count` (partial-credit score),
  `destinations_covered` (accent-folded), `plan_sections_complete` (overview,
  budget, days, hotels, transit, weather, recommendations, follow-ups),
  `final_night_at_return_city` (multi-city stays end at the flight-home city
  when it is one of the bases), `turn_sequence_ok` (multi-turn response-type
  sequence), `intent_type_ok` / `turn_intents_ok` (router intent, including
  `infeasible` and edit intents), and `key_points_covered` (follow-up edits
  such as "Pompeii", "train", or "Trastevere" across the answer and structured
  transit/hotel sections).

### LLM-as-judge

Open-ended plan quality is scored by an LLM judge with a fixed rubric:
`itinerary_quality`, `grounding`, `personalization`, `completeness`, and
`clarity` (1-5 each). The judge sees the traveler request (all turns for
multi-turn tasks) plus a compact JSON view of the structured plan.

Rubric v2 scores each criterion on explicit anchors: **5** = would use as-is,
**4** = good with at most cosmetic nits, **3** = usable but needs at least one
real fix, **2** = several real problems or one serious defect, **1** = wrong or
unusable. A material defect — budget arithmetic that does not add up, a
date/season contradiction, unresolved arrival or return logistics, a dropped
earlier-turn requirement, needless backtracking, excessive hotel changes, or an
unjustified upgrade — caps the affected criterion at 3 and blocks a 4 or 5
overall. Before scoring, the judge is told to add up the budget, check
dates/season against the request and activities, confirm earlier-turn
requirements still hold, and sanity-check the route order.
The recorded run reports and comparisons below were scored with rubric v1 (kept
so their before/after metrics stay on a single rubric); the human calibration
study shows the impact of v2 on the same plans.

```bash
# judge an existing run without re-running the agent
uv run verdict judge --input runs/roamly-17/results.jsonl --output runs/roamly-17-judged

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
  --input runs/roamly-17/results.jsonl \
  --output runs/roamly-17-judged/label_sheet.html
# download human_labels.json from the page, save it as data/roamly/human_labels.json
uv run verdict calibrate \
  --labels data/roamly/human_labels.json \
  --predictions runs/roamly-17-judged/results.jsonl \
  --output runs/roamly-17-calibration
```

The calibration report includes mean absolute error, exact and within-one
agreement, Spearman rank correlation, and quadratic weighted kappa. A schema
example lives in [`data/roamly/human_labels.example.json`](data/roamly/human_labels.example.json).

#### Initial calibration result (12 Roamly release plans)

A strict single-reviewer pass over the 12 release plans (labels in
[`data/roamly/human_labels.json`](data/roamly/human_labels.json), scored on the
anchors printed on the label sheet) exposed a leniency problem in rubric v1:
the judge averaged 4.05/5 while the human mean was 3.17/5, and it gave 4.0-4.2
to plans the reviewer scored 2-3 for concrete budget, season, route, and
multi-turn defects. Tightening the anchors and adding the material-defect cap
(rubric v2), then re-judging the same saved plans with the same judge model and
no new Roamly runs (about $0.02), improved agreement:

| Metric (12 paired plans) | Judge v1 | Judge v2 |
|---|---:|---:|
| Mean absolute error (1-5 scale) | 0.95 | **0.67** |
| Within 1 point | 50.0% | **75.0%** |
| Exact agreement | 25.0% | 8.3% |
| Spearman rank correlation | -0.28 | **0.53** |
| Quadratic weighted kappa (rounded) | 0.00 | **0.38** |
| Mean judge score (human mean: 3.17) | 4.05 | 3.47 |
| Plans at the 3.5 pass threshold | 12/12 | 5/12 |

Exact agreement compares the human integer with the judge's fractional mean, so
it mostly reflects rounding. Caveats: n = 12 from one release run, the labels
are one strict reviewer's judgment, and rubric v2 was tightened after inspecting
these labels, so part of the gain is in-sample. The next step is a held-out
label set and a second reviewer. Full per-plan table:
[`docs/reports/roamly-calibration.html`](docs/reports/roamly-calibration.html).

Reproduce the v2 calibration from the saved release run:

```bash
uv run verdict judge \
  --input runs/roamly-17-release/results.jsonl \
  --output runs/roamly-17-release-judged-v2
uv run verdict calibrate \
  --labels data/roamly/human_labels.json \
  --predictions runs/roamly-17-release-judged-v2/results.jsonl \
  --output runs/roamly-17-release-calibration-v2
```

#### Known disagreement: Iceland 6-day Ring Road

One labeled plan, `iceland-ring-road-6d`, stays below the 3.5 judge threshold under
rubric v2 (3.0-3.4 / 5) while the strict human review gave it 4/5. The task asks for
Iceland's full Ring Road in 6 days, which comfortably needs 7-8 days; the human
review credited the planner for honestly narrowing the trip to "Iceland: South Coast
& Golden Circle", explaining the trade-off in the overview, and repeating it in the
recommendations. The judge still treats the narrowed route as a dropped requirement
(personalization 3) and also catches a real parallel-planning gap: hotels can pick an
overnight base the itinerary never uses, and the return drive is still long.

We keep the task in the full suite and the smoke tier rather than removing an
inconvenient failure - deleting it would cherry-pick the eval and break comparability.
The disagreement documents two real limits: (1) the judge rubric can treat an
explained, realistic scope adjustment as a "dropped requirement" defect, and (2)
hotels and itinerary run in parallel without a shared list of overnight bases. If
revisited, the principled fixes are to clarify the rubric for explained scope
adjustments and to pin/share one overnight-base plan between hotels and itinerary -
not to delete the case.

### Keeping eval costs down

Every full Roamly run calls the live agent (about six LLM calls and five web
searches per plan) plus one judge call per plan, so iterate on what changed:

```bash
# only the tasks you touched (repeatable or comma-separated)
uv run verdict run --suite roamly --task iceland-ring-road-6d,rome-add-daytrip --judge

# 4 representative tasks: one plan, one road trip, one multi-turn, one routing case
uv run verdict run --suite roamly --smoke --judge

# re-run just the tasks that failed in a previous results.jsonl
uv run verdict run --suite roamly --only-failed runs/roamly-17-release/results.jsonl --judge

# re-score existing results without calling Roamly again
uv run verdict judge --input runs/roamly-17-release/results.jsonl --output runs/roamly-17-release-judged
```

- **Search caching:** Roamly caches successful Tavily results in its database
  (72 h default; 7 days for weather and essentials), so rerunning the same
  queries does not spend search credits again. Tune with
  `SEARCH_CACHE_TTL_HOURS` (0 disables). The cache lives in Postgres in
  production, so free-plan restarts keep it warm; `GET /health` reports the
  active cache backend and unexpired entry count.
- **Combined essentials search:** one Tavily search covers practical info plus
  emergency numbers for a new destination; a dedicated emergency search runs
  only if the combined result has no emergency signal. The same destination
  research is reused across eval reruns via the search cache.
- **Off-peak DeepSeek:** off-peak is half price. Peak is 01:00-04:00 and
  06:00-10:00 UTC on weekdays, so schedule big eval runs outside those windows
  (or on weekends).
- **Token visibility:** Roamly returns a per-request `usage` breakdown (prompt,
  completion, cached tokens, and per-node totals). Verdict stores it in
  `trace.metadata["usage"]` and estimates `cost_usd`, so Roamly runs now show
  real cost columns. A typical new-destination plan is roughly 30-36k prompt +
  4k completion tokens (~$0.012 at peak deepseek-flash rates, half off-peak).
- **CI:** the Eval gate skips docs-only changes via `paths-ignore`, and its live
  gates use the stored 10-task baselines.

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
  build_demo.py       # rebuild the static report artifacts under docs/
ci/
  baseline/           # stored CI baselines for the 10-task stratified gates
  README.md
docs/                 # archived static report artifacts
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

This baseline and the two before/after comparisons below are the historical
17-task release runs. The current 43-task suite baseline is in
[Expanded 43-task suite baseline](#expanded-43-task-suite-baseline).

Baseline live run against the deployed Roamly backend on 2026-12-26, before the
missing-origin guard fix (17 tasks; judge model `deepseek-chat`, threshold 3.5).
This reflects Roamly's two-lane planner (trip branch + essentials running in
parallel) with extended thinking off.

| Run | Tasks | Metric | Result |
|---|---:|---|---:|
| Roamly live | 17 | response type correct | 94.1% (16/17) |
| Roamly live | 2 multi-turn | response type sequences correct | 100% (2/2) |
| Roamly live | 12 requested plans | structural checks (days, destinations, sections) | 100% (12/12) |
| Roamly live | 13 plans judged | judge `plan_quality` pass rate | 84.6% (11/13) |
| Roamly live | 13 plans judged | judge mean quality | 3.88 / 5 |
| Roamly live | 12 plan requests | mean latency | 24.1 s (6-node timeline per plan) |

What the run surfaced:

- **Missing-origin guardrail slipped (caught and fixed):** `clarify-missing-origin`
  was planned as a local Tokyo → Kyoto trip (`origin: null`, no flights) instead
  of asking where the traveler is flying from. Roamly's router now enforces the
  missing-origin clarification in code; destination, origin, dates, and duration
  are preserved for the follow-up turn. Missing duration and the multi-turn
  clarify-then-plan flow were handled as designed.
- **Multi-turn edits work:** "Add a day trip to Pompeii on Day 3" returned a
  3-day plan that mentions Pompeii. Turn 2 re-ran only the router and itinerary
  (about 7 s) while flights, hotels, weather, and essentials were reused.
- **Grounding is the judge's weakest dimension (3.4/5):** the judge failed the
  6-day Iceland Ring Road plan (3.0/5: impossible driving legs and a -6 to 5 °C
  July forecast) and the Tokyo/Kyoto plan (3.2/5: wrong late-spring weather,
  outdated JR Pass advice, an over-packed Day 7). Completeness (4.5/5) and
  clarity (4.0/5) scored highest.

### Before / after the router fix

Roamly fix: [`42c409d`](https://github.com/powerxranger/roamly-ai/commit/42c409d)
adds a code-level missing-origin clarification guard to the router. Re-running
the same 17 tasks against the redeployed backend:

| Compare (17 tasks) | Result |
|---|---|
| Regressions | **0** |
| Improvements | **1** (`clarify-missing-origin`: 0% → 100%) |
| Unchanged | 16 |
| `response_type_ok` | 94.1% → 100.0% (+5.9 pp) |
| Mean latency | 20.2 s → 19.2 s |

The follow-up turn was also verified live: replying "We're flying from San
Francisco." to the clarification produced a 7-day San Francisco → Tokyo/Kyoto
plan (duration and destination carried over from turn 1). See
[`docs/compare/roamly-fix.html`](docs/compare/roamly-fix.html) for the
side-by-side comparison.

### Quality fixes: weather, grounding, pacing, budgets, and road trips

The judge's rationales exposed four plan-quality gaps, then a road-trip stress
test exposed a fifth. Roamly fixes `a7284d0`, `f6edf2f`, `fab62b5`, `414acea`,
`7f2fb4c`, `67ba0e8`, `c8b1ae2`, and `73fad6f` (plus PRs #46/#47 merged
alongside):

- **Weather provenance:** OpenWeather's live forecast only covers about five
  days. It is now used only when the trip dates fall inside that window;
  otherwise the weather agent grounds seasonal climate with live web search and
  tells the planner not to present it as a daily forecast. The router emits a
  structured `timeline_precision` (`exact` / `month` / `season` /
  `unspecified`) so date classification is model-driven rather than a wordlist;
  a word-boundary heuristic remains only as a fallback for older state. Vague
  duration words such as "weekend" no longer become an assumed season, and the
  weather prompt forbids inventing temperatures or contradicting the data.
- **Multi-city and route stays:** hotels are grouped by base city with explicit
  city and nights fields (PR #46), and road-trip stays are spread along the
  route instead of concentrated in the arrival city.
- **Realistic pacing:** daily load caps (2-3 anchor activities; no more than
  about 3-4 hours of intercity driving on activity days), transfer days when a
  leg exceeds 3 hours, a light arrival day even on short flights, a light
  departure day with an airport buffer, seasonal highlights aligned to the
  stated dates, and explicit final-day edits (such as "add Pompeii on Day 3")
  honoured with realistic timing and cost.
- **Honest road-trip scope:** a 6-day Iceland Ring Road request is no longer
  crammed into impossible driving days or mislabelled. The plan is titled for
  what it actually covers ("Iceland: South Coast & Golden Circle"), opens the
  overview with the trade-off (the full Ring Road comfortably needs 7-8 days),
  and repeats it in recommendations.
- **Budget reconciliation:** the budget states whether it is a party total or
  per person, itemises transit, nights x nightly rate (midpoint of the listed
  range; an N-day trip has N-1 nights), food, local transport, and buffer, uses
  one currency with converted rates, and must sum exactly.
- **Search resilience:** during testing the Tavily plan quota ran out and the
  MCP tool returned its error as a normal text payload; the weather agent then
  produced an empty weather block. The search wrapper now raises on error
  payloads so every agent uses its fallback, and weather falls back to
  clearly-labelled general seasonal guidance with an automatic empty-output
  retry.

| Judge metric (same 17 tasks) | Before | After |
|---|---:|---:|
| `plan_quality` pass rate (>= 3.5 / 5) | 84.6% (11/13) | **100.0% (12/12)** |
| Mean quality | 3.88 / 5 | 4.05 / 5 |
| Grounding | 3.4 / 5 | **3.9 / 5** |
| Personalization | 3.8 / 5 | 4.0 / 5 |
| Completeness | 4.5 / 5 | 4.4 / 5 |
| Itinerary quality | 3.8 / 5 | 3.9 / 5 |
| Deterministic checks passing | 16 / 17 | **17 / 17** |
| Mean plan latency | 24.1 s | 19.3 s |

`verdict compare` on the judged baseline vs the release run: **0 regressions,
3 improvements** (`clarify-missing-origin`, `iceland-ring-road-6d` 3.0 → 4.0,
and `tokyo-clarify-then-plan` 3.2 → 4.2), 14 unchanged. See
[`docs/compare/roamly-quality.html`](docs/compare/roamly-quality.html) for the
side-by-side comparison.

> **Judge rubric note:** All judge metrics in the historical Roamly sections
> above use rubric v1 so each before/after comparison stays on one rubric. The
> human calibration study later found v1 lenient: re-judging the same 12 saved
> release plans with rubric v2 gives a mean of 3.47/5 (5/12 at the 3.5 threshold)
> and much better agreement with strict human labels (within-one 75%, Spearman
> 0.53, vs 50% and -0.28 under v1). This is a judge recalibration on unchanged
> agent outputs, not a change in Roamly's plan quality. See
> [`docs/reports/roamly-calibration.html`](docs/reports/roamly-calibration.html).

### Expanded 43-task suite baseline

The current suite has 43 live tasks: 27 single-turn plans, 8 multi-turn
conversations, 6 routing/advice conversations, and 2 infeasible-request
boundaries. It adds open-jaw and multi-city routes, road trips, strict
party-total budgets, hotel and transit edits, day-level itinerary edits,
clarification-by-duration, prompt injection, multi-turn short-trip
infeasibility, and 10 India-focused tasks (Delhi-Varanasi by train, Mumbai-Goa
in INR, Bangalore-Coorg, the Golden Triangle, Ladakh, Delhi-Bali in INR, Kerala
in monsoon, Jaipur, Kerala backwaters, and Delhi-Sydney across turns). Runs
on the deployed backend on 2026-12-28 with rubric v2 (`deepseek-chat`,
threshold 3.5):

```bash
uv run verdict run --suite roamly --concurrency 2 --judge --output runs/roamly-43-baseline
```

| Metric | Result |
|---|---:|
| Deterministic checks (every check on every task) | 43/43 tasks pass |
| Router intent checks (`intent_type_ok`, `turn_intents_ok`) | 9/9 pass |
| Judged plan outputs | 33 |
| Judge `plan_quality` pass rate | 63.6% (21/33) |
| Judge mean quality | 3.59 / 5 |
| India-focused subset (10 tasks) | 10/10 deterministic; 8/9 judged plans pass (mean 3.71) |
| Mean plan latency | 27.1 s |

Plan quality is now the weakest area: grounding (3.06) and personalization
(3.39) trail completeness (3.91) and clarity (4.00). Recurring failures across
recent runs include:

- `ladakh-roadtrip-8d`: Manali-Leh in one day with no real acclimatization,
  luxury hotels on a mid-range budget, and stay arithmetic that does not add up.
- `canada-rockies-roadtrip-7d`: the plan silently replaces the requested
  Seattle self-drive with a flight to Calgary and leaves return logistics
  unresolved.
- `rome-change-hotel`: hotels switch to Trastevere, but the itinerary and
  overview still check into a hotel in Monti and ignore the new base.

Judge scores near the 3.5 threshold are noisy: in this run several previously
passing plans (such as `paris-spring-5d` and `rome-date-range-6d`, both 3.4)
fell just below the threshold, while some 3.4-3.5 plans from the prior run
passed. Treat single borderline verdicts as noisy and re-run before acting on
them. Full report:
[`docs/reports/roamly-43-baseline.html`](docs/reports/roamly-43-baseline.html).

#### Post-fix quality run (Roamly #67)

Roamly #67 re-anchors hotel edits in the itinerary, validates stays against the
router's semantic `stay_style` field (with one corrective retry), builds budgets
from structured budget items with deterministic hotel-rate reconciliation, and
adds road-trip / high-altitude pacing rules. Re-running the same 43 tasks on the
deployed backend on 2026-12-28:

| Metric | Baseline (pre-#67) | Post-#67 |
|---|---:|---:|
| Deterministic checks (every check) | 43/43 | 43/43 |
| Router intent checks | 9/9 | 9/9 |
| Judged plan outputs | 33 | 33 |
| Judge `plan_quality` pass rate | 63.6% (21/33) | 57.6% (19/33) |
| Judge mean quality | 3.59 / 5 | 3.56 / 5 |
| India-focused judged plans | 8/9 pass (mean 3.71) | 4/9 pass (mean 3.49) |
| Mean plan latency | 27.1 s | 29.7 s |

Structural checks on the saved run confirm the fixes landed: no Luxury-tier
stays appear outside luxury requests (previously several), every plan budget is
reconciled from structured items, and `rome-change-hotel` is now anchored in
Trastevere (3.2 → 3.8 pass). Other targeted wins: `scotland-highlands-6d`
3.2 → 3.8, `dubai-stopover-4d` 3.4 → 3.6, `iceland-ring-road-6d` 3.0 → 3.2.

The aggregate judge pass rate moved down within judge noise: most failures are
now 3.2-3.4 borderline, and several judge rationales misstate arithmetic or
nights (for example treating a 6-day trip as needing 6 hotel nights) even when
the structured budget sums correctly. Treat a single judge run as noisy.
Remaining real gaps are route-scope and budget-cap fit: `canada-rockies-roadtrip-7d`
(return leg / scope), `ladakh-roadtrip-8d` (acclimatization days and road-night
stays), `paris-spring-5d` and `delhi-bali-7d-inr` (total exceeds the traveler's
cap). Full report:
[`docs/reports/roamly-43-quality-fixed.html`](docs/reports/roamly-43-quality-fixed.html).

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
6. ~~LLM-as-judge rubric + calibration tooling.~~ 12-plan human calibration study and rubric v2 tightening done. Next: a larger held-out label set and a second reviewer.
7. τ-bench retail adapter + multi-turn tool-use traces.
8. Minimal read-only dashboard.

## License

Verdict is released under the [MIT License](LICENSE).

The Natural Plan benchmark data used by the `natural_plan` suite — including the
test fixtures under `tests/fixtures/` and the stored CI baselines under
`ci/baseline/` — is licensed CC-BY 4.0 by Google DeepMind. See
[google-deepmind/natural-plan](https://github.com/google-deepmind/natural-plan)
for details.
