import { useEffect, useState } from 'react';
import { Link, useLocation, useNavigate } from 'react-router-dom';
import { rememberOwnerToken, workbenchApi } from '../api';
import type { AgentInfo, ConfigResponse } from '../types';
import { AgentMonogram } from '../components/AgentMonogram';
import { CompareIcon, ConnectIcon, SuiteIcon } from '../components/Icons';
import { errorMessage } from '../utils';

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
    <div className="home-page home-connector">
      <section className="connector-hero">
        <div className="eyebrow">Agent-Agnostic Evaluation</div>
        <h1>
          Evaluate <span className="gradient-text">any agent</span>.
        </h1>
        <p className="connector-sub">
          Point Verdict at an HTTP endpoint. Get deterministic checks, judge scores, traces, and
          run-to-run comparisons.
        </p>
      </section>

      <section className="panel connect-panel connector-card" id="connect">
        <div className="connector-card-head">
          <h2>Connect an agent</h2>
          <p className="muted small">Publishing makes the workspace and results public.</p>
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
              One-time owner token. Keys stay server-side
              {config?.durable ? ', encrypted at rest' : ''}.
            </span>
            <button type="submit" className="primary-button" disabled={saving}>
              {saving ? 'Publishing...' : 'Publish Agent'}
            </button>
          </div>
        </form>
      </section>

      <section className="connector-example" aria-label="Example evaluation trace">
        <div className="eyebrow connector-example-label">Example run</div>
        <div className="hero-trace-card" aria-hidden="true">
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
      </section>

      {agents.length > 0 && (
        <section className="connector-registry" aria-label="Public agents">
          <span className="connector-registry-label">On the public registry</span>
          <div className="connector-registry-list">
            {agents.map((agent) => (
              <Link key={agent.id} to={`/agents/${agent.id}`} className="registry-chip">
                <AgentMonogram agent={agent} size="sm" />
                <span className="registry-chip-name">{agent.name}</span>
                <span className="registry-chip-meta">
                  {agent.pass_rate != null
                    ? `${Math.round(agent.pass_rate * 100)}% pass`
                    : 'No runs'}
                </span>
              </Link>
            ))}
          </div>
        </section>
      )}

      <section className="connector-steps" aria-label="How Verdict works">
        <ol className="connector-step-list">
          <li>
            <span className="connector-step-icon">
              <ConnectIcon />
            </span>
            <div>
              <strong>Connect endpoint</strong>
              <span>JSON or SSE</span>
            </div>
          </li>
          <li>
            <span className="connector-step-icon">
              <SuiteIcon />
            </span>
            <div>
              <strong>Import suite JSON</strong>
              <span>Checks + judge rubric</span>
            </div>
          </li>
          <li>
            <span className="connector-step-icon">
              <CompareIcon />
            </span>
            <div>
              <strong>Run, judge &amp; compare</strong>
              <span>Traces, batches, deltas</span>
            </div>
          </li>
        </ol>
        <div className="connector-links">
          <Link className="link-button" to="/methodology">
            How it works {'\u2192'}
          </Link>
          <Link className="link-button" to="/agents">
            Browse public agents {'\u2192'}
          </Link>
        </div>
      </section>
    </div>
  );
}
