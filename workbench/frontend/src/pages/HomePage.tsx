import { useEffect, useState } from 'react';
import { Link, useLocation, useNavigate } from 'react-router-dom';
import { rememberOwnerToken, workbenchApi } from '../api';
import type { AgentInfo, ConfigResponse } from '../types';
import { AgentMonogram } from '../components/AgentMonogram';
import { previousFullBatchDelta } from '../format';
import { errorMessage } from '../utils';

const WHAT_YOU_GET = [
  { title: 'Deterministic checks', detail: 'Pass/fail per assertion, no LLM needed' },
  { title: 'Rubric judge', detail: '1–5 criteria scores with rationales' },
  { title: 'Trace & compare', detail: 'Steps, latency, cost, regression deltas' },
];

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

  // Keep the flagship agent first in the compact registry list.
  const orderedAgents = [...agents].sort((a, b) => {
    if (a.id === 'roamly-ai') return -1;
    if (b.id === 'roamly-ai') return 1;
    return 0;
  });

  return (
    <div className="kiss-page">
      <section className="kiss-hero">
        <div className="eyebrow">Agent-agnostic evaluation</div>
        <h1>
          Evaluate <em>any agent.</em>
        </h1>
        <p className="kiss-lead">
          Point Verdict at an HTTP endpoint and run a task suite. Get deterministic checks, judge
          scores, full traces, and run-to-run comparisons.
        </p>
      </section>

      <section className="kiss-connect" id="connect" aria-labelledby="kiss-connect-title">
        <div className="kiss-form-card">
          <div className="kiss-form-head">
            <h2 id="kiss-connect-title">Publish an agent</h2>
            <p className="muted small">Publishing makes the workspace and results public.</p>
          </div>
          <form className="agent-form kiss-form" onSubmit={connectAgent}>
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
              <div className="kiss-field">
                <span className="kiss-field-label">Response Mode</span>
                <div className="segmented" role="radiogroup" aria-label="Response mode">
                  <label className={transport === 'sse' ? 'segment active' : 'segment'}>
                    <input
                      type="radio"
                      name="transport"
                      value="sse"
                      checked={transport === 'sse'}
                      onChange={() => setTransport('sse')}
                    />
                    <span>SSE stream</span>
                  </label>
                  <label className={transport === 'json' ? 'segment active' : 'segment'}>
                    <input
                      type="radio"
                      name="transport"
                      value="json"
                      checked={transport === 'json'}
                      onChange={() => setTransport('json')}
                    />
                    <span>JSON</span>
                  </label>
                </div>
              </div>
            </div>
            <label>
              <span>Endpoint URL</span>
              <input
                className="mono"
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
            <div className="kiss-form-actions">
              <span className="muted small">
                One-time owner token. Keys stay server-side
                {config?.durable ? ', encrypted at rest' : ''}.
              </span>
              <button type="submit" className="primary-button kiss-submit" disabled={saving}>
                {saving ? 'Publishing...' : 'Publish Agent'}
              </button>
            </div>
          </form>
        </div>

        <aside className="kiss-what" aria-labelledby="kiss-what-title">
          <div className="kiss-kicker">What you get</div>
          <h3 id="kiss-what-title">Every run ends in a verdict.</h3>
          <ul className="kiss-steps">
            {WHAT_YOU_GET.map((item) => (
              <li key={item.title}>
                <span aria-hidden="true">✓</span>
                <div>
                  <strong>{item.title}</strong>
                  <small>{item.detail}</small>
                </div>
              </li>
            ))}
          </ul>
          <Link to="/agents/roamly-ai" className="kiss-sample" aria-label="See real runs in the Roamly AI workspace">
            <div className="kiss-sample-top">
              <span className="kiss-sample-label mono">Example run</span>
              <span className="kiss-sample-pass">Pass</span>
            </div>
            <div className="kiss-sample-task mono">rome-date-range-6d</div>
            <div className="kiss-sample-stats mono">
              <span>checks 11/11</span>
              <span>judge 4.2/5</span>
              <span>25.1s</span>
              <span>+2 vs prev</span>
            </div>
            <span className="kiss-sample-more">Open Roamly AI workspace {'\u2192'}</span>
          </Link>
        </aside>
      </section>

      <section className="kiss-section kiss-registry" aria-labelledby="kiss-agents-title">
        <div className="kiss-section-head">
          <h2 id="kiss-agents-title">Public agents</h2>
          <Link className="link-button" to="/agents">
            All agents {'\u2192'}
          </Link>
        </div>
        {orderedAgents.length === 0 ? (
          <p className="muted kiss-empty">No public agents yet {'\u2014'} publish the first one above.</p>
        ) : (
          <div className="kiss-agents">
            {orderedAgents.map((agent) => {
              const pct = agent.pass_rate != null ? Math.round(agent.pass_rate * 100) : null;
              const judge = agent.judge_avg_5 != null ? agent.judge_avg_5.toFixed(2) : '\u2014';
              const delta = previousFullBatchDelta(agent);
              return (
                <Link key={agent.id} to={`/agents/${agent.id}`} className="kiss-agent">
                  <AgentMonogram agent={agent} size="md" />
                  <span className="kiss-agent-main">
                    <span className="kiss-agent-name">
                      <strong>{agent.name}</strong>
                      {agent.id === 'roamly-ai' && (
                        <span className="kiss-featured">Featured</span>
                      )}
                      <span className="badge">{agent.stream ? 'SSE' : 'JSON'}</span>
                    </span>
                    <span className="kiss-agent-desc">
                      {agent.description || 'No description provided.'}
                    </span>
                    <span className="kiss-agent-meta">
                      {agent.task_count ?? 0} tasks {'\u00b7'}{' '}
                      {agent.total_run_count ?? agent.run_count ?? 0} runs
                      {delta && (
                        <span className={`kiss-delta ${delta.tone}`}>{delta.compactLabel}</span>
                      )}
                    </span>
                  </span>
                  <span className="kiss-agent-stats">
                    <span className="kiss-stat">
                      <strong>{pct != null ? `${pct}%` : '\u2014'}</strong>
                      <small>pass rate</small>
                    </span>
                    <span className="kiss-stat">
                      <strong>
                        {judge}
                        {agent.judge_avg_5 != null && <em>/5</em>}
                      </strong>
                      <small>judge avg</small>
                    </span>
                  </span>
                  <span className="kiss-agent-go" aria-hidden="true">
                    {'\u2192'}
                  </span>
                </Link>
              );
            })}
          </div>
        )}
      </section>
    </div>
  );
}
