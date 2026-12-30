import { useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { workbenchApi } from '../api';
import type { AgentInfo, ConfigResponse } from '../types';
import { errorMessage } from '../utils';
import { formatDate } from '../format';

export function HomePage({
  config,
  agents,
  onAgentsChanged,
}: {
  config: ConfigResponse | null;
  agents: AgentInfo[];
  onAgentsChanged: () => Promise<void>;
}) {
  const navigate = useNavigate();
  const [agentId, setAgentId] = useState('');
  const [name, setName] = useState('');
  const [baseUrl, setBaseUrl] = useState('');
  const [apiKey, setApiKey] = useState('');
  const [authHeader, setAuthHeader] = useState('Authorization');
  const [authScheme, setAuthScheme] = useState('Bearer');
  const [transport, setTransport] = useState<'json' | 'sse'>('sse');
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState('');

  const connectAgent = async (event: React.FormEvent) => {
    event.preventDefault();
    if (!name.trim() || !baseUrl.trim()) {
      setError('Agent name and endpoint URL are required.');
      return;
    }
    setSaving(true);
    setError('');
    try {
      const created = await workbenchApi.createAgent({
        id: agentId.trim() || undefined,
        name: name.trim(),
        base_url: baseUrl.trim(),
        api_key: apiKey.trim() || undefined,
        auth_header: authHeader.trim() || 'Authorization',
        auth_scheme: authScheme.trim(),
        stream: transport === 'sse',
      });
      await onAgentsChanged();
      navigate(`/agents/${created.agent.id}/tasks`);
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="home-page">
      <section className="home-hero">
        <div className="hero-copy">
          <div className="eyebrow">Agent-Agnostic Evaluation Platform</div>
          <h1>
            Evaluate <span className="gradient-text">any agent</span>. Just point us at an endpoint.
          </h1>
          <p className="home-hero-copy">
            Connect an HTTP agent over JSON or SSE streaming, import a suite of tasks with
            declarative checks and an optional judge rubric, then run live, inspect traces and
            scores, and compare versions.
          </p>
          <div className="hero-highlights">
            <span>JSON + SSE transport</span>
            <span>Declarative checks + rubric judge</span>
            <span>Batch runs + durable history</span>
            <span>Zero agent-specific code</span>
          </div>
        </div>
        <div className="hero-visual" aria-hidden="true">
          <div className="hero-trace-card">
            <div className="hero-trace-head">
              <span className="trace-dots">
                <i />
                <i />
                <i />
              </span>
              <span className="trace-title">live_eval.trace</span>
              <span className="trace-live">
                <span className="trace-live-dot" />
                Streaming
              </span>
            </div>
            <div className="hero-trace-body">
              <div className="hero-trace-row" style={{ animationDelay: '0.1s' }}>
                <span className="trace-node">node_start</span>
                <span className="trace-name">router</span>
                <span className="trace-ms">12 ms</span>
              </div>
              <div className="hero-trace-row" style={{ animationDelay: '0.35s' }}>
                <span className="trace-node">node_complete</span>
                <span className="trace-name">router</span>
                <span className="trace-ms">248 ms</span>
              </div>
              <div className="hero-trace-row" style={{ animationDelay: '0.6s' }}>
                <span className="trace-node">node_complete</span>
                <span className="trace-name">itinerary</span>
                <span className="trace-ms">1.4 s</span>
              </div>
              <div className="hero-trace-separator" />
              <div className="hero-trace-metric" style={{ animationDelay: '0.85s' }}>
                <span>response_type_ok</span>
                <span className="trace-status-pass">Pass</span>
              </div>
              <div className="hero-trace-metric" style={{ animationDelay: '1.05s' }}>
                <span>plan_sections_complete</span>
                <span className="trace-status-pass">8/8</span>
              </div>
              <div className="hero-trace-metric" style={{ animationDelay: '1.25s' }}>
                <span>judge_quality</span>
                <span className="trace-score">4.2 / 5</span>
              </div>
              <div className="hero-trace-progress">
                <span />
              </div>
            </div>
          </div>
        </div>
      </section>

      <div className="home-grid">
        <section className="panel connect-panel">
          <div className="panel-heading">
            <div>
              <div className="eyebrow">Get Started</div>
              <h2>Connect an Agent</h2>
              <p className="muted small">
                Give Verdict an endpoint that speaks the agent contract. We test it, then open a
                dedicated workspace for its suites, tasks, runs, and batches.
              </p>
            </div>
          </div>
          <form className="agent-form home-connect-form" onSubmit={connectAgent}>
            <div className="form-grid">
              <label>
                <span>Agent Name</span>
                <input
                  value={name}
                  onChange={(event) => setName(event.target.value)}
                  placeholder="e.g. My Support Agent"
                  required
                />
              </label>
              <label>
                <span>Agent ID (optional)</span>
                <input
                  value={agentId}
                  onChange={(event) => setAgentId(event.target.value)}
                  placeholder="my-support-agent"
                />
              </label>
            </div>
            <label>
              <span>Endpoint URL</span>
              <input
                value={baseUrl}
                onChange={(event) => setBaseUrl(event.target.value)}
                placeholder="https://my-agent.example.com/api/eval"
                required
              />
            </label>
            <div className="form-grid">
              <label>
                <span>Response Mode</span>
                <select
                  value={transport}
                  onChange={(event) => setTransport(event.target.value as 'json' | 'sse')}
                >
                  <option value="sse">SSE stream (node events)</option>
                  <option value="json">JSON (single response)</option>
                </select>
              </label>
              <label>
                <span>Auth Header</span>
                <input
                  value={authHeader}
                  onChange={(event) => setAuthHeader(event.target.value)}
                  placeholder="Authorization"
                />
              </label>
            </div>
            <div className="form-grid">
              <label>
                <span>Auth Scheme</span>
                <input
                  value={authScheme}
                  onChange={(event) => setAuthScheme(event.target.value)}
                  placeholder="Bearer (leave blank for raw key)"
                />
              </label>
              <label>
                <span>API Key (optional)</span>
                <input
                  type="password"
                  value={apiKey}
                  onChange={(event) => setApiKey(event.target.value)}
                  placeholder="Stored server-side, never shown again"
                />
              </label>
            </div>
            {error && <div className="error-box">{error}</div>}
            <div className="connect-actions">
              <span className="muted small">
                API keys are stored server-side{config?.durable ? ' and encrypted at rest' : ''}.
              </span>
              <button type="submit" className="primary-button" disabled={saving}>
                {saving ? 'Connecting...' : 'Connect Agent'}
              </button>
            </div>
          </form>
        </section>

        <section className="panel contract-panel">
          <div className="panel-heading">
            <div>
              <div className="eyebrow">Instructions</div>
              <h2>Agent Contract</h2>
              <p className="muted small">
                One POST endpoint. Return JSON, or stream SSE events when{' '}
                <code>Accept: text/event-stream</code> is sent. Only <code>output</code> is required.
              </p>
            </div>
          </div>
          <div className="contract-block">
            <h4>Request</h4>
            <pre className="code-block">{`POST <your-endpoint>
Content-Type: application/json

{
  "task_id": "task-1",
  "input": { "message": "..." },
  "expected": { ... },
  "metadata": { ... }
}`}</pre>
          </div>
          <div className="contract-split">
            <div className="contract-block">
              <h4>JSON Response</h4>
              <pre className="code-block">{`{
  "output": { "answer": "..." },
  "steps": [ ... ],
  "latency_ms": 123,
  "metadata": { ... }
}`}</pre>
            </div>
            <div className="contract-block">
              <h4>SSE Response</h4>
              <pre className="code-block">{`data: {"event":"node_start","node":"plan"}

data: {"event":"node_complete","node":"plan","elapsed_ms":120}

data: {"event":"complete","result":{"output":{...}}}`}</pre>
            </div>
          </div>
          <div className="contract-foot">
            <span className="muted small">
              Auth headers, error handling, multi-turn inputs (<code>turns</code>), and full check
              types are documented in the Workbench README.
            </span>
            <a
              className="link-button"
              href="https://github.com/powerxranger/verdict/blob/main/workbench/README.md"
              target="_blank"
              rel="noreferrer"
            >
              Full Contract
            </a>
          </div>
        </section>
      </div>

      <section className="home-agents">
        <div className="panel-heading">
          <div>
            <div className="eyebrow">Workspaces</div>
            <h2>Connected Agents</h2>
          </div>
          <span className="muted small">
            {agents.length} agent{agents.length === 1 ? '' : 's'} connected
          </span>
        </div>
        {agents.length === 0 ? (
          <div className="panel empty-panel">
            <h3>No agents connected yet</h3>
            <p className="muted">
              Connect your first agent above to create its workspace, import a suite, and run your
              first evaluation.
            </p>
          </div>
        ) : (
          <div className="agent-card-grid">
            {agents.map((agent) => (
              <div key={agent.id} className="panel agent-workspace-card">
                <div className="agent-workspace-top">
                  <div>
                    <h3>{agent.name}</h3>
                    <div className="meta-line">
                      <span className="mono">{agent.id}</span>
                    </div>
                  </div>
                  <div className="task-badges">
                    <span className="badge">{agent.stream ? 'SSE Stream' : 'JSON Response'}</span>
                    {agent.has_auth && <span className="badge">Auth Configured</span>}
                  </div>
                </div>
                <div className="endpoint-url mono">{agent.base_url}</div>
                <div className="agent-workspace-stats">
                  <span>
                    <strong>{agent.suite_count ?? 0}</strong> Suites
                  </span>
                  <span>
                    <strong>{agent.task_count ?? 0}</strong> Tasks
                  </span>
                  <span>
                    <strong>{agent.run_count ?? 0}</strong> Runs
                  </span>
                  {agent.last_run_at && <span>Last run {formatDate(agent.last_run_at)}</span>}
                </div>
                <div className="agent-workspace-actions">
                  <Link className="primary-button compact" to={`/agents/${agent.id}/tasks`}>
                    Open Tasks
                  </Link>
                  <Link className="secondary-button compact" to={`/agents/${agent.id}/run`}>
                    Run &amp; Inspect
                  </Link>
                </div>
              </div>
            ))}
          </div>
        )}
      </section>
    </div>
  );
}
