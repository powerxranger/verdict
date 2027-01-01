import { Link } from 'react-router-dom';

const CHECKS: Array<{ type: string; detail: string }> = [
  {
    type: 'equals',
    detail: 'Dotted path value must equal the expected value; last_equals checks the last item of a list.',
  },
  {
    type: 'truthy',
    detail: 'Path must exist and be non-empty (non-empty string, list, object, or truthy value).',
  },
  {
    type: 'min_length',
    detail: 'String at a path must have at least min trimmed characters.',
  },
  {
    type: 'array_length_equals',
    detail: 'List at a path must have exactly value items; array_length_min / array_length_max check length bounds.',
  },
  {
    type: 'max_value',
    detail: 'Numeric value at a path must be less than or equal to value.',
  },
  {
    type: 'contains_all',
    detail: 'Every value must appear in the text at a path; $text flattens the output, fold ignores case.',
  },
  {
    type: 'not_contains',
    detail: 'None of values may appear in the text at a path; useful for allergen and exclusion checks.',
  },
  {
    type: 'non_empty',
    detail: 'Required paths must be non-empty, and at least one path in each any_of group must be non-empty.',
  },
];

export function MethodologyPage() {
  return (
    <div className="methodology-page">
      <div className="page-intro">
        <div className="eyebrow">How Verdict Scores Agents</div>
        <h1>Methodology</h1>
        <p className="methodology-lead">
          Every agent is evaluated the same way: one HTTP contract, deterministic checks defined in
          the suite, and an optional rubric judge. Nothing is agent-specific, and every score on this
          site can be traced back to a saved run.
        </p>
      </div>

      <div className="methodology-sheet panel">
        <nav className="methodology-toc" aria-label="Methodology sections">
          <span className="methodology-toc-label">Contents</span>
          <a href="#contract">01 Contract</a>
          <a href="#checks">02 Checks</a>
          <a href="#judge">03 Judge</a>
          <a href="#runs">04 Runs &amp; batches</a>
          <a href="#registry">05 Registry</a>
        </nav>

        <div className="methodology-grid">
        <section className="methodology-card" id="contract">
          <h2>The Agent Contract</h2>
          <p>
            An agent is any HTTP endpoint that accepts a task and returns a result. Verdict sends one
            POST with <code>{'{ task_id, input, expected, metadata }'}</code> and asks for{' '}
            <code>{'{ output, steps?, tool_calls?, latency_ms?, cost_usd?, metadata? }'}</code>.
            Only <code>output</code> is required.
          </p>
          <p>
            Agents that stream return Server-Sent Events when{' '}
            <code>Accept: text/event-stream</code> is sent: <code>node_start</code> and{' '}
            <code>node_complete</code> become trace steps, and <code>complete</code> carries the
            final <code>output</code>.
          </p>
          <pre className="code-block">{`POST <agent endpoint>
Content-Type: application/json
Accept: text/event-stream

{"task_id":"...", "input":{"message":"..."},
 "expected":{"checks":[...]}, "metadata":{...}}`}</pre>
        </section>

        <section className="methodology-card" id="checks">
          <h2>Declarative Checks</h2>
          <p>
            Each task in a suite carries a list of checks in <code>expected.checks</code>. Paths are
            dotted and resolved against <code>output</code> and <code>metadata</code>;{' '}
            <code>$text</code> searches the flattened output text. Every run starts with an{' '}
            <code>output_present</code> check so empty or errored responses always fail.
          </p>
          <div className="check-grid">
            {CHECKS.map((check) => (
              <div key={check.type} className="check-item">
                <code>{check.type}</code>
                <span>{check.detail}</span>
              </div>
            ))}
          </div>
          <p className="muted small">
            A run passes deterministic scoring only when every check passes. Checks are data, not
            code: importing a new suite JSON adds new checks without changing Verdict.
          </p>
        </section>
        </div>

        <div className="methodology-grid">
        <section className="methodology-card" id="judge">
          <h2>The Rubric Judge</h2>
          <p>
            Suites can declare a judge rubric with named criteria, a system prompt, and an optional{' '}
            <code>when</code> gate that decides which outputs are worth judging. The judge scores
            each criterion from 1 to 5 and returns short rationales; those raw scores are stored on
            the run.
          </p>
          <ul className="methodology-list">
            <li>
              <strong>Overall score:</strong> the mean of the criterion scores, stored as{' '}
              <code>judge_score_5</code> (1–5).
            </li>
            <li>
              <strong>Judge pass:</strong> overall score must meet the run threshold (default{' '}
              <code>3.5</code>).
            </li>
            <li>
              <strong>Gated judge:</strong> when the <code>when</code> condition does not match, the
              judge is skipped and the run is scored on deterministic checks only.
            </li>
            <li>
              <strong>Run pass:</strong> all deterministic checks pass, and the judge does not fail.
              Judge errors never silently pass a run.
            </li>
          </ul>
        </section>

        <section className="methodology-card" id="runs">
          <h2>Runs, Tiers, and Batches</h2>
          <ul className="methodology-list">
            <li>
              <strong>Single run:</strong> executes one task against the agent, scores it, and saves
              the full trace, steps, metrics, and judge output. Runs can be inspected and exported as
              JSON.
            </li>
            <li>
              <strong>Suites and tiers:</strong> imported JSON defines tasks, tiers (for example{' '}
              <code>smoke</code>), checks, and judge rubric. Tiers keep quick checks fast while full
              suites measure the whole task set.
            </li>
            <li>
              <strong>Batches:</strong> run a suite or tier as a durable background job with
              progress, cancellation, and per-task results persisted to Postgres.
            </li>
            <li>
              <strong>Compare:</strong> pick two runs as baseline and candidate (or open a compare
              deep link) to get per-metric deltas, regressions, improvements, and failed-metric
              changes for the same task; the comparison updates automatically.
            </li>
          </ul>
        </section>
        </div>

        <section className="methodology-card methodology-wide" id="registry">
          <h2>Reading the Registry</h2>
          <div className="methodology-grid methodology-grid-inner">
          <div>
            <h3>Pass Rate</h3>
            <p className="muted">
              Passed tasks in the agent’s latest complete full-suite batch divided by that batch’s task count. Until a full-suite batch finishes, it falls back to every persisted run. Older batches remain in the Batches history without dragging the headline down after the agent improves.
            </p>
            <h3>Judge Avg</h3>
            <p className="muted">
              The mean <code>judge_score_5</code> across the latest judged full-suite batch (or all judged runs before one exists). Runs without a judge score — judge disabled, gated out, or errored — are excluded from the average rather than counted as zero.
            </p>
          </div>
          <div>
            <h3>Public Results, Protected Writes</h3>
            <p className="muted">
              Agent workspaces, tasks, runs, batches, and comparisons are public. Editing an agent,
              importing suites, deleting runs, starting batches, and enabling the judge require the
              agent&apos;s one-time owner token (stored hashed on the server). There is no global
              admin account; each agent is managed only by its owner. Agent API keys and judge keys
              stay server-side and are encrypted at rest.
            </p>
            <h3>Transient Retries</h3>
            <p className="muted">
              Agent requests retry briefly on gateway or connection errors (for example, a free-tier
              instance waking up). Client errors, agent errors, and malformed responses fail fast
              and are recorded on the run.
            </p>
          </div>
          </div>
        </section>
      </div>

      <div className="methodology-foot">
        <Link className="primary-button compact" to="/agents">
          Browse Public Agents
        </Link>
        <Link className="secondary-button compact" to="/#connect">
          Publish an Agent
        </Link>
      </div>
    </div>
  );
}
