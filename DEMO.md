# Verdict — Interview Demo Script

**Live Workbench:** https://verdict-workbench.vercel.app
**Public Agents:** https://verdict-workbench.vercel.app/agents
**Roamly Overview:** https://verdict-workbench.vercel.app/agents/roamly-ai
**Roamly Tasks:** https://verdict-workbench.vercel.app/agents/roamly-ai/tasks
**Recipe Agent Overview:** https://verdict-workbench.vercel.app/agents/recipe-agent
**Support Agent Overview:** https://verdict-workbench.vercel.app/agents/support-agent
**Study Agent Overview:** https://verdict-workbench.vercel.app/agents/study-agent
**API:** https://verdict-workbench-api.onrender.com (`/health`, `/api/config`)

> **One-line pitch:** *"Verdict is a public, agent-agnostic evaluation platform. The navbar takes you to every agent's public workspace. Adding an agent is just pointing us at an HTTP endpoint — there is zero agent-specific code in Verdict."*

---

## The product concept

- **Public by default:** every agent workspace and its eval results — tasks, runs, pass rate, judge scores, batches, comparisons — are public. `/agents` is the public registry; individual agents are linked directly in the top navbar.
- **Self-serve ownership:** anyone can publish an agent from the home page; publishing returns a one-time **owner token** (saved in that browser and shown once) that lets the owner edit/delete their agent, import suites, add tasks, delete runs, and run batches for that agent only.
- **Admin-protected writes:** admin (`WORKBENCH_ADMIN_KEY`, unlockable from the navbar) can manage every agent and bypass ownership. Public reads and single task runs stay open within rate limits.

## Demo flow (10 minutes)

### 1. Home + navbar (`/`)
- **Navbar:** `Verdict` brand, `Home`, `Agents`, dynamic direct links to each public agent (`Roamly AI`, `Recipe Agent`, `Support Agent`, `Study Agent`), GitHub, status dot, and `+ Connect` / `Unlock Admin`.
- **Home hero:** *"Evaluate any agent. Just point us at an endpoint."* + live trace card.
- **Publish an Agent:** Name, Response Mode, Endpoint URL; optional description, website URL, API key, auth header/scheme under *Details, authentication & options*. Submitting publicly returns a one-time owner token banner on the new agent's page.
- **Agent Contract:** 3-step summary with collapsible request / JSON / SSE examples.
- Talking point: *"The home page is just connect + contract. Everything else lives in the agent's public workspace."*

### 2. Public directory (`/agents`)
- Clean list of public agents showing name, description, website link, endpoint, suites/tasks/runs, pass rate, judge average, last run.
- Talking point: *"Anyone can compare agents on the same public leaderboard-style view."*

### 3. Roamly public workspace
- Open `/agents/roamly-ai` (Overview):
  - Description, **Visit Website ↗** linking to the live Roamly app, public stats (suites, tasks, runs, pass rate, judge avg), latest runs and latest batches.
- **Tasks** tab (`/agents/roamly-ai/tasks`): `roamly-travel` suite (47 tasks, judge rubric), Run Smoke/Run All, task library with search/filter, custom tasks. Click any task → Run & Inspect.
- **Run & Inspect:** run a Roamly task live → SSE trace (`router → flights/hotels/weather/itinerary`), deterministic checks, judge rubric, generic Response viewer.
- **Runs / Compare / Batch:** agent-scoped history, run comparison, full 47-task batch (28/47 passed, 59.6%, judge avg 3.49) and smoke tier.

### 4. Recipe Agent workspace (fast, deterministic, free)
- Open `/agents/recipe-agent` → **Visit Website ↗** or run `vegan-gluten-free-tacos` in Run & Inspect.
- Trace steps `parse_request → select_recipe → format_answer`, deterministic checks, `recipe_quality` judge rubric; smoke batch 4/4 passed, judge avg 4.25.

### 4b. More public reference agents (fast, deterministic, free)
- **Support Agent** (`/agents/support-agent`): Harbor Supply Co. support desk ? order lookups, 30-day returns, refunds over $200 needing manager approval, 1-year warranty, human escalation, multi-turn order lookup. 12-task suite (4-task smoke tier); public smoke batch **4/4 passed, judge avg 5.0**.
- **Study Agent** (`/agents/study-agent`): turns notes into summaries, cloze flashcards, multiple-choice quizzes, and 5-day study plans. 8-task suite (4-task smoke tier); public smoke batch **4/4 passed, judge avg 4.38**.
- Talking point: *"Both were built in separate repos and deployed as independent services; registering them in Verdict took one admin API call each ? zero Verdict code changes, and they appeared in the navbar and directory automatically."*

### 5. Owner tokens + admin unlock
- **Self-serve publish:** home page → **Publish Agent** → one-time owner token banner on the new agent's page. In that browser, Edit/Delete, suite import, custom tasks, run deletion, and batch controls are enabled **for that agent only**; the token is hashed server-side and works from other browsers if pasted/imported.
- **Admin unlock:** click **Unlock Admin** in navbar → enter `WORKBENCH_ADMIN_KEY` → manage any agent or import suites; **Lock** drops admin access (agents you own stay manageable).

### 6. Architecture close
- **Transport:** generic `HttpAgent` (JSON + SSE), SSRF guard, configurable auth.
- **Scoring:** declarative checks engine + suite-configured `RubricJudge`.
- **Workbench:** React/Vite/Router + FastAPI; public registry, per-agent public workspaces, owner-token + admin-gated mutations.
- **Storage:** SQLAlchemy on Neon Postgres; agent API keys encrypted at rest; durable runs/batches.
- **Portability:** same UI/navbar/registry serves Roamly (LLM, streaming, billable) and three deterministic reference agents (Recipe, Support, Study ? separate repos/services) with zero Verdict code changes.
