import { useState } from 'react';
import { rememberOwnerToken, workbenchApi } from '../api';
import type { AgentInfo } from '../types';
import { errorMessage } from '../utils';

export function OwnerTokenModal({
  agent,
  onClose,
  onUnlocked,
}: {
  agent: AgentInfo;
  onClose: () => void;
  onUnlocked: () => void | Promise<void>;
}) {
  const [token, setToken] = useState('');
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState('');

  const submit = async (event: React.FormEvent) => {
    event.preventDefault();
    const cleaned = token.trim();
    if (!cleaned) {
      setError('Enter the owner token you received when this agent was published.');
      return;
    }
    setSaving(true);
    setError('');
    try {
      await workbenchApi.verifyOwnerToken(agent.id, cleaned);
      rememberOwnerToken(agent.id, cleaned);
      await onUnlocked();
    } catch (err) {
      setError(
        /invalid owner token/i.test(errorMessage(err))
          ? 'That token does not match this agent.'
          : errorMessage(err)
      );
    } finally {
      setSaving(false);
    }
  };

  return (
    <div
      className="modal-backdrop"
      onMouseDown={(event) => event.target === event.currentTarget && onClose()}
    >
      <form className="modal panel owner-modal" onSubmit={submit}>
        <div className="modal-head">
          <div>
            <div className="eyebrow">Agent Ownership</div>
            <h2>Use Owner Token</h2>
          </div>
          <button type="button" className="icon-button" onClick={onClose} aria-label="Close">
            {'\u00d7'}
          </button>
        </div>
        <p className="muted small">
          Enter the one-time owner token you received when <strong>{agent.name}</strong> was
          published. It is stored only in this browser and unlocks editing, suite import, and
          batches for this agent.
        </p>
        <label>
          <span>Owner Token</span>
          <input
            type="password"
            value={token}
            onChange={(event) => setToken(event.target.value)}
            placeholder="vo_..."
            autoFocus
            required
          />
        </label>
        {error && <div className="error-box">{error}</div>}
        <div className="modal-actions">
          <button type="button" className="secondary-button" onClick={onClose} disabled={saving}>
            Cancel
          </button>
          <button type="submit" className="primary-button" disabled={saving}>
            {saving ? 'Checking...' : 'Unlock'}
          </button>
        </div>
      </form>
    </div>
  );
}
