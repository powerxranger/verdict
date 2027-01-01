# Verdict — Interview Demo Script

**Live Workbench:** https://verdict-workbench.vercel.app
**Public Agents:** https://verdict-workbench.vercel.app/agents
**Methodology:** https://verdict-workbench.vercel.app/methodology
**Roamly Overview:** https://verdict-workbench.vercel.app/agents/roamly-ai
**Roamly Tasks:** https://verdict-workbench.vercel.app/agents/roamly-ai/tasks
**Recipe Agent Overview:** https://verdict-workbench.vercel.app/agents/recipe-agent
**API:** https://verdict-workbench-api.onrender.com (`/health`, `/api/config`)

> **One-line pitch:** *"Verdict is a public, agent-agnostic evaluation platform. The navbar takes you to every agent's public workspace, and a methodology page explains exactly how scoring works. Adding an agent is just pointing us at an HTTP endpoint — there is zero agent-specific code in Verdict."*

---

## The product concept

- **Two agents, one platform:** the live registry shows **Roamly AI** (multi-node travel planner with tools, streaming, billable) and **Recipe Agent** (thin LLM pipeline: structured constraint parsing → structured recipe generation, cheap and fast). Two completely different agents running through the same contract, checks engine, judge, batches and comparisons — that is the agent-agnostic proof. Support Agent and Study Agent are ready-to-add extras if the interviewer asks to add another agent live.
- **Four-tab loop, not a dashboard:** each agent workspace is built around **Overview · Tasks · Runs · Batches**. Clicking a task opens a focused **Run & Inspect** workspace (task sidebar + compact run bar + result-first view). **Runs** holds both history and comparisons behind a **History | Compare** toggle, and comparisons update automatically for the selected pair.
- **Public by default:** every agent workspace and its eval results — tasks, runs, pass rate, judge scores, batches, comparisons — are public. `/agents` is the public registry; individual agents are linked directly in the top navbar; `/methodology` documents the contract, checks, judge, and metrics.
- **Owner-only management (no admin account):** publishing an agent returns a one-time **owner token** (saved in that browser and shown once). The owner token is the only key that can edit/delete that agent, import suites, add tasks, delete runs, run batches, or enable the judge for it. Owners can re-enter the token on another device via **Owner Token** on the agent page. There is no global admin/superuser.
- **Public reads + judge-free runs:** anyone can browse everything and run single tasks without judge scoring within rate limits. Judge-scored single runs, batches, and all mutations require the agent's owner token. Hourly rate limits apply to everyone; only the one-active-run / one-active-batch concurrency gates sit on top.

## Demo flow (8–10 minutes)

### 1. Home + navbar (`/`)
- **Navbar:** `Verdict` ink-seal brand, `Home`, an `Agents ▾` menu, `Methodology`, and **Publish Agent**. The Agents menu holds **All Agents** plus every public agent with its latest full-batch pass rate — new agents appear there automatically. No GitHub link in the UI — it stays product-focused.
- **Centered hero:** *"Evaluate any agent."* + one-line subtitle — no meta strip, no competing docs.
- **Connect an agent (centered card):** Agent Name, Response Mode, Endpoint URL; optional description, website URL, agent ID, API key, auth header/scheme under *Details, authentication & options*. Submitting creates a public workspace and shows the one-time owner token banner.
- **Example run:** compact generic trace card below the form (`live_eval.trace`: SSE steps → deterministic checks → rubric judge).
- **3-step strip:** Connect endpoint → Import suite JSON → Run, judge & compare, with **How it works →** (`/methodology`) and **Browse public agents →** (`/agents`).
- Talking point: *"The home page is one thing: connect an agent. Contract details and scoring live in Methodology; the public registry shows real results."*

### 2. Public directory (`/agents`)
- Two public agents:
  - **Roamly AI** — `SSE`, `Auth`, 1 suite, 26 tasks, 142 total runs (grows with live demo runs), **81% pass rate (21/26 on the latest full batch; delta shown: `Same as prev (21/26)`)**, judge avg **3.71 / 5**, **Visit website ↗** to the live Roamly app.
  - **Recipe Agent** — `SSE`, 1 suite, 12 tasks (8 core requests + 3 adversarial feasibility/unintelligible cases + 1 unfamiliar-cuisine generalization case), 33 total runs, **100% pass rate (12/12 on the latest full batch, +1 task vs the previous 11/12)**, judge avg **4.67 / 5**.
- Search by name/description/endpoint, sort by Pass Rate / Judge Avg / runs / last run, and filter by SSE/JSON transport and access.
- Link to **How scoring works →** (`/methodology`).
- Talking point: *"Same registry, same metrics, two very different agents. The headline is the latest full-suite batch, and the delta versus the previous full batch sits right next to it — so run-to-run variance is visible, not hidden."*

### 3. Methodology (`/methodology`)
- Contract: one POST, JSON or SSE, only `output` required.
- Declarative checks: `equals`, `truthy`, `min_length`, `array_length_*`, `max_value`, `contains_all`, `not_contains`, `non_empty` over dotted paths and `$text`.
- Rubric judge: criteria scored 1–5, `when` gating, threshold default 3.5, overall score = mean of criteria; pass = all deterministic checks plus judge ≥ threshold (or judge skipped by gate).
- Registry metrics: Pass Rate and Judge Avg describe the agent's latest completed full-suite batch (all tasks in its current suite); before any full batch exists they fall back to all persisted runs. Older batches stay in the Batches history without dragging the headline down after the agent improves.
- Public results, hashed owner tokens, encrypted agent keys, no admin account, and gateway-error retries explained in one place.

### 4. Roamly public workspace (`/agents/roamly-ai`)
- **Four tabs:** `Overview · Tasks · Runs · Batches`.
- **Overview:** description, **Visit Website ↗** to the live Roamly app, public stats (1 suite · 26 tasks · 142 total runs · 81% on latest full batch with `Same as previous full batch (21/26)` · judge 3.71), **Run a Task** CTA, latest runs, latest batches.
- **Tasks:** `roamly-travel` suite (26 tasks, judge rubric), task library with search/filter. Clicking any task opens the focused **Run & Inspect** workspace with Tasks still highlighted; **All Tasks** (and the sidebar on desktop) takes you back to the library.
- **Run & Inspect:** task sidebar + task prompt + a compact run bar (Agent · Judge · Run Label · Run Task). As a public visitor the judge checkbox is disabled with an **(owner)** hint — run a task judge-free for free. Click **Owner Token** on the agent page, paste Roamly's owner token, and judge, Edit, Batch, and Delete unlock. After a run: result-first view with **Run Result** header (Pass/Fail · Deterministic checks · Judge · latency · cost · Compare · Export JSON), and `Metrics & Judge | Trace | Response` sub-tabs — SSE trace (`router → flights/hotels/weather/itinerary`), deterministic checks, judge rubric, generic response viewer.
- **Runs:** header stats from the latest 200 fetched runs (`108 passed (76%) · Judge avg 3.65 / 5` at demo prep across 142 runs — grows with public judge-free runs; the registry headline uses the latest full-suite batch), **History | Compare** toggle. History rows have **Inspect**, **Compare**, and (owner only) **Delete**. Compare auto-runs for the selected pair and updates as you change Baseline/Candidate; deep links like `/agents/roamly-ai/compare?baseline=<run>&candidate=<run>` (or the **Compare** button on any run result) open pre-filled and compared.
- **Batches:** latest full 26-task batch **21/26 passed (80.8%), judge avg 3.71**; previous full batch **21/26 passed (80.8%), judge avg 3.72**. The three consecutive full batches after the upstream re-plan iteration were all **21/26** (judge avg 3.67 / 3.72 / 3.71); earlier full runs were 19, 19, 21. Lean canonical suite: 15 plans, 5 multi-turn, 6 routing/advice/infeasible cases; includes plan review + one-shot repair, review-triggered upstream hotel/transit re-plan, and hotel/transit consistency guards. Live progress, per-task inspect.

### 5. Recipe Agent workspace (`/agents/recipe-agent`) — lightweight LLM pipeline, fast & cheap
- Open `/agents/recipe-agent` → **Tasks** (or **Run a Task** from Overview) → pick `vegan-gluten-free-tacos` → **Run Task** (public runs are judge-free; returns in a few seconds).
- Trace steps `parse_request → generate_recipe → format_answer` (two LLM calls + code formatting), declarative constraint checks, `recipe_quality` judge rubric, structured recipe output with `metadata.feasible` for impossible/contradictory requests.
- **Runs → Compare:** the latest pair auto-compares immediately in the same Runs tab — no extra tab hop.
- **Batches:** full 12-task suite — 8 core requests, 3 adversarial cases (vegan salmon, contradictory multi-turn chicken, gibberish) that must be flagged infeasible with an explanation, and 1 unfamiliar-cuisine generalization case. Latest full batch **12/12 passed (100%), judge avg 4.67**; previous full batch **11/12 passed (91.7%), judge avg 4.50** is kept in history — its single miss was an over-strict title check (spaghetti vs the literal word "pasta"), fixed in the suite.
- Talking point: *"Exact same four-tab loop, checks, judge, batches, and compare — built in a separate repo and deployed as an independent service with zero Verdict code changes. This one is a thin LLM pipeline with honest feasibility handling, not a canned lookup."*
- **If asked why its pass rate is high:** say plainly — small deterministic-check suite, structured recipe domain, and the adversarial tasks test refusal/explanation behavior rather than planning depth. Its role is the portability proof, not a score flex.
- **Registry snapshot:** Roamly 21/26 on its latest full batch (80.8%, judge 3.71; previous full batch 21/26, judge 3.72; 142 total runs) · Recipe Agent 12/12 on its latest full batch (100%, judge 4.67; previous full batch 11/12, judge 4.50; 33 total runs). Total-run counters grow with public judge-free demo runs; pass rate and judge avg always describe the latest full-suite batch.

### 6. If they ask: "Can you add another agent?"
Yes — live, in about two minutes, with zero Verdict code changes. We keep two extra deterministic agents ready for exactly this:

- **Support Agent** — repo `https://github.com/powerxranger/support-agent`, endpoint `https://support-agent-n55m.onrender.com/api/eval`, SSE stream, auth header `X-Eval-Key` with blank scheme and the key from local `support-agent/.env`. 12-task suite (`suite/support-suite.json`), smoke tier of 4.
- **Study Agent** — repo `https://github.com/powerxranger/study-agent`, endpoint `https://study-agent-c1kp.onrender.com/api/eval`, same SSE + `X-Eval-Key` auth. 8-task suite (`suite/study-suite.json`), smoke tier of 4.

Steps:
1. Open the agent's `/health` once if it may be asleep (Render free tier cold-starts in ~15–40s; Verdict's HTTP agent retries gateway errors automatically).
2. Home → **Publish Agent** → name, endpoint URL, Response Mode **SSE stream**, under *Details, authentication & options* set Auth Header `X-Eval-Key`, Auth Scheme blank, API Key from local `.env` → **Publish Agent**. Save the one-time owner token banner.
3. In the new workspace → **Tasks** → **Import Suite JSON** → paste `suite/<name>-suite.json` → **Run Smoke (4)** (batch runs in background; ~1–2 min with judge) or **Run All**. It lands on the **Batches** tab with live progress and per-task results.
4. The agent appears in the **Agents ▾** menu and `/agents` automatically with public results.
- Talking point: *"The platform has zero agent-specific code — adding an agent is just Publish + import a JSON suite."*

### 7. Owner tokens (the only management key)
- **Self-serve publish:** home page → **Publish Agent** → one-time owner token banner on the new agent's page. In that browser, Edit/Delete, suite import, custom tasks, run deletion, batch controls, and judge scoring are enabled **for that agent only**; only a SHA-256 hash of the token is stored server-side.
- **Owner Token button:** on an agent page you don't manage, click **Owner Token** → paste the `vo_...` token → validated via `GET /api/agents/{id}/verify-owner` and saved locally. Owner tokens for `roamly-ai` and `recipe-agent` are kept privately by the owner in `C:\Users\aggar\.verdict\owner-tokens.json` (never in git).
- **No admin override:** there is no global admin key or "unlock everything" button. Rate limits apply to everyone.

### 8. Architecture close
- **Transport:** generic `HttpAgent` (JSON + SSE), SSRF guard, configurable auth, bounded retry on gateway/connect errors, brief SSE stream drops, and invalid judge JSON for cold-starting hosts.
- **Scoring:** declarative checks engine + suite-configured `RubricJudge`.
- **Workbench:** React/Vite/Router + FastAPI; public registry, per-agent public workspaces (4-tab loop), methodology page, owner-token-gated mutations and judge, deep links for runs/batches/compare, rate limits for everyone.
- **Storage:** SQLAlchemy on Neon Postgres; agent API keys encrypted at rest; durable runs/batches (163 runs, 9 batches at latest backup); run lists project lightweight summaries in SQL (list views never pull full trace payloads over the wire, keeping Neon Free egress low); Neon snapshot branch + verified local `pg_dump` backups (`2027-01-01-final`).
- **Portability:** same UI/navbar/registry serves Roamly (multi-node travel planner with tools, streaming, billable) and Recipe Agent (thin structured LLM pipeline, separate repo/service); Support Agent and Study Agent are ready to add live on request.

### 9. Honest framing & talking points (if they probe the score)

- **Say the number accurately:** *"Latest full batch: 21/26 (80.8%), judge avg 3.71. The previous full batch was also 21/26 (80.8%), judge avg 3.72; we ran three full batches after the upstream re-plan iteration and got 21/26 every time (judge avg 3.67, 3.72, 3.71; mean 3.70). Earlier full runs ranged 19–21, so the honest range is about 73–81%. Deterministic checks passed 26/26 in every batch; the misses are judge-threshold failures — three persistent structural tasks plus two judge-borderline flips per run."* Do not claim 85%: 85% is 22/26, one task more and inside the noise band.
- **Recipe Agent numbers:** *"Latest full batch: 12/12 (100%), judge avg 4.67. Previous full batch was 11/12 (91.7%), judge avg 4.50; the one miss was an over-strict suite check (title had to contain the literal word 'pasta' — the agent returned a valid Spaghetti dinner), fixed in the suite. Deterministic checks 12/12 on the latest batch; all three adversarial tasks (vegan salmon, contradictory chicken, gibberish) passed by being flagged infeasible with an explanation."* Its role is the portability proof — a thin structured LLM pipeline — not a benchmark of planning depth.
- **Failure analysis → generic fixes → before/after:** We traced judge failures to systemic patterns, not destination trivia — multi-turn state loss, hotel base/city conflicts and duplicate properties, missing budget/transport reasoning, pacing, missing origin/start city, and itinerary self-consistency (day counts, return legs, night counts). Each fix landed as a generic, PR-reviewed change: multi-turn state hardening; budget notes + hotel base validation/consistency prompt; single-city stay normalization + rail/road budget notes + pacing; explicit start city as origin; conditional feasibility confirmation only when destination+origin+duration are already complete; plan review + one repair pass with preservation rules; duplicate-hotel guard + stay-type prompt + return-leg/night-count checks; review-triggered upstream hotel/transit re-plan (#124/#125): the reviewer returns `hotel_replan` / `transit_replan` lists and the itinerary node does one feedback-driven re-plan of the flagged planner(s), regenerates the itinerary, then allows one repair; self-drive round trips can add intermediate stops without forcing an origin hotel night; requested transport modes stay primary. No task IDs, destination names, or eval-specific branching; no rubric/check weakening; no failing tasks dropped. Result before the re-plan iteration: 19 → 19 → 21 of 26 (judge 3.63 → 3.63 → 3.71). After it: 21 → 21 → 21 of 26 (judge 3.67 → 3.72 → 3.71), deterministic 26/26 throughout.
- **Review + re-plan trade-off:** An LLM reviewer flags concrete plan defects; draft-level defects get at most one repair, upstream stay/transit defects get at most one feedback-driven re-plan of the flagged context before regeneration. Every step is fail-open and preserves requested cities/day trips/interests/modes. It is a safety net, not a proven score booster: review+repair added ~3.5s average latency (16.0s → 19.5s) and ~0.6 LLM calls per task (5.69 → 6.31) with targeted 0/7 → 3/7 and full-suite 19 → 19 → 21. The upstream re-plan iteration improved the five prior failing tasks in targeted checks (0/5 → 1/5 → 2/5; Greece 4.0–4.2 and Delhi–Bali 3.6–4.2 now pass reliably), but the 3-run full-suite mean stayed flat at 21/26 (judge 3.70 vs 3.71; avg LLM calls 6.49 vs 6.38; avg latency 20.3s vs 22.9s on the prior batch — noisy). Gains on Greece/Delhi–Bali were offset by judge-borderline variance on other tasks. Say that plainly if asked about cost/benefit.
- **Remaining hard tasks (be candid):** All three failed 0/3 across the post-re-plan full batches: `iceland-ring-road-6d` (3.0–3.2) — stay bases now form a compact south/west loop, but with 6 days the plan cannot deliver the full Ring Road and the judge flags the backtrack/trade-off; `canada-rockies-roadtrip-7d` (2.8–3.2) — the re-plan now splits long drives via intermediate stops (Kamloops, Revelstoke), but judges still flag the self-drive vs flight framing and return logistics; `copenhagen-malmo-family-5d` (2.2–2.6) — the 5-day family trip cannot absorb a ~16h London–Copenhagen rail leg each way, and rail-vs-flight plus hotel/night consistency conflict. Greece (2/3) and Delhi–Bali (3/3) now pass; the other two misses per run are judge-borderline flips (`central-europe-rail-7d` 1/3, `swiss-alps-openjaw-8d` 2/3, `rome-add-daytrip` 2/3, `rome-change-hotel` 2/3). The three persistent failures need deeper hotel/transit/route coupling or an explicit feasibility trade-off design — not more prompt tuning.
- **Why stop here:** the evidence is stronger than chasing +1 task: one canonical 26-task suite, deterministic checks 26/26, three consecutive full batches at 21/26 after the re-plan iteration (mean 80.8%, judge 3.70; no headline gain vs the 21/26 pre-iteration run), every change in a public PR, full batch history with visible previous-batch delta (“Same as previous full batch”), and explicit disclosure of variance, cost, and remaining failures.
