# Verdict — Interview Demo Script

**Live Workbench:** https://verdict-workbench.vercel.app
**Public Agents:** https://verdict-workbench.vercel.app/agents
**Methodology:** https://verdict-workbench.vercel.app/methodology
**Roamly Overview:** https://verdict-workbench.vercel.app/agents/roamly-ai
**Roamly Tasks:** https://verdict-workbench.vercel.app/agents/roamly-ai/tasks
**Recipe Agent Overview:** https://verdict-workbench.vercel.app/agents/recipe-agent
**Support Agent Overview:** https://verdict-workbench.vercel.app/agents/support-agent
**Study Agent Overview:** https://verdict-workbench.vercel.app/agents/study-agent
**API:** https://verdict-workbench-api.onrender.com (`/health`, `/api/config`)

> **One-line pitch:** *"Verdict is a public, agent-agnostic evaluation platform. The navbar takes you to every agent's public workspace, and a methodology page explains exactly how scoring works. Adding an agent is just pointing us at an HTTP endpoint — there is zero agent-specific code in Verdict."*

---

## The product concept

- **Public by default:** every agent workspace and its eval results — tasks, runs, pass rate, judge scores, batches, comparisons — are public. `/agents` is the public registry; individual agents are linked directly in the top navbar; `/methodology` documents the contract, checks, judge, and metrics.
- **Owner-only management (no admin account):** publishing an agent returns a one-time **owner token** (saved in that browser and shown once). The owner token is the only key that can edit/delete that agent, import suites, add tasks, delete runs, run batches, or enable the judge for it. Owners can re-enter the token on another device via **Owner Token** on the agent page. There is no global admin/superuser.
- **Public reads + judge-free runs:** anyone can browse everything and run single tasks without judge scoring within rate limits. Judge-scored single runs, batches, and all mutations require the agent's owner token. Hourly rate limits apply to everyone; only the one-active-run / one-active-batch concurrency gates sit on top.

## Demo flow (10 minutes)

### 1. Home + navbar (`/`)
- **Navbar:** `Verdict` ink-seal brand, `Home`, `Agents`, dynamic direct links to each public agent (`Roamly AI`, `Recipe Agent`, `Support Agent`, `Study Agent`), `Methodology`, GitHub, status dot, and **Publish Agent**.
- **Home hero:** *"Evaluate any agent. Just point us at an endpoint."* + live trace card.
- **Publish an Agent:** Name, Response Mode, Endpoint URL; optional description, website URL, API key, auth header/scheme under *Details, authentication & options*. Submitting returns a one-time owner token banner on the new agent's page.
- **Agent Contract:** 3-step summary with collapsible request / JSON / SSE examples.
- Talking point: *"The home page is just publish + contract. Everything else lives in the agent's public workspace."*

### 2. Public directory (`/agents`)
- Clean list of public agents showing name, description, website link, endpoint, suites/tasks/runs, pass rate, judge average, last run. Search by name/description/endpoint, sort by name, Pass Rate, Judge Avg, runs, or last run, and filter by SSE/JSON transport and API-key/open access.
- Link to **How scoring works →** (`/methodology`).
- Talking point: *"Anyone can compare agents on the same public leaderboard-style view."*

### 3. Methodology (`/methodology`)
- Contract: one POST, JSON or SSE, only `output` required.
- Declarative checks: `equals`, `truthy`, `min_length`, `array_length_*`, `contains_all`, `non_empty` over dotted paths and `$text`.
- Rubric judge: criteria scored 1–5, `when` gating, threshold default 3.5, overall score = mean of criteria; pass = all deterministic checks plus judge ≥ threshold (or judge skipped by gate).
- Registry metrics: Pass Rate = passed runs / completed runs; Judge Avg = mean judge score over judged runs only.
- Public results, hashed owner tokens, encrypted agent keys, no admin account, and gateway-error retries explained in one place.

### 4. Roamly public workspace
- Open `/agents/roamly-ai` (Overview):
  - Description, **Visit Website ↗** linking to the live Roamly app, public stats (suites, tasks, runs, pass rate, judge avg), latest runs and latest batches.
- **Tasks** tab (`/agents/roamly-ai/tasks`): `roamly-travel` suite (47 tasks, judge rubric), Run Smoke/Run All, task library with search/filter, custom tasks. Click any task → Run & Inspect.
- **Run & Inspect:** as a public visitor, judge is disabled with an **(owner)** hint — run a task judge-free for free. Click **Owner Token** on the agent page, paste the owner token for Roamly, and the judge, Edit, Batch, and Delete controls unlock. SSE trace (`router → flights/hotels/weather/itinerary`), deterministic checks, judge rubric, generic Response viewer.
- **Runs / Compare / Batch:** agent-scoped history, run comparison, full 47-task batch (28/47 passed, 59.6%, judge avg 3.49) and smoke tier.

### 5. Deterministic reference agents (fast, free, reliable)
- **Recipe Agent** (`/agents/recipe-agent`): run `vegan-gluten-free-tacos` in Run & Inspect; trace `parse_request → select_recipe → format_answer`; `recipe_quality` judge rubric; smoke batch 4/4 passed, judge avg 4.25; full 8-task suite batch **8/8 passed, judge avg 4.13**.
- **Support Agent** (`/agents/support-agent`): Harbor Supply Co. support desk — order lookups, 30-day returns, refunds over $200 needing manager approval, 1-year warranty, human escalation, multi-turn order lookup. 12-task suite; public full-suite batch **12/12 passed, judge avg 4.92**; smoke tier 4/4, judge avg 5.0.
- **Study Agent** (`/agents/study-agent`): turns notes into summaries, cloze flashcards, multiple-choice quizzes, and day-by-day study plans. 8-task suite; smoke tier 4/4, judge avg 4.38; full-suite batch **7/8 passed, judge avg 4.06**. The one failure is a real rubric signal: the out-of-scope poem request passed all 6 deterministic checks but the judge scored the refusal 3.0/5, so the run failed — a good talking point for why the rubric judge sits alongside deterministic checks. Registry overall: **12/13 runs passed (92%), judge avg 4.17**.
- **Registry snapshot:** Roamly 31/51 (61%, judge 3.49) · Recipe 12/12 (100%, judge 4.17) · Support 17/17 (100%, judge 4.94) · Study 12/13 (92%, judge 4.17).
- Talking point: *"All three deterministic agents were built in separate repos and deployed as independent services with key-protected endpoints; registering each in Verdict used the public submit flow plus the returned owner token — zero Verdict code changes."*

### 6. Owner tokens (the only management key)
- **Self-serve publish:** home page → **Publish Agent** → one-time owner token banner on the new agent's page. In that browser, Edit/Delete, suite import, custom tasks, run deletion, batch controls, and judge scoring are enabled **for that agent only**; only a SHA-256 hash of the token is stored server-side.
- **Owner Token button:** on an agent page you don't manage, click **Owner Token** → paste the `vo_...` token → validated via `GET /api/agents/{id}/verify-owner` and saved locally. The project owner keeps tokens for the seeded registry agents in a private local file (never in git).
- **No admin override:** there is no global admin key or "unlock everything" button. If someone loses their token, they can still publish a new agent; existing agent data remains public and immutable to them.

### 7. Architecture close
- **Transport:** generic `HttpAgent` (JSON + SSE), SSRF guard, configurable auth, bounded retry on gateway/connect errors for cold-starting hosts.
- **Scoring:** declarative checks engine + suite-configured `RubricJudge`.
- **Workbench:** React/Vite/Router + FastAPI; public registry, per-agent public workspaces, methodology page, owner-token-gated mutations and judge, rate limits for everyone.
- **Storage:** SQLAlchemy on Neon Postgres; agent API keys encrypted at rest; durable runs/batches.
- **Portability:** same UI/navbar/registry serves Roamly (LLM, streaming, billable) and three deterministic reference agents (Recipe, Support, Study — separate repos/services) with zero Verdict code changes.
