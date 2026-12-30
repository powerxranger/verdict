import { useState } from 'react';
import { setAdminKey, workbenchApi } from '../api';
import { errorMessage } from '../utils';

export function AdminModal({
  onClose,
  onUnlocked,
}: {
  onClose: () => void;
  onUnlocked: () => void;
}) {
  const [key, setKey] = useState('');
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState('');

  const submit = async (event: React.FormEvent) => {
    event.preventDefault();
    if (!key.trim()) {
      setError('Enter the admin key.');
      return;
    }
    setSaving(true);
    setError('');
    setAdminKey(key.trim());
    try {
      await workbenchApi.verifyAdmin();
      onUnlocked();
    } catch (err) {
      setAdminKey(null);
      setError(
        err instanceof Error && /401/.test(String(err.message)) || /admin key/i.test(errorMessage(err))
          ? 'Invalid admin key.'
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
      <form className="modal panel admin-modal" onSubmit={submit}>
        <div className="modal-head">
          <div>
            <div className="eyebrow">Admin Access</div>
            <h2>Unlock Editing</h2>
          </div>
          <button type="button" className="icon-button" onClick={onClose} aria-label="Close">
            {'\u00d7'}
          </button>
        </div>
        <p className="muted small">
          This workspace is public read-only. Enter the admin key to connect agents, import suites,
          or manage runs and batches.
        </p>
        <label>
          <span>Admin Key</span>
          <input
            type="password"
            value={key}
            onChange={(event) => setKey(event.target.value)}
            placeholder="WORKBENCH_ADMIN_KEY"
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
