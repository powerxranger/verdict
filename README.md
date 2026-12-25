# Verdict

A lightweight, local-first evaluation harness for LLM agents.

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
- [x] `--dry-run` mode for inspecting tasks without spending tokens
- [x] Self-contained HTML reports (`report.html`, `compare.html`)
- [x] GitHub Action regression gate
- [ ] τ-bench retail adapter (pass^k, multi-turn, tool use)
- [ ] Roamly AI adapter (travel-planning suite)
- [ ] LLM-as-judge and human calibration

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
- Metric tables, breakdowns by `num_people` / `num_days`, and per-task consistency.
- Expandable failure traces: metrics, output, expected answer, prompt, and metadata.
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

## Core concepts

```text
Task ──> Agent ──> Trace ──> Suite.score() ──> MetricResult ──> RunResult
```

- **Task:** an input plus expected behavior and metadata.
- **Agent:** anything that turns a task into a trace.
- **Trace:** the agent's output plus optional steps, tool calls, latency, and cost.
- **Suite:** loads tasks and scores traces.
- **MetricResult:** a named pass/fail or score with an explanation.

The `Trace` schema intentionally supports both static benchmarks (empty `steps`) and agentic runs (steps + tool calls).

## Repository layout

```text
src/verdict/
  schemas.py          # Task, Trace, MetricResult, RunResult
  runner.py           # run a suite, optional concurrency
  metrics.py          # exact match, contains, numeric helpers
  report.py           # JSONL + Markdown summaries
  html_report.py      # self-contained HTML run and compare reports
  compare.py          # run-to-run diffs and regressions
  cli.py              # verdict run / report / compare
  agents/
    echo.py           # deterministic test agent
    llm.py            # OpenAI-compatible baseline agent
  suites/
    echo.py           # deterministic smoke suite
    natural_plan.py   # official dataset adapter
  benchmarks/
    natural_plan.py   # official-style validators
scripts/
  download_natural_plan.py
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

## Design principles

1. **Make the metric trustworthy before making it pretty.** No dashboard until the scoring is reproducible.
2. **Keep the core generic.** Benchmark-specific logic belongs in adapters.
3. **Prefer deterministic checks.** Use an LLM judge only where exact match cannot work.
4. **Report uncertainty.** Run repeated trials for nondeterministic agents and report pass^k.
5. **Stay local-first.** Add infrastructure only when the eval loop demands it.

## Roadmap

1. ~~Natural Plan adapter + baseline LLM agent + official-style report.~~
2. ~~`verdict compare` with regression exit codes.~~
3. ~~Self-contained HTML report.~~ Minimal read-only dashboard.
4. ~~GitHub Action regression gate.~~
5. Roamly AI adapter + travel-specific eval suite.
6. τ-bench retail adapter + trajectory traces.
7. LLM-as-judge and human calibration.

## License

TBD. Natural Plan data is licensed CC-BY 4.0 by DeepMind; see the upstream repository.
