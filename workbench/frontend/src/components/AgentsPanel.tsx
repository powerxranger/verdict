import { useState } from 'react';
import { ApiError, workbenchApi } from '../api';
import type { AgentInfo, AgentTestResponse } from '../types';

function errorMessage(error: unknown): string {
  if (error instanceof ApiError) return error.message;
  if (error instanceof Error) return error.message;
  return 'Something went wrong.';
}

export function AgentsPanel({
  agents,
  onAgentsChanged,
  onSelectAgent,
}: {
  agents: AgentInfo[];
  onAgentsChanged: () => Promise<void>;
  onSelectAgent: (agentId: string) => void;
}) {
  const [id, setId] = useState('');
  const [name, setName] = useState('');
  const [baseUrl, setBaseUrl] = useState('');
  const [apiKey, setApiKey] = useState('');
  const [authHeader, setAuthHeader] = useState('Authorization');
  const [authScheme, setAuthScheme] = useState('Bearer');
  const [saving, setSaving] = useState(false);
  const [formError, setFormError] = useState('');
  const [testingId, setTestingId] = useState('');
  const [testResults, setTestResults] = useState<Record<string, AgentTestResponse>>({});

  const addAgent = async (event: React.FormEvent) => {
    event.preventDefault();
    if (!name.trim() || !baseUrl.trim()) {
      setFormError('Agent name and endpoint URL are required.');
      return;
    }
    setSaving(true);
    setFormError('');
    try {
      await workbenchApi.createAgent({
        id: id.trim() || undefined,
        name: name.trim(),
        base_url: baseUrl.trim(),
        api_key: apiKey.trim() || undefined,
        auth_header: authHeader.trim() || 'Authorization',
        auth_scheme: authScheme.trim(),
      });
      setId('');
      setName('');
      setBaseUrl('');
      setApiKey('');
      setAuthHeader('Authorization');
      setAuthScheme('Bearer');
      await onAgentsChanged();
    } catch (err) {
      setFormError(errorMessage(err));
    } finally {
      setSaving(false);
    }
  };

  const testConnection = async (agent: AgentInfo) => {
    setTestingId(agent.id);
    try {
      const result = await workbenchApi.testAgent(agent.id);
      setTestResults((current) => ({ ...current, [agent.id]: result }));
    } catch (err) {
      setTestResults((current) => ({
        ...current,
        [agent.id]: { success: false, detail: errorMessage(err) },
      }));
    } finally {
      setTestingId('');
    }
  };

  const deleteAgent = async (agent: AgentInfo) => {
    if (agent.built_in) return;
    if (!window.confirm(`Delete agent "${agent.name}"?`)) return;
    try {
      await workbenchApi.deleteAgent(agent.id);
      await onAgentsChanged();
    } catch (err) {
      setFormError(errorMessage(err));
    }
  };

  return (
    <>
      <section className="panel">
        <div className="panel-heading">
          <div>
            <h3>Agents</h3>
            <p className="muted small">
              Verdict POSTs <code>{'{ task_id, input, expected, metadata }'}</code> as JSON and reads back{' '}
              <code>{'{ output, steps?, tool_calls?, latency_ms?, cost_usd?, metadata? }'}</code>.
            </p>
          </div>
        </div>
        <div className="agent-list">
          {agents.map((agent) => {
            const result = testResults[agent.id];
            return (
              <div key={agent.id} className="agent-card">
                <div className="agent-main">
                  <div className="history-top">
                    <strong>{agent.name}</strong>
                    <span className="chip">{agent.adapter}</span>
                    {agent.built_in && <span className="chip chip-showcase">built-in</span>}
                    {agent.has_auth && <span className="chip">auth configured</span>}
                  </div>
                  <div className="meta-line">
                    <span>{agent.id}</span>
                    <span>{agent.base_url}</span>
                  </div>
                  {result && (
                    <div className={`agent-test-result ${result.success ? 'pass' : 'fail'}`}>
                      {result.success ? 'Connection OK' : 'Connection failed'}: {result.detail}
                      {typeof result.latency_ms === 'number' ? ` (${result.latency_ms} ms)` : ''}
                    </div>
                  )}
                </div>
                <div className="agent-actions">
                  <button
                    className="secondary-button compact"
                    onClick={() => void testConnection(agent)}
                    disabled={testingId === agent.id}
                  >
                    {testingId === agent.id ? 'Testing…' : 'Test connection'}
                  </button>
                  <button
                    className="secondary-button compact"
                    onClick={() => onSelectAgent(agent.id)}
                  >
                    Use in Run
                  </button>
                  {!agent.built_in && (
                    <button
                      className="secondary-button compact danger"
                      onClick={() => void deleteAgent(agent)}
                    >
                      Delete
                    </button>
                  )}
                </div>
              </div>
            );
          })}
        </div>
      </section>

      <section className="panel">
        <div className="panel-heading">
          <div>
            <h3>Connect an HTTP agent</h3>
            <p className="muted small">
              API keys are stored server-side and never returned to the browser. Local/private endpoints are
              blocked in production unless <code>WORKBENCH_ALLOW_PRIVATE_AGENT_URLS=true</code>.
            </p>
          </div>
        </div>
        <form className="agent-form" onSubmit={addAgent}>
          <div className="form-grid">
            <label>
              <span>Name</span>
              <input
                value={name}
                onChange={(event) => setName(event.target.value)}
                placeholder="Recipe Agent"
                required
              />
            </label>
            <label>
              <span>Agent ID (optional)</span>
              <input
                value={id}
                onChange={(event) => setId(event.target.value)}
                placeholder="recipe-agent"
              />
            </label>
          </div>
          <label>
            <span>Endpoint URL</span>
            <input
              value={baseUrl}
              onChange={(event) => setBaseUrl(event.target.value)}
              placeholder="https://recipe-agent.example.com/evaluate"
              required
            />
          </label>
          <label>
            <span>API key (optional)</span>
            <input
              type="password"
              value={apiKey}
              onChange={(event) => setApiKey(event.target.value)}
              placeholder="Stored server-side, never shown again"
            />
          </label>
          <div className="form-grid">
            <label>
              <span>Auth header</span>
              <input
                value={authHeader}
                onChange={(event) => setAuthHeader(event.target.value)}
                placeholder="Authorization"
              />
            </label>
            <label>
              <span>Auth scheme</span>
              <input
                value={authScheme}
                onChange={(event) => setAuthScheme(event.target.value)}
                placeholder="Bearer (leave blank for raw key)"
              />
            </label>
          </div>
          {formError && <div className="error-box">{formError}</div>}
          <div className="modal-actions">
            <button type="submit" className="primary-button" disabled={saving}>
              {saving ? 'Adding…' : 'Add agent'}
            </button>
          </div>
        </form>
      </section>
    </>
  );
}
