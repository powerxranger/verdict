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
  const [editingId, setEditingId] = useState('');
  const [id, setId] = useState('');
  const [name, setName] = useState('');
  const [baseUrl, setBaseUrl] = useState('');
  const [apiKey, setApiKey] = useState('');
  const [authHeader, setAuthHeader] = useState('Authorization');
  const [authScheme, setAuthScheme] = useState('Bearer');
  const [transport, setTransport] = useState<'json' | 'sse'>('json');
  const [saving, setSaving] = useState(false);
  const [formError, setFormError] = useState('');
  const [testingId, setTestingId] = useState('');
  const [testResults, setTestResults] = useState<Record<string, AgentTestResponse>>({});

  const resetForm = () => {
    setEditingId('');
    setId('');
    setName('');
    setBaseUrl('');
    setApiKey('');
    setAuthHeader('Authorization');
    setAuthScheme('Bearer');
    setTransport('json');
    setFormError('');
  };

  const startEdit = (agent: AgentInfo) => {
    setEditingId(agent.id);
    setId(agent.id);
    setName(agent.name);
    setBaseUrl(agent.base_url);
    setApiKey('');
    setAuthHeader(agent.auth_header || 'Authorization');
    setAuthScheme(agent.auth_scheme || '');
    setTransport(agent.stream ? 'sse' : 'json');
    setFormError('');
    window.scrollTo({ top: document.body.scrollHeight, behavior: 'smooth' });
  };

  const submitAgent = async (event: React.FormEvent) => {
    event.preventDefault();
    if (!name.trim() || !baseUrl.trim()) {
      setFormError('Agent name and endpoint URL are required.');
      return;
    }
    setSaving(true);
    setFormError('');
    try {
      if (editingId) {
        await workbenchApi.updateAgent(editingId, {
          name: name.trim(),
          base_url: baseUrl.trim(),
          api_key: apiKey.trim() || undefined,
          auth_header: authHeader.trim() || 'Authorization',
          auth_scheme: authScheme.trim(),
          stream: transport === 'sse',
        });
      } else {
        await workbenchApi.createAgent({
          id: id.trim() || undefined,
          name: name.trim(),
          base_url: baseUrl.trim(),
          api_key: apiKey.trim() || undefined,
          auth_header: authHeader.trim() || 'Authorization',
          auth_scheme: authScheme.trim(),
          stream: transport === 'sse',
        });
      }
      resetForm();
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
    if (!window.confirm(`Delete agent "${agent.name}"?`)) return;
    try {
      await workbenchApi.deleteAgent(agent.id);
      if (editingId === agent.id) resetForm();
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
              Verdict POSTs <code>{'{ task_id, input, expected, metadata }'}</code> as JSON. In <strong>JSON</strong>{' '}
              mode it reads back{' '}
              <code>{'{ output, steps?, tool_calls?, latency_ms?, cost_usd?, metadata? }'}</code>. In{' '}
              <strong>SSE</strong> mode it sends <code>Accept: text/event-stream</code> and consumes{' '}
              <code>node_start</code> / <code>node_complete</code> / <code>complete</code> / <code>error</code>{' '}
              events into trace steps and the final output.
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
                    <span className="chip">{agent.stream ? 'sse' : 'json'}</span>
                    {agent.has_auth && <span className="chip">Auth Configured</span>}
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
                    {testingId === agent.id ? 'Testing...' : 'Test Connection'}
                  </button>
                  <button
                    className="secondary-button compact"
                    onClick={() => onSelectAgent(agent.id)}
                  >
                    Use in Run
                  </button>
                  <button
                    className="secondary-button compact"
                    onClick={() => startEdit(agent)}
                  >
                    Edit
                  </button>
                  <button
                    className="secondary-button compact danger"
                    onClick={() => void deleteAgent(agent)}
                  >
                    Delete
                  </button>
                </div>
              </div>
            );
          })}
          {agents.length === 0 && (
            <div className="empty-note">
              No agents connected yet. Add an HTTP agent below to start evaluating.
            </div>
          )}
        </div>
      </section>

      <section className="panel">
        <div className="panel-heading">
          <div>
            <h3>{editingId ? `Edit agent: ${editingId}` : 'Connect an HTTP Agent'}</h3>
            <p className="muted small">
              API keys are stored server-side (encrypted at rest when{' '}
              <code>WORKBENCH_ENCRYPTION_KEY</code> is configured) and never returned to the browser. Local/private
              endpoints are blocked in production unless{' '}
              <code>WORKBENCH_ALLOW_PRIVATE_AGENT_URLS=true</code>.
            </p>
          </div>
        </div>
        <form className="agent-form" onSubmit={submitAgent}>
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
              <span>Agent ID {editingId ? '(fixed)' : '(optional)'}</span>
              <input
                value={id}
                onChange={(event) => setId(event.target.value)}
                placeholder="recipe-agent"
                disabled={Boolean(editingId)}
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
            <span>API Key {editingId ? '(leave blank to keep current key)' : '(optional)'}</span>
            <input
              type="password"
              value={apiKey}
              onChange={(event) => setApiKey(event.target.value)}
              placeholder={editingId ? 'Leave blank to keep the existing key' : 'Stored server-side, never shown again'}
            />
          </label>
          <div className="form-grid">
            <label>
              <span>Response Mode</span>
              <select
                value={transport}
                onChange={(event) => setTransport(event.target.value as 'json' | 'sse')}
              >
                <option value="json">JSON (single response)</option>
                <option value="sse">SSE stream (node events)</option>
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
          <label>
            <span>Auth Scheme</span>
            <input
              value={authScheme}
              onChange={(event) => setAuthScheme(event.target.value)}
              placeholder="Bearer (leave blank for raw key)"
            />
          </label>
          {formError && <div className="error-box">{formError}</div>}
          <div className="modal-actions">
            {editingId && (
              <button type="button" className="secondary-button" onClick={resetForm} disabled={saving}>
                Cancel
              </button>
            )}
            <button type="submit" className="primary-button" disabled={saving}>
              {saving ? 'Saving...' : editingId ? 'Save Changes' : 'Add Agent'}
            </button>
          </div>
        </form>
      </section>
    </>
  );
}
