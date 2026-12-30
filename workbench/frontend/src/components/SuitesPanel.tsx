import { useRef, useState } from 'react';
import { ApiError, workbenchApi } from '../api';
import type { SuiteInfo } from '../types';

function errorMessage(error: unknown): string {
  if (error instanceof ApiError) return error.message;
  if (error instanceof Error) return error.message;
  return 'Something went wrong.';
}

export function SuitesPanel({
  agentId,
  agentName,
  suites,
  onChanged,
  onRunBatch,
  canEdit,
}: {
  agentId: string;
  agentName: string;
  suites: SuiteInfo[];
  onChanged: () => Promise<void>;
  onRunBatch: (suiteId: string, tier?: string) => void | Promise<void>;
  canEdit: boolean;
}) {
  const [jsonText, setJsonText] = useState('');
  const [fileName, setFileName] = useState('');
  const [importing, setImporting] = useState(false);
  const [error, setError] = useState('');
  const [success, setSuccess] = useState('');
  const fileInput = useRef<HTMLInputElement | null>(null);

  const loadFile = async (file: File | null) => {
    if (!file) return;
    setError('');
    setSuccess('');
    try {
      setJsonText(await file.text());
      setFileName(file.name);
    } catch {
      setError('Could not read that file.');
    }
  };

  const importSuite = async (event: React.FormEvent) => {
    event.preventDefault();
    setError('');
    setSuccess('');
    let parsed: unknown;
    try {
      parsed = JSON.parse(jsonText);
    } catch (err) {
      setError(`Invalid JSON: ${errorMessage(err)}`);
      return;
    }
    setImporting(true);
    try {
      const result = await workbenchApi.importSuite({
        ...(parsed as Record<string, unknown>),
        agent_id: agentId,
      });
      setSuccess(`Imported "${result.suite.name}" (${result.task_count} tasks).`);
      setJsonText('');
      setFileName('');
      if (fileInput.current) fileInput.current.value = '';
      await onChanged();
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setImporting(false);
    }
  };

  const deleteSuite = async (suite: SuiteInfo) => {
    if (!window.confirm(`Delete suite "${suite.name}" (${suite.task_count} tasks)?`)) return;
    setError('');
    try {
      await workbenchApi.deleteSuite(suite.id);
      await onChanged();
    } catch (err) {
      setError(errorMessage(err));
    }
  };

  return (
    <section className="panel">
        <div className="panel-heading">
          <div className="panel-title-row">
            <h2>Suites</h2>
            <span className="muted small">{agentName}</span>
          </div>
        </div>
        {error && <div className="error-box import-feedback">{error}</div>}
        {success && <div className="agent-test-result pass import-feedback">{success}</div>}
        <div className="agent-list">
          {suites.map((suite) => (
            <div key={suite.id} className="agent-card">
              <div className="agent-main">
                <div className="history-top">
                  <strong>{suite.name}</strong>
                  <span className="badge">{suite.task_count} Tasks</span>
                  {suite.has_judge && <span className="badge badge-accent">Judge</span>}
                </div>
                {suite.description && <div className="suite-description">{suite.description}</div>}
              </div>
              {canEdit && (
                <div className="agent-actions">
                  {Object.entries(suite.tiers || {}).map(([tierName, ids]) => (
                    <button
                      key={tierName}
                      className="primary-button compact"
                      onClick={() => void onRunBatch(suite.id, tierName)}
                    >
                      Run {tierName.charAt(0).toUpperCase() + tierName.slice(1)} (
                      {Array.isArray(ids) ? ids.length : 0})
                    </button>
                  ))}
                  <button
                    className="secondary-button compact"
                    onClick={() => void onRunBatch(suite.id)}
                  >
                    Run All
                  </button>
                  <button
                    className="secondary-button compact danger"
                    onClick={() => void deleteSuite(suite)}
                  >
                    Delete
                  </button>
                </div>
              )}
            </div>
          ))}
          {suites.length === 0 && (
            <div className="empty-note">No suites yet.</div>
          )}
        </div>

        {canEdit && (
        <details className="import-suite-details">
          <summary>Import Suite JSON</summary>
          <form className="agent-form" onSubmit={importSuite}>
            <p className="muted small">
              Paste or upload suite JSON. Re-importing the same name replaces it.
            </p>
            <label>
              <span>Suite File</span>
              <input
                ref={fileInput}
                type="file"
                accept="application/json,.json"
                onChange={(event) => void loadFile(event.target.files?.[0] || null)}
              />
            </label>
            {fileName && <div className="muted small">Loaded {fileName}</div>}
            <label>
              <span>Suite JSON</span>
              <textarea
                rows={6}
                value={jsonText}
                onChange={(event) => setJsonText(event.target.value)}
                placeholder='{"name": "my-suite", "tasks": [{"id": "t1", "message": "...", "expected": {"checks": [...]}}]}'
                required
              />
            </label>
            <div className="modal-actions">
              <button type="submit" className="primary-button compact" disabled={importing || !jsonText.trim()}>
                {importing ? 'Importing...' : 'Import Suite'}
              </button>
            </div>
          </form>
        </details>
        )}
    </section>
  );
}
