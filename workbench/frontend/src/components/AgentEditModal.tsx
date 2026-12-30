import { useState } from 'react';
import { workbenchApi } from '../api';
import type { AgentInfo } from '../types';
import { errorMessage } from '../utils';

export function AgentEditModal({
  agent,
  onClose,
  onSaved,
}: {
  agent: AgentInfo;
  onClose: () => void;
  onSaved: () => void | Promise<void>;
}) {
  const [name, setName] = useState(agent.name);
  const [description, setDescription] = useState(agent.description || '');
  const [websiteUrl, setWebsiteUrl] = useState(agent.website_url || '');
  const [baseUrl, setBaseUrl] = useState(agent.base_url);
  const [apiKey, setApiKey] = useState('');
  const [authHeader, setAuthHeader] = useState(agent.auth_header || 'Authorization');
  const [authScheme, setAuthScheme] = useState(agent.auth_scheme || '');
  const [transport, setTransport] = useState<'json' | 'sse'>(agent.stream ? 'sse' : 'json');
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState('');

  const submit = async (event: React.FormEvent) => {
    event.preventDefault();
    if (!name.trim() || !baseUrl.trim()) {
      setError('Agent name and endpoint URL are required.');
      return;
    }
    setSaving(true);
    setError('');
    try {
      await workbenchApi.updateAgent(agent.id, {
        name: name.trim(),
        description: description.trim(),
        website_url: websiteUrl.trim(),
        base_url: baseUrl.trim(),
        api_key: apiKey.trim() || undefined,
        auth_header: authHeader.trim() || 'Authorization',
        auth_scheme: authScheme.trim(),
        stream: transport === 'sse',
      });
      await onSaved();
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="modal-backdrop" onMouseDown={(event) => event.target === event.currentTarget && onClose()}>
      <form className="modal panel" onSubmit={submit}>
        <div className="modal-head">
          <div>
            <div className="eyebrow">Agent Settings</div>
            <h2>Edit Agent</h2>
          </div>
          <button type="button" className="icon-button" onClick={onClose} aria-label="Close">
            {'\u00d7'}
          </button>
        </div>
        <div className="form-grid">
          <label>
            <span>Name</span>
            <input value={name} onChange={(event) => setName(event.target.value)} required />
          </label>
          <label>
            <span>Agent ID (fixed)</span>
            <input value={agent.id} disabled />
          </label>
        </div>
        <div className="form-grid">
          <label>
            <span>Description</span>
            <input
              value={description}
              onChange={(event) => setDescription(event.target.value)}
              placeholder="Short public description"
            />
          </label>
          <label>
            <span>Website URL</span>
            <input
              value={websiteUrl}
              onChange={(event) => setWebsiteUrl(event.target.value)}
              placeholder="https://..."
            />
          </label>
        </div>
        <label>
          <span>Endpoint URL</span>
          <input value={baseUrl} onChange={(event) => setBaseUrl(event.target.value)} required />
        </label>
        <label>
          <span>{agent.has_auth ? 'API Key (leave blank to keep current key)' : 'API Key (optional)'}</span>
          <input
            type="password"
            value={apiKey}
            onChange={(event) => setApiKey(event.target.value)}
            placeholder={agent.has_auth ? 'Leave blank to keep the existing key' : 'Stored server-side, never shown again'}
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
        {error && <div className="error-box">{error}</div>}
        <div className="modal-actions">
          <button type="button" className="secondary-button" onClick={onClose} disabled={saving}>
            Cancel
          </button>
          <button type="submit" className="primary-button" disabled={saving}>
            {saving ? 'Saving...' : 'Save Changes'}
          </button>
        </div>
      </form>
    </div>
  );
}
