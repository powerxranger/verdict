# Verdict — Interview Demo Script

**Live Workbench:** https://verdict-workbench.vercel.app
**API:** https://verdict-workbench-api.onrender.com (`/health`, `/api/config`)
**Database:** Neon Postgres (`hidden-waterfall-97189766`, `aws-us-west-2`) — durable across restarts

> **One-line pitch:** *"Verdict is an agent-agnostic evaluation harness. There is zero agent-specific code in this repo — I connect agents over a generic JSON/SSE contract and import suites, checks, and judge rubrics as JSON through the UI. The live demo evaluates Roamly AI and a small Recipe Agent through the exact same UI."*

---

## What to show (10-minute flow)

### 1. Open the Workbench (landing state)
- Top bar: **judge ready** + **storage postgres (durable)**
- Sidebar: tasks from two imported suites (`roamly-travel` 47 tasks, `recipe-agent` 8 tasks) + custom tasks
- Tabs: Run & inspect · History · Compare · Agents · Suites · Batch

### 2. Agents tab — the contract
- Show the two connected agents:
  - **Roamly AI** — SSE stream, `X-Eval-Key` auth, API key stored server-side (encrypted at rest with `WORKBENCH_ENCRYPTION_KEY`)
  - **Recipe Agent** — SSE stream, no auth, deterministic
- Point out the contract shown inline: same `POST` payload (`task_id`, `input`, `expected`, `metadata`), JSON or SSE response (`node_start` / `node_complete` / `complete` / `error`).
- Optional: click **Edit** on an agent to show rename / URL / key rotation without recreating it; click **Test connection**.

### 3. Suites tab — suite JSON import
- Show suite cards: task counts, tiers (`smoke`), judge rubric badge.
- Explain a suite file bundles:
  - tasks (prompt or `turns`)
  - declarative `expected.checks` (`equals`, `contains_all`, `non_empty`, `array_length_*`, `min_length`, `truthy`, `last_equals`)
  - `judge` rubric config (`criteria`, `system_prompt`, optional `when` gating, custom headline metric)
  - `tiers` and `metadata.public_sample` for showcase vs held-out splits
- Import a suite by paste/file upload (re-import replaces same name).

### 4. Fast live demo — Recipe Agent (free, deterministic)
- Select a recipe task (e.g. `vegan-gluten-free-tacos` or multi-turn `multi-turn-refinement`).
- Run task live → show:
  - trace steps `parse_request → select_recipe → format_answer` with timings
  - deterministic checks passing (dietary, servings, time, ingredients, steps)
  - judge rubric (`recipe_quality`, criteria helpfulness/accuracy) with rationales
  - Export JSON button / Delete run in History
- Optional: Suites → **Run smoke (4)** on Recipe Agent → Batch tab shows live progress, 4/4 passed, judge avg ~4.25.

### 5. Deep live demo — Roamly AI (real agent, real trace)
- Select a Roamly task (e.g. `paris-spring-5d` or `clarify-missing-origin`), Run task live:
  - SSE trace with LangGraph node steps (`router → flights/hotels/weather/itinerary/essentials` or `router → quick_reply`)
  - deterministic checks + plan judge rubric (5 criteria, rationales, threshold)
  - metadata: router `intents`, `response_types`, `llm_calls`, `usage`
- History → inspect a past run; **Compare** two runs for metric/split/task regressions.
- Batch tab → show completed batches:
  - Roamly smoke tier (4 tasks): show judge pass/fail detection (e.g. one plan below threshold) and aggregate judge average
  - full 47-task batch (if run) for held-out/showcase split and pass rate

### 6. Architecture close
- **Transport:** `verdict.agents.http.HttpAgent` — generic JSON + SSE, SSRF guard, auth headers, timeouts
- **Scoring:** `verdict.suites.generic.GenericSuite` declarative check engine; `verdict.suites.loader.DeclarativeSuite` suite JSON loader shared by Workbench + CLI
- **Judge:** `verdict.judge.RubricJudge` driven entirely by suite config (`when` gating, custom metrics)
- **Workbench:** React/Vite UI + FastAPI API; rate limits, concurrency gates, batch runner
- **Storage:** SQLAlchemy `records` table on Neon Postgres; SQLite local fallback; legacy JSON migration; agent API keys encrypted at rest
- **CLI:** `verdict run --suite-file ... --agent-url ... --stream` runs the same engine in CI
- **Proof of portability:** same UI evaluates Roamly (LLM, streaming, billable) and Recipe Agent (deterministic, separate repo/service) without touching Verdict code.

---

## Q&A talking points

**"How do you add a new agent?"**
Add a thin endpoint implementing the contract (`POST` JSON or SSE), then connect it in the Agents tab — no Verdict code changes. Recipe Agent is a ~200-line FastAPI service proving this.

**"How do you write evals?"**
Suite JSON defines tasks, declarative checks, tiers, and optional judge rubric. Checks are deterministic and fast; the judge only runs where `when` gates match.

**"How do you keep benchmark leakage out?"**
`metadata.public_sample: true` marks public showcase tasks; held-out tasks are reported separately in reports/compare/batch splits.

**"What stops abuse of the public demo?"**
Per-IP + global run limits, concurrency gates, and separate batch limits; API keys never reach the browser.

**"What happens on restart?"**
State is in Neon Postgres — agents, suites, runs, batches survive restarts (verified live). Only actively running batches are marked `interrupted` on restart to avoid silent partial runs.

**"What does the eval find?"**
Example: in the Roamly smoke tier, deterministic checks pass 7/7 but the rubric judge flags a plan (budget arithmetic/pacing) below the 3.5 threshold — showing why both deterministic and LLM-judge signals matter.

---

## Live endpoints

| Component | URL |
|---|---|
| Workbench UI | https://verdict-workbench.vercel.app |
| Workbench API | https://verdict-workbench-api.onrender.com |
| Roamly eval endpoint (in Roamly repo) | https://roamly-backend-40vo.onrender.com/api/eval |
| Recipe Agent service | https://recipe-agent-ps8r.onrender.com/api/eval |
| Verdict repo | https://github.com/powerxranger/verdict |
| Recipe Agent repo | https://github.com/powerxranger/recipe-agent |
| Roamly eval endpoint + suite | https://github.com/powerxranger/roamly-ai/tree/main/eval |
