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
  onUseSuite,
  onRunBatch,
}: {
  agentId: string;
  agentName: string;
  suites: SuiteInfo[];
  onChanged: () => Promise<void>;
  onUseSuite: (suiteId: string) => void | Promise<void>;
  onRunBatch: (suiteId: string, tier?: string) => void | Promise<void>;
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
      const text = await file.text();
      setJsonText(text);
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
      const result = await workbenchApi.importSuite({ ...(parsed as Record<string, unknown>), agent_id: agentId });
      setSuccess(
        `Imported "${result.suite.name}" with ${result.task_count} task${result.task_count === 1 ? '' : 's'}.`
      );
      setJsonText('');
      setFileName('');
      if (fileInput.current) fileInput.current.value = '';
      await onChanged();
      await onUseSuite(result.suite.id);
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
    <>
      <section className="panel">
        <div className="panel-heading">
          <div>
            <h3>Suites</h3>
            <p className="muted small">
              Suites for <strong>{agentName}</strong> bundle tasks, declarative checks, tiers, and an optional
              judge rubric. Import a suite JSON file to evaluate this agent against it.
            </p>
          </div>
        </div>
        <div className="agent-list">
          {suites.map((suite) => (
            <div key={suite.id} className="agent-card">
              <div className="agent-main">
                <div className="history-top">
                  <strong>{suite.name}</strong>
                  <span className="badge">{suite.task_count} Tasks</span>
                  {suite.has_judge && <span className="chip chip-showcase">Judge Rubric</span>}
                </div>
                <div className="meta-line">
                  <span>{suite.id}</span>
                  {suite.description && <span>{suite.description}</span>}
                </div>
              </div>
              <div className="agent-actions">
                <button
                  className="secondary-button compact"
                  onClick={() => void onUseSuite(suite.id)}
                >
                  View Tasks
                </button>
                {Object.entries(suite.tiers || {}).map(([tierName, ids]) => (
                  <button
                    key={tierName}
                    className="primary-button compact"
                    onClick={() => void onRunBatch(suite.id, tierName)}
                  >
                    Run {tierName.charAt(0).toUpperCase() + tierName.slice(1)} ({Array.isArray(ids) ? ids.length : 0})
                  </button>
                ))}
                <button
                  className="secondary-button compact"
                  onClick={() => void onRunBatch(suite.id)}
                >
                  Run All ({suite.task_count})
                </button>
                <button
                  className="secondary-button compact danger"
                  onClick={() => void deleteSuite(suite)}
                >
                  Delete
                </button>
              </div>
            </div>
          ))}
          {suites.length === 0 && (
            <div className="empty-note">
              No suites imported for this agent yet. Import a suite JSON below to add tasks.
            </div>
          )}
        </div>
      </section>

      <section className="panel">
        <div className="panel-heading">
          <div>
            <h3>Import Suite JSON</h3>
            <p className="muted small">
              Paste a suite file or choose a <code>.json</code> file. Required:{' '}
              <code>name</code> and <code>tasks</code>; optional: <code>description</code>,{' '}
              <code>tiers</code>, <code>judge</code>. Re-importing the same name replaces it.
            </p>
          </div>
        </div>
        <form className="agent-form" onSubmit={importSuite}>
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
              rows={10}
              value={jsonText}
              onChange={(event) => setJsonText(event.target.value)}
              placeholder='{"name": "my-suite", "tasks": [{"id": "t1", "message": "...", "expected": {"checks": [...]}}]}'
              required
            />
          </label>
          {error && <div className="error-box">{error}</div>}
          {success && <div className="agent-test-result pass">{success}</div>}
          <div className="modal-actions">
            <button type="submit" className="primary-button" disabled={importing || !jsonText.trim()}>
              {importing ? 'Importing…' : 'Import Suite'}
            </button>
          </div>
        </form>
      </section>
    </>
  );
}
