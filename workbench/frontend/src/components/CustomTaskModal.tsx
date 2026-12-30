import { useState } from 'react';
import { workbenchApi } from '../api';
import type { WorkbenchTask } from '../types';
import { errorMessage, splitCsv } from '../utils';

function parseFieldsJson(raw: string): Record<string, unknown> {
  const trimmed = raw.trim();
  if (!trimmed) return {};
  const parsed = JSON.parse(trimmed);
  if (!parsed || typeof parsed !== 'object' || Array.isArray(parsed)) {
    throw new Error('Fields must be a JSON object.');
  }
  return parsed as Record<string, unknown>;
}

export function CustomTaskModal({
  agentId,
  onClose,
  onCreated,
}: {
  agentId: string;
  onClose: () => void;
  onCreated: (task: WorkbenchTask) => void;
}) {
  const [taskId, setTaskId] = useState('');
  const [message, setMessage] = useState('');
  const [mentions, setMentions] = useState('');
  const [forbidden, setForbidden] = useState('');
  const [regex, setRegex] = useState('');
  const [fieldsText, setFieldsText] = useState('');
  const [notes, setNotes] = useState('');
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState('');

  const submit = async (event: React.FormEvent) => {
    event.preventDefault();
    if (!message.trim()) {
      setError('Enter a prompt for the task.');
      return;
    }
    const expected: Record<string, unknown> = {};
    const mentionList = splitCsv(mentions);
    if (mentionList.length) expected.must_mention = mentionList;
    const forbiddenList = splitCsv(forbidden);
    if (forbiddenList.length) expected.must_not_mention = forbiddenList;
    if (regex.trim()) expected.regex = regex.trim();
    try {
      const fields = parseFieldsJson(fieldsText);
      if (Object.keys(fields).length) expected.fields = fields;
    } catch (err) {
      setError(
        err instanceof Error ? `Invalid expected fields: ${err.message}` : 'Invalid expected fields JSON.'
      );
      return;
    }
    const metadata = notes.trim() ? { notes: notes.trim() } : {};

    setSaving(true);
    setError('');
    try {
      const created = await workbenchApi.createTask({
        id: taskId.trim() || undefined,
        agent_id: agentId,
        message: message.trim(),
        expected,
        metadata,
      });
      onCreated(created.task);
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
            <div className="eyebrow">Custom Task</div>
            <h2>Add a Custom Task</h2>
          </div>
          <button type="button" className="icon-button" onClick={onClose} aria-label="Close">
            {'\u00d7'}
          </button>
        </div>
        <label>
          <span>Task ID (optional)</span>
          <input
            value={taskId}
            onChange={(event) => setTaskId(event.target.value)}
            placeholder="e.g. my-task-1 (auto-generated if blank)"
          />
        </label>
        <label>
          <span>Prompt</span>
          <textarea
            rows={4}
            value={message}
            onChange={(event) => setMessage(event.target.value)}
            placeholder="Describe the task you want the agent to perform."
            required
          />
        </label>
        <div className="form-grid">
          <label>
            <span>Must Mention (comma-separated, optional)</span>
            <input
              value={mentions}
              onChange={(event) => setMentions(event.target.value)}
              placeholder="keyword, phrase"
            />
          </label>
          <label>
            <span>Must Not Mention (comma-separated, optional)</span>
            <input
              value={forbidden}
              onChange={(event) => setForbidden(event.target.value)}
              placeholder="forbidden term"
            />
          </label>
        </div>
        <label>
          <span>Output Regex (optional, case-insensitive)</span>
          <input
            value={regex}
            onChange={(event) => setRegex(event.target.value)}
            placeholder="e.g. \\b20 minutes\\b"
          />
        </label>
        <label>
          <span>Expected Output Fields (JSON object, optional)</span>
          <textarea
            rows={2}
            value={fieldsText}
            onChange={(event) => setFieldsText(event.target.value)}
            placeholder='{"meta.servings": 2, "status": "ok"}'
          />
        </label>
        <label>
          <span>Notes (optional)</span>
          <input
            value={notes}
            onChange={(event) => setNotes(event.target.value)}
            placeholder="Why this task matters"
          />
        </label>
        {error && <div className="error-box">{error}</div>}
        <div className="modal-actions">
          <button type="button" className="secondary-button" onClick={onClose} disabled={saving}>
            Cancel
          </button>
          <button type="submit" className="primary-button" disabled={saving}>
            {saving ? 'Saving...' : 'Add Task'}
          </button>
        </div>
      </form>
    </div>
  );
}
