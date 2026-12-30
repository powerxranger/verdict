import { useEffect, useState } from 'react';
import { Link, useLocation, useNavigate } from 'react-router-dom';
import { rememberOwnerToken, workbenchApi } from '../api';
import type { ConfigResponse } from '../types';
import { errorMessage } from '../utils';

export function HomePage({
  config,
  onAgentsChanged,
}: {
  config: ConfigResponse | null;
  onAgentsChanged: () => Promise<void>;
}) {
  const navigate = useNavigate();
  const location = useLocation();
  const [agentId, setAgentId] = useState('');
  const [name, setName] = useState('');
  const [description, setDescription] = useState('');
  const [websiteUrl, setWebsiteUrl] = useState('');
  const [baseUrl, setBaseUrl] = useState('');
  const [apiKey, setApiKey] = useState('');
  const [authHeader, setAuthHeader] = useState('Authorization');
  const [authScheme, setAuthScheme] = useState('Bearer');
  const [transport, setTransport] = useState<'json' | 'sse'>('sse');
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState('');

  useEffect(() => {
    if (location.hash === '#connect') {
      document.getElementById('connect')?.scrollIntoView({ behavior: 'smooth', block: 'start' });
    }
  }, [location.hash, location.key]);

  const connectAgent = async (event: React.FormEvent) => {
    event.preventDefault();
    if (!name.trim() || !baseUrl.trim()) {
      setError('Agent name and endpoint URL are required.');
      return;
    }
    setSaving(true);
    setError('');
    try {
      const payload = {
        id: agentId.trim() || undefined,
        name: name.trim(),
        description: description.trim() || undefined,
        website_url: websiteUrl.trim() || undefined,
        base_url: baseUrl.trim(),
        api_key: apiKey.trim() || undefined,
        auth_header: authHeader.trim() || 'Authorization',
        auth_scheme: authScheme.trim(),
        stream: transport === 'sse',
      };
      const submitted = await workbenchApi.submitAgent(payload);
      rememberOwnerToken(submitted.agent.id, submitted.owner_token);
      await onAgentsChanged();
      navigate(`/agents/${submitted.agent.id}`, {
        state: { ownerToken: submitted.owner_token },
      });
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
            Connect an HTTP agent, import a task suite, run live, inspect traces and judge scores,
            then compare versions.
          </p>
          <div className="hero-meta">
            JSON or SSE <span>·</span> Declarative checks <span>·</span> Rubric judge{' '}
            <span>·</span> Durable batches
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
                <span className="trace-name">plan</span>
                <span className="trace-ms">2 ms</span>
              </div>
              <div className="hero-trace-row" style={{ animationDelay: '0.25s' }}>
                <span className="trace-node">node_complete</span>
                <span className="trace-name">plan</span>
                <span className="trace-ms">420 ms</span>
              </div>
              <div className="hero-trace-row" style={{ animationDelay: '0.4s' }}>
                <span className="trace-node">node_start</span>
                <span className="trace-name">answer</span>
                <span className="trace-ms">1 ms</span>
              </div>
              <div className="hero-trace-row" style={{ animationDelay: '0.55s' }}>
                <span className="trace-node">node_complete</span>
                <span className="trace-name">answer</span>
                <span className="trace-ms">310 ms</span>
              </div>
              <div className="hero-trace-separator" />
              <div className="hero-trace-metric" style={{ animationDelay: '0.7s' }}>
                <span>deterministic_checks</span>
                <span className="trace-status-pass">6/6</span>
              </div>
              <div className="hero-trace-metric" style={{ animationDelay: '0.85s' }}>
                <span>rubric_judge</span>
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
        <section className="panel connect-panel" id="connect">
          <div className="panel-heading">
            <div>
              <h2>Publish an Agent</h2>
              <p className="muted small">
                Give us an endpoint that speaks the contract. Anyone can view the public workspace
                and results; you get a one-time owner token to manage it.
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
                  <span>Response Mode</span>
                  <select
                    value={transport}
                    onChange={(event) => setTransport(event.target.value as 'json' | 'sse')}
                  >
                    <option value="sse">SSE stream</option>
                    <option value="json">JSON</option>
                  </select>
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
              <details className="advanced-options">
                <summary>Details, authentication &amp; options</summary>
                <div className="advanced-options-body">
                  <div className="form-grid">
                    <label>
                      <span>Description (optional)</span>
                      <input
                        value={description}
                        onChange={(event) => setDescription(event.target.value)}
                        placeholder="Short public description"
                      />
                    </label>
                    <label>
                      <span>Website URL (optional)</span>
                      <input
                        value={websiteUrl}
                        onChange={(event) => setWebsiteUrl(event.target.value)}
                        placeholder="https://your-agent.com"
                      />
                    </label>
                  </div>
                  <div className="form-grid">
                    <label>
                      <span>Agent ID (optional)</span>
                      <input
                        value={agentId}
                        onChange={(event) => setAgentId(event.target.value)}
                        placeholder="my-support-agent"
                      />
                    </label>
                    <label>
                      <span>API Key (optional)</span>
                      <input
                        type="password"
                        value={apiKey}
                        onChange={(event) => setApiKey(event.target.value)}
                        placeholder="Stored server-side"
                      />
                    </label>
                  </div>
                  <div className="form-grid">
                    <label>
                      <span>Auth Header</span>
                      <input
                        value={authHeader}
                        onChange={(event) => setAuthHeader(event.target.value)}
                        placeholder="Authorization"
                      />
                    </label>
                    <label>
                      <span>Auth Scheme</span>
                      <input
                        value={authScheme}
                        onChange={(event) => setAuthScheme(event.target.value)}
                        placeholder="Bearer (blank for raw key)"
                      />
                    </label>
                  </div>
                </div>
              </details>
              {error && <div className="error-box">{error}</div>}
              <div className="connect-actions">
                <span className="muted small">
                  Keys stay server-side{config?.durable ? ' and encrypted at rest' : ''}. The owner
                  token is shown once and stored in this browser.
                </span>
                <button type="submit" className="primary-button" disabled={saving}>
                  {saving ? 'Publishing...' : 'Publish Agent'}
                </button>
              </div>
            </form>
        </section>

        <section className="panel contract-panel">
          <div className="panel-heading">
            <div>
              <h2>Agent Contract</h2>
              <p className="muted small">
                One POST endpoint. Return JSON, or stream SSE when{' '}
                <code>Accept: text/event-stream</code> is sent.
              </p>
            </div>
          </div>
          <ol className="contract-steps">
            <li>
              <strong>Receive</strong> <code>{'{ task_id, input, expected, metadata }'}</code>
            </li>
            <li>
              <strong>Return</strong> JSON <code>{'{ output, steps?, latency_ms?, metadata? }'}</code>
            </li>
            <li>
              <strong>Or stream</strong> SSE events: <code>node_start</code> →{' '}
              <code>node_complete</code> → <code>complete</code> (<code>error</code> on failure)
            </li>
          </ol>
          <details className="contract-examples">
            <summary>Request &amp; response examples</summary>
            <div className="contract-example-grid">
              <div className="contract-block">
                <h4>Request</h4>
                <pre className="code-block">{`POST <endpoint>
Content-Type: application/json

{
  "task_id": "task-1",
  "input": { "message": "..." },
  "expected": { ... },
  "metadata": { ... }
}`}</pre>
              </div>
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
          </details>
          <div className="contract-foot">
            <span className="muted small">
              Only <code>output</code> is required.
            </span>
            <Link className="link-button" to="/methodology">
              Contract &amp; Scoring {'\u2192'}
            </Link>
          </div>
        </section>
      </div>
    </div>
  );
}
