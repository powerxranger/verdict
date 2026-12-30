# Verdict — Interview Demo Script

**Live Workbench:** https://verdict-workbench.vercel.app
**Home:** https://verdict-workbench.vercel.app/
**Roamly Tasks:** https://verdict-workbench.vercel.app/agents/roamly-ai/tasks
**Recipe Agent Tasks:** https://verdict-workbench.vercel.app/agents/recipe-agent/tasks
**API:** https://verdict-workbench-api.onrender.com (`/health`, `/api/config`)
**Database:** Neon Postgres (`hidden-waterfall-97189766`, `aws-us-west-2`) — durable across restarts

> **One-line pitch:** *"Verdict is an agent-agnostic evaluation platform. The home page is just: connect an agent by giving us an HTTP endpoint, with the protocol right beside the form. Every agent gets its own workspace URL with its own tasks, runs, and batches — no agent-specific code in Verdict."*

---

## What to show (10-minute flow)

### 1. Home page (`/`) — simple connect page
- Hero: **Evaluate any agent. Just point us at an endpoint.**
- Left: **Connect an Agent** form (name, endpoint URL, response mode JSON/SSE, auth header/scheme, API key)
- Right: **Agent Contract** instructions — `POST` payload, JSON response shape, SSE events (`node_start` / `node_complete` / `complete` / `error`)
- Below: **Connected Agents** workspace cards with suites/tasks/runs counts
- Talking point: *"Adding a new agent is just this form — no Verdict code changes."*

### 2. Separate workspace per agent (URLs!)
Each agent has its own route and scoped tabs:
- `/agents/roamly-ai/tasks` — **Roamly tasks page** (47 tasks across its suites + custom tasks)
- `/agents/recipe-agent/tasks` — Recipe Agent's 8 tasks
- `/agents/<id>/run` — Run & Inspect
- `/agents/<id>/history` — Runs
- `/agents/<id>/compare` — Compare
- `/agents/<id>/batch` — Batch runs

Nothing is mixed: suites, custom tasks, runs, and batches all belong to one agent; backend rejects cross-agent run/batch requests.

### 3. Roamly Tasks page (`/agents/roamly-ai/tasks`)
- Agent header: endpoint URL, SSE badge, auth configured, suite/task/run counts; `Test Connection`, `Edit Agent`, `Delete Agent`
- Suites section: `roamly-travel` card (47 tasks, judge rubric), **Run Smoke (4)** / **Run All (47)** buttons, Delete
- **Batch Defaults** bar: LLM Judge checkbox + threshold
- **Roamly AI Tasks** library: search, suite filter, category filter; task cards show `Smoke` / `Showcase` badges; click any task → opens Run & Inspect for that task
- Import another suite JSON or add a custom task (scoped to Roamly)

### 4. Fast live demo — Recipe Agent workspace
- Open `/agents/recipe-agent/tasks` → click `vegan-gluten-free-tacos` or open `/agents/recipe-agent/run?task=recipe-agent%3Avegan-gluten-free-tacos`
- Run Task → show:
  - trace steps `parse_request → select_recipe → format_answer`
  - deterministic checks passing (dietary, servings, time, ingredients, steps)
  - judge rubric (`recipe_quality`, helpfulness/accuracy) with rationales
  - Response tab: generic output viewer (Answer + Structured Output + Raw JSON)
- Optional: Tasks → **Run Smoke (4)** → Batch tab shows 4/4 passed, judge avg ~4.25

### 5. Deep live demo — Roamly AI workspace
- Open `/agents/roamly-ai/run` → pick `paris-spring-5d` or `clarify-missing-origin` → Run Task
- Show SSE trace (`router → flights/hotels/weather/itinerary` or `router → quick_reply`), deterministic checks, plan judge rubric with 5 criteria, metadata (`intents`, `response_types`, `llm_calls`)
- Runs tab → search/filter history, inspect or delete a run
- Compare tab → compare two Roamly runs for metric/split/task deltas
- Batch tab → completed batches, including the **full 47-task run** (28/47 passed, 59.6%, judge avg 3.49) and smoke tier

### 6. Architecture close
- **Transport:** `verdict.agents.http.HttpAgent` — generic JSON + SSE, SSRF guard, auth headers, timeouts
- **Scoring:** `verdict.suites.generic.GenericSuite` declarative checks; `verdict.suites.loader.DeclarativeSuite` suite JSON loader (shared by Workbench + CLI)
- **Judge:** `verdict.judge.RubricJudge` driven by suite config (`when` gating, custom metrics)
- **Workbench:** React/Vite + React Router + FastAPI; rate limits, concurrency gates, batch runner
- **Storage:** SQLAlchemy `records` table (Neon Postgres), SQLite local fallback, legacy JSON migration, agent API keys encrypted at rest
- **Proof of portability:** same home page + workspace evaluates Roamly (LLM, streaming, billable) and Recipe Agent (deterministic, separate repo/service) with zero Verdict code changes

---

## Q&A talking points

**"How do you add a new agent?"**
Enter its endpoint URL on the home page, choose JSON or SSE, optionally add auth — Verdict creates a dedicated workspace for it. Recipe Agent is a ~200-line FastAPI service proving this.

**"How do you write evals?"**
Inside an agent's Tasks tab, import suite JSON with tasks, declarative checks, tiers, and an optional judge rubric. Checks are deterministic; the judge only runs where `when` gates match.

**"How do you keep things separated per agent?"**
Agents, suites, custom tasks, runs, and batches are linked by `agent_id`; scoped API queries and ownership checks reject cross-agent runs and batches.

**"How do you keep benchmark leakage out?"**
`metadata.public_sample: true` marks public showcase tasks; held-out tasks report separately in reports/compare/batch splits.

**"What stops abuse of the public demo?"**
Per-IP + global run limits, concurrency gates, separate batch limits; API keys never reach the browser and are encrypted at rest.

**"What happens on restart?"**
State lives in Neon Postgres — agents, suites, tasks, runs, and batches survive restarts.

**"What did the eval find?"**
Full 47-task Roamly batch: 28/47 passed; 12 tasks failed only on rubric judge quality while deterministic checks passed 7/7; real multi-turn itinerary errors on 3 tasks; intent mismatches on infeasible-route tasks. Recipe Agent smoke batch: 4/4 passed, judge avg 4.25.

---

## Live endpoints

| Component | URL |
|---|---|
| Workbench Home | https://verdict-workbench.vercel.app |
| Roamly Tasks workspace | https://verdict-workbench.vercel.app/agents/roamly-ai/tasks |
| Recipe Agent workspace | https://verdict-workbench.vercel.app/agents/recipe-agent/tasks |
| Workbench API | https://verdict-workbench-api.onrender.com |
| Roamly eval endpoint (Roamly repo) | https://roamly-backend-40vo.onrender.com/api/eval |
| Recipe Agent service | https://recipe-agent-ps8r.onrender.com/api/eval |
| Verdict repo | https://github.com/powerxranger/verdict |
| Recipe Agent repo | https://github.com/powerxranger/recipe-agent |
| Roamly eval endpoint + suite | https://github.com/powerxranger/roamly-ai/tree/main/eval |
