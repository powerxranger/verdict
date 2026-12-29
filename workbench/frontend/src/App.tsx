import { useEffect, useMemo, useState } from 'react';
import { ApiError, workbenchApi } from './api';
import type {
  AgentInfo,
  BatchJob,
  BatchListItem,
  ConfigResponse,
  RunListItem,
  RunRecord,
  SuiteInfo,
  TasksResponse,
  WorkbenchTask,
} from './types';
import { AgentsPanel } from './components/AgentsPanel';
import { BatchPanel } from './components/BatchPanel';
import { CompareView } from './components/CompareView';
import { RunDetail } from './components/RunDetail';
import { SuitesPanel } from './components/SuitesPanel';
import { formatDate, formatMs, formatScore } from './format';

type MainTab = 'run' | 'history' | 'compare' | 'agents' | 'suites' | 'batch';

function errorMessage(error: unknown): string {
  if (error instanceof ApiError) return error.message;
  if (error instanceof Error) return error.message;
  return 'Something went wrong.';
}

function splitCsv(value: string): string[] {
  return value
    .split(',')
    .map((item) => item.trim())
    .filter(Boolean);
}

function taskRef(task: WorkbenchTask): string {
  return task.ref || `${task.suite || 'custom'}:${task.id}`;
}

function pickDefaultTask(tasks: WorkbenchTask[]): WorkbenchTask | undefined {
  return tasks.find((task) => task.tier_tags.includes('smoke')) || tasks[0];
}

function ExpectedChips({ task }: { task: WorkbenchTask }) {
  const expected = task.expected || {};
  const chips: string[] = [];
  if (Array.isArray(expected.must_mention) && expected.must_mention.length) {
    chips.push(`mentions: ${expected.must_mention.join(', ')}`);
  }
  if (Array.isArray(expected.must_not_mention) && expected.must_not_mention.length) {
    chips.push(`must not mention: ${expected.must_not_mention.join(', ')}`);
  }
  if (typeof expected.regex === 'string' && expected.regex.trim()) {
    chips.push(`regex: ${expected.regex}`);
  }
  if (expected.fields && typeof expected.fields === 'object') {
    chips.push(`fields: ${Object.keys(expected.fields as Record<string, unknown>).join(', ')}`);
  }
  if (Array.isArray(expected.checks) && expected.checks.length) {
    const types = Array.from(
      new Set(
        expected.checks
          .map((item) =>
            item && typeof item === 'object'
              ? String((item as Record<string, unknown>).type || '')
              : ''
          )
          .filter(Boolean)
      )
    );
    chips.push(`${expected.checks.length} checks: ${types.join(', ')}`);
  }
  if (!chips.length) chips.push('output present');
  return (
    <div className="meta-chips">
      {chips.map((chip) => (
        <span key={chip} className="chip">
          {chip}
        </span>
      ))}
    </div>
  );
}

function PromptBlock({ task }: { task: WorkbenchTask }) {
  const turns = task.turns && task.turns.length > 0 ? task.turns : null;
  if (turns) {
    return (
      <div className="prompt-turns">
        {turns.map((turn, index) => (
          <div key={index} className="prompt-turn">
            <span className="turn-label">Turn {index + 1}</span>
            <span>{turn}</span>
          </div>
        ))}
      </div>
    );
  }
  return <div className="prompt-message">{task.message}</div>;
}

function parseFieldsJson(raw: string): Record<string, unknown> {
  const trimmed = raw.trim();
  if (!trimmed) return {};
  const parsed = JSON.parse(trimmed);
  if (!parsed || typeof parsed !== 'object' || Array.isArray(parsed)) {
    throw new Error('Fields must be a JSON object.');
  }
  return parsed as Record<string, unknown>;
}

function CustomTaskModal({
  onClose,
  onCreated,
}: {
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
      setError(err instanceof Error ? `Invalid expected fields: ${err.message}` : 'Invalid expected fields JSON.');
      return;
    }
    const metadata = notes.trim() ? { notes: notes.trim() } : {};

    setSaving(true);
    setError('');
    try {
      const created = await workbenchApi.createTask({
        id: taskId.trim() || undefined,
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
            <div className="eyebrow">Custom task</div>
            <h2>Add a custom task</h2>
          </div>
          <button type="button" className="icon-button" onClick={onClose} aria-label="Close">
            x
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
            <span>Must mention (comma-separated, optional)</span>
            <input
              value={mentions}
              onChange={(event) => setMentions(event.target.value)}
              placeholder="keyword, phrase"
            />
          </label>
          <label>
            <span>Must not mention (comma-separated, optional)</span>
            <input
              value={forbidden}
              onChange={(event) => setForbidden(event.target.value)}
              placeholder="forbidden term"
            />
          </label>
        </div>
        <label>
          <span>Output regex (optional, case-insensitive)</span>
          <input
            value={regex}
            onChange={(event) => setRegex(event.target.value)}
            placeholder="e.g. \\b20 minutes\\b"
          />
        </label>
        <label>
          <span>Expected output fields (JSON object, optional)</span>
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
            {saving ? 'Saving...' : 'Add task'}
          </button>
        </div>
      </form>
    </div>
  );
}

export default function App() {
  const [config, setConfig] = useState<ConfigResponse | null>(null);
  const [tasks, setTasks] = useState<WorkbenchTask[]>([]);
  const [tiers, setTiers] = useState<Record<string, string[]>>({});
  const [agents, setAgents] = useState<AgentInfo[]>([]);
  const [suites, setSuites] = useState<SuiteInfo[]>([]);
  const [selectedAgentId, setSelectedAgentId] = useState('');
  const [suiteFilter, setSuiteFilter] = useState('all');
  const [runs, setRuns] = useState<RunListItem[]>([]);
  const [batches, setBatches] = useState<BatchListItem[]>([]);
  const [selectedBatch, setSelectedBatch] = useState<BatchJob | null>(null);
  const [batchError, setBatchError] = useState('');
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState('');

  const [tab, setTab] = useState<MainTab>('run');
  const [search, setSearch] = useState('');
  const [category, setCategory] = useState('all');
  const [selectedTaskRef, setSelectedTaskRef] = useState('');
  const [showCustomForm, setShowCustomForm] = useState(false);

  const [judgeEnabled, setJudgeEnabled] = useState(true);
  const [judgeThreshold, setJudgeThreshold] = useState('3.5');
  const [runLabel, setRunLabel] = useState('');
  const [running, setRunning] = useState(false);
  const [runError, setRunError] = useState('');
  const [currentRun, setCurrentRun] = useState<RunRecord | null>(null);
  const [inspecting, setInspecting] = useState(false);

  const loadTasks = async (nextSelectedRef?: string) => {
    const data: TasksResponse = await workbenchApi.listTasks();
    setTasks(data.tasks);
    setTiers(data.tiers || {});
    if (data.suites) setSuites(data.suites);
    setSelectedTaskRef((current) => {
      if (nextSelectedRef) return nextSelectedRef;
      if (current && data.tasks.some((task) => taskRef(task) === current)) return current;
      const fallback = pickDefaultTask(data.tasks);
      return fallback ? taskRef(fallback) : '';
    });
  };

  const useSuite = async (suiteId: string) => {
    setSuiteFilter(suiteId);
    setCategory('all');
    setSearch('');
    setTab('run');
    setRunError('');
    const data: TasksResponse = await workbenchApi.listTasks();
    setTasks(data.tasks);
    if (data.suites) setSuites(data.suites);
    const suiteTasks = data.tasks.filter((task) => (task.suite || 'custom') === suiteId);
    const first = pickDefaultTask(suiteTasks);
    setSelectedTaskRef(first ? taskRef(first) : '');
    setCurrentRun(null);
  };

  const refreshRuns = async () => {
    const data = await workbenchApi.listRuns();
    setRuns(data.runs);
  };

  const refreshAgents = async () => {
    const data = await workbenchApi.listAgents();
    setAgents(data.agents);
    setSelectedAgentId((current) => {
      if (data.agents.some((agent) => agent.id === current)) return current;
      return data.agents[0]?.id || '';
    });
  };

  const refreshBatches = async () => {
    const data = await workbenchApi.listBatches();
    setBatches(data.batches);
  };

  const selectBatch = async (batchId: string) => {
    setTab('batch');
    setBatchError('');
    try {
      const job = await workbenchApi.getBatch(batchId);
      setSelectedBatch(job);
    } catch (err) {
      setBatchError(errorMessage(err));
    }
  };

  const startBatch = async (suiteId: string, tier?: string) => {
    setBatchError('');
    setTab('batch');
    if (!selectedAgent) {
      setBatchError('Connect an agent in the Agents tab before running a batch.');
      return;
    }
    const suite = suites.find((item) => item.id === suiteId);
    if (!suite) {
      setBatchError('Suite not found. Refresh and try again.');
      return;
    }
    const count = tier
      ? Array.isArray(suite.tiers?.[tier])
        ? suite.tiers[tier].length
        : 0
      : suite.task_count;
    const message = `Run ${count} task${count === 1 ? '' : 's'} sequentially against ${selectedAgent.name}? Live agent calls and judge costs apply.`;
    if (!window.confirm(message)) return;
    const threshold = Number(judgeThreshold);
    if (!Number.isFinite(threshold) || threshold < 1 || threshold > 5) {
      setBatchError('Judge threshold must be between 1.0 and 5.0.');
      return;
    }
    const useJudge = judgeEnabled && Boolean(config?.judge_available) && Boolean(suite.has_judge);
    try {
      const job = await workbenchApi.startBatch({
        suite: suite.id,
        agent_id: selectedAgent.id,
        judge: useJudge,
        judge_threshold: threshold,
        tier: tier || undefined,
        label: `${suite.name} ? ${tier || 'all tasks'}`,
      });
      setSelectedBatch(job);
      await refreshBatches();
    } catch (err) {
      setBatchError(errorMessage(err));
    }
  };

  const cancelBatch = async (batchId: string) => {
    try {
      await workbenchApi.cancelBatch(batchId);
      const job = await workbenchApi.getBatch(batchId);
      setSelectedBatch(job);
      await refreshBatches();
    } catch (err) {
      setBatchError(errorMessage(err));
    }
  };

  const deleteBatch = async (batchId: string) => {
    if (!window.confirm('Delete this batch record? Individual task runs remain in history.')) return;
    try {
      await workbenchApi.deleteBatch(batchId);
      if (selectedBatch?.id === batchId) setSelectedBatch(null);
      await refreshBatches();
    } catch (err) {
      setBatchError(errorMessage(err));
    }
  };

  useEffect(() => {
    let cancelled = false;
    (async () => {
      try {
        const [configData, tasksData, runsData, agentsData, batchesData] = await Promise.all([
          workbenchApi.getConfig(),
          workbenchApi.listTasks(),
          workbenchApi.listRuns(),
          workbenchApi.listAgents(),
          workbenchApi.listBatches(),
        ]);
        if (cancelled) return;
        setConfig(configData);
        setJudgeEnabled(configData.judge_available);
        setTasks(tasksData.tasks);
        setTiers(tasksData.tiers || {});
        setSuites(tasksData.suites || []);
        setRuns(runsData.runs);
        setAgents(agentsData.agents);
        setBatches(batchesData.batches);
        const initialAgent = agentsData.agents[0]?.id || '';
        setSelectedAgentId(initialAgent);
        const initial = pickDefaultTask(tasksData.tasks);
        setSelectedTaskRef(initial ? taskRef(initial) : '');
      } catch (err) {
        if (!cancelled) setLoadError(errorMessage(err));
      } finally {
        if (!cancelled) setLoading(false);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, []);

  useEffect(() => {
    if (!selectedBatch) return;
    if (selectedBatch.status !== 'queued' && selectedBatch.status !== 'running') return;
    let cancelled = false;
    const timer = window.setInterval(async () => {
      try {
        const latest = await workbenchApi.getBatch(selectedBatch.id);
        if (cancelled) return;
        setSelectedBatch(latest);
        if (latest.status !== 'queued' && latest.status !== 'running') {
          await refreshBatches();
          await refreshRuns();
        }
      } catch {
        // Ignore transient polling errors; the next tick retries.
      }
    }, 1500);
    return () => {
      cancelled = true;
      window.clearInterval(timer);
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [selectedBatch?.id, selectedBatch?.status]);

  const categories = useMemo(() => {
    const values = new Set<string>();
    for (const task of tasks) {
      const value = String(task.metadata?.category || 'other');
      values.add(value);
    }
    return Array.from(values).sort();
  }, [tasks]);

  const filteredTasks = useMemo(() => {
    const needle = search.trim().toLowerCase();
    return tasks.filter((task) => {
      if (suiteFilter === 'custom') {
        if (!task.custom) return false;
      } else if (suiteFilter !== 'all' && (task.suite || 'custom') !== suiteFilter) {
        return false;
      }
      const taskCategory = String(task.metadata?.category || 'other');
      if (category !== 'all' && taskCategory !== category) return false;
      if (!needle) return true;
      const haystack = [
        task.id,
        task.message,
        ...(task.turns || []),
        taskCategory,
        ...task.tier_tags,
      ]
        .join(' ')
        .toLowerCase();
      return haystack.includes(needle);
    });
  }, [tasks, search, category, suiteFilter]);

  const selectedTask = tasks.find((task) => taskRef(task) === selectedTaskRef) || null;
  const selectedSuite =
    (selectedTask ? suites.find((suite) => suite.id === (selectedTask.suite || 'custom')) : null) ||
    null;
  const selectedAgent =
    agents.find((agent) => agent.id === selectedAgentId) || agents[0] || null;
  const judgeAvailable = Boolean(config?.judge_available) && Boolean(selectedSuite?.has_judge);
  const judgeActive = judgeEnabled && judgeAvailable;

  const selectTask = (ref: string) => {
    const task = tasks.find((item) => taskRef(item) === ref) || null;
    setSelectedTaskRef(ref);
    setTab('run');
    setRunError('');
    if (
      currentRun &&
      task &&
      (currentRun.task_id !== task.id ||
        (currentRun.task_suite && currentRun.task_suite !== (task.suite || 'custom')))
    ) {
      setCurrentRun(null);
    }
  };

  const runSelectedTask = async () => {
    if (!selectedTask || running) return;
    if (!selectedAgent) {
      setRunError('Connect an agent in the Agents tab before running a task.');
      return;
    }
    const threshold = Number(judgeThreshold);
    const useJudge = judgeActive;
    if (useJudge && (!Number.isFinite(threshold) || threshold < 1 || threshold > 5)) {
      setRunError('Judge threshold must be between 1.0 and 5.0.');
      return;
    }
    setRunning(true);
    setRunError('');
    try {
      const record = await workbenchApi.runTask({
        task_id: selectedTask.id,
        suite: selectedTask.suite || 'custom',
        agent_id: selectedAgent.id,
        judge: useJudge,
        judge_threshold: useJudge ? threshold : 3.5,
        label: runLabel.trim() || undefined,
      });
      setCurrentRun(record);
      setRunLabel('');
      await refreshRuns();
    } catch (err) {
      setRunError(errorMessage(err));
    } finally {
      setRunning(false);
    }
  };

  const inspectRun = async (runId: string) => {
    setInspecting(true);
    setRunError('');
    try {
      const record = await workbenchApi.getRun(runId);
      setCurrentRun(record);
      if (record.agent_id && agents.some((agent) => agent.id === record.agent_id)) {
        setSelectedAgentId(record.agent_id);
      }
      const recordSuite = record.task_suite || record.suite || 'custom';
      const matching =
        tasks.find(
          (task) => task.id === record.task_id && (task.suite || 'custom') === recordSuite
        ) || tasks.find((task) => task.id === record.task_id);
      if (matching) {
        setSelectedTaskRef(taskRef(matching));
      }
      setTab('run');
    } catch (err) {
      setRunError(errorMessage(err));
    } finally {
      setInspecting(false);
    }
  };

  const deleteRun = async (runId: string) => {
    if (!window.confirm('Delete this saved run?')) return;
    try {
      await workbenchApi.deleteRun(runId);
      if (currentRun?.id === runId) setCurrentRun(null);
      await refreshRuns();
    } catch (err) {
      setRunError(errorMessage(err));
    }
  };

  const deleteCustomTask = async (task: WorkbenchTask) => {
    if (!task.custom) return;
    if (!window.confirm(`Delete custom task "${task.id}"?`)) return;
    try {
      await workbenchApi.deleteTask(task.id);
      const nextTasks = tasks.filter((item) => taskRef(item) !== taskRef(task));
      if (selectedTaskRef === taskRef(task)) {
        const fallback = pickDefaultTask(nextTasks);
        setSelectedTaskRef(fallback ? taskRef(fallback) : '');
      }
      await loadTasks();
    } catch (err) {
      setRunError(errorMessage(err));
    }
  };

  if (loading) {
    return (
      <div className="app-shell center-screen">
        <div className="spinner" />
        <p>Loading tasks and saved runs…</p>
      </div>
    );
  }

  return (
    <div className="app-shell">
      <header className="topbar">
        <div>
          <div className="eyebrow">Verdict eval harness</div>
          <h1>Verdict Eval Workbench</h1>
          <p className="subtitle">
            Connect an agent API, import a suite, run tasks live, inspect traces/metrics/judge scores,
            then compare versions.
          </p>
        </div>
        <div className="topbar-status">
          {config && (
            <>
              <span className={`pill ${config.judge_available ? 'pill-pass' : 'pill-neutral'}`}>
                judge {config.judge_available ? 'ready' : 'unavailable'}
              </span>
              <span className={`pill ${config.durable ? 'pill-pass' : 'pill-neutral'}`}>
                storage {config.storage}
                {config.durable ? ' (durable)' : ' (local)'}
              </span>
              <span className="summary-chip">
                {config.limits.runs_per_hour_per_ip} runs/hour · {config.limits.max_concurrent_runs} concurrent
              </span>
              <span className="summary-chip source-chip">
                {selectedAgent?.base_url || 'No agent selected'}
              </span>
            </>
          )}
        </div>
      </header>

      {loadError && (
        <div className="error-box banner-error">
          {loadError} Check that the Workbench API is running and VITE_WORKBENCH_API_URL points at it.
        </div>
      )}

      <div className="workspace">
        <aside className="sidebar">
          <div className="sidebar-head">
            <div>
              <h2>Tasks</h2>
              <span className="muted small">{filteredTasks.length} of {tasks.length}</span>
            </div>
            <button className="primary-button compact" onClick={() => setShowCustomForm(true)}>
              + Custom
            </button>
          </div>
          <input
            className="search-input"
            value={search}
            onChange={(event) => setSearch(event.target.value)}
            placeholder="Search id, prompt, category…"
          />
          <select
            className="filter-select"
            value={suiteFilter}
            onChange={(event) => setSuiteFilter(event.target.value)}
          >
            <option value="all">All suites</option>
            {suites.map((suite) => (
              <option key={suite.id} value={suite.id}>
                {suite.name} ({suite.task_count})
              </option>
            ))}
            <option value="custom">Custom tasks</option>
          </select>
          <select
            className="filter-select"
            value={category}
            onChange={(event) => setCategory(event.target.value)}
          >
            <option value="all">All categories</option>
            {categories.map((value) => (
              <option key={value} value={value}>
                {value}
              </option>
            ))}
          </select>
          <div className="task-list">
            {filteredTasks.map((task) => {
              const taskCategory = String(task.metadata?.category || 'other');
              return (
                <div
                  key={taskRef(task)}
                  className={`task-item ${taskRef(task) === selectedTaskRef ? 'selected' : ''}`}
                  onClick={() => selectTask(taskRef(task))}
                  role="button"
                  tabIndex={0}
                  onKeyDown={(event) => {
                    if (event.key === 'Enter' || event.key === ' ') selectTask(taskRef(task));
                  }}
                >
                  <div className="task-item-top">
                    <strong>{task.id}</strong>
                    <div className="task-badges">
                      {task.custom && <span className="chip chip-custom">custom</span>}
                      {task.imported && <span className="chip">{task.suite}</span>}
                      {task.metadata?.public_sample === true && (
                        <span className="chip chip-showcase">showcase</span>
                      )}
                      {task.tier_tags.includes('smoke') && <span className="chip">smoke</span>}
                    </div>
                  </div>
                  <div className="task-preview">
                    {task.turns?.length ? `${task.turns.length} turns · ${task.turns[0]}` : task.message}
                  </div>
                  <div className="task-item-bottom">
                    <span className="chip">{taskCategory}</span>
                    {task.custom && (
                      <button
                        className="tiny-button danger"
                        onClick={(event) => {
                          event.stopPropagation();
                          void deleteCustomTask(task);
                        }}
                      >
                        delete
                      </button>
                    )}
                  </div>
                </div>
              );
            })}
            {filteredTasks.length === 0 && (
              <div className="empty-note">No tasks match this filter.</div>
            )}
          </div>
          {Object.keys(tiers).length > 0 && (
            <div className="sidebar-foot muted small">
              Tiers: {Object.entries(tiers).map(([name, ids]) => `${name} (${ids.length})`).join(', ')}
            </div>
          )}
        </aside>

        <main className="main-panel">
          <nav className="main-tabs">
            <button className={tab === 'run' ? 'main-tab active' : 'main-tab'} onClick={() => setTab('run')}>
              Run & inspect
            </button>
            <button
              className={tab === 'history' ? 'main-tab active' : 'main-tab'}
              onClick={() => {
                setTab('history');
                void refreshRuns();
              }}
            >
              History ({runs.length})
            </button>
            <button
              className={tab === 'compare' ? 'main-tab active' : 'main-tab'}
              onClick={() => {
                setTab('compare');
                void refreshRuns();
              }}
            >
              Compare
            </button>
            <button
              className={tab === 'agents' ? 'main-tab active' : 'main-tab'}
              onClick={() => setTab('agents')}
            >
              Agents ({agents.length})
            </button>
            <button
              className={tab === 'suites' ? 'main-tab active' : 'main-tab'}
              onClick={() => setTab('suites')}
            >
              Suites ({suites.length})
            </button>
            <button
              className={tab === 'batch' ? 'main-tab active' : 'main-tab'}
              onClick={() => {
                setTab('batch');
                void refreshBatches();
              }}
            >
              Batch ({batches.length})
            </button>
          </nav>

          {tab === 'run' && (
            <>
              {selectedTask ? (
                <section className="panel task-panel">
                  <div className="task-panel-head">
                    <div>
                      <div className="eyebrow">
                        {selectedTask.custom
                          ? 'Custom task'
                          : `${selectedSuite?.name || selectedTask.suite} task`}
                      </div>
                      <h2>{selectedTask.id}</h2>
                      <div className="meta-line">
                        <span>suite: {selectedTask.suite || 'custom'}</span>
                        <span>category: {String(selectedTask.metadata?.category || 'other')}</span>
                        {selectedTask.metadata?.public_sample !== undefined && (
                          <span>
                            split: {selectedTask.metadata?.public_sample === true ? 'showcase' : 'held-out'}
                          </span>
                        )}
                        {selectedTask.tier_tags.length > 0 && (
                          <span>tiers: {selectedTask.tier_tags.join(', ')}</span>
                        )}
                      </div>
                    </div>
                    <div className="expected-box">
                      <span className="muted small">Expected checks</span>
                      <ExpectedChips task={selectedTask} />
                    </div>
                  </div>
                  <PromptBlock task={selectedTask} />

                  <div className="run-controls">
                    <label className="inline-label">
                      <span>agent</span>
                      <select
                        value={selectedAgent?.id || ''}
                        onChange={(event) => setSelectedAgentId(event.target.value)}
                        disabled={agents.length === 0}
                      >
                        {agents.length === 0 && <option value="">No agents connected</option>}
                        {agents.map((agent) => (
                          <option key={agent.id} value={agent.id}>
                            {agent.name}
                          </option>
                        ))}
                      </select>
                    </label>
                    <label className="checkbox-label">
                      <input
                        type="checkbox"
                        checked={judgeActive}
                        disabled={!judgeAvailable}
                        onChange={(event) => setJudgeEnabled(event.target.checked)}
                      />
                      <span>
                        LLM judge
                        {config && !config.judge_available
                          ? ' (server key missing)'
                          : judgeAvailable
                            ? ' (suite rubric)'
                            : ' (suite has no judge)'}
                      </span>
                    </label>
                    {judgeActive && (
                      <label className="inline-label">
                        <span>threshold</span>
                        <input
                          className="threshold-input"
                          type="number"
                          min={1}
                          max={5}
                          step={0.1}
                          value={judgeThreshold}
                          onChange={(event) => setJudgeThreshold(event.target.value)}
                        />
                      </label>
                    )}
                    <input
                      className="label-input"
                      value={runLabel}
                      onChange={(event) => setRunLabel(event.target.value)}
                      placeholder="Run label (optional, e.g. prompt-v2)"
                    />
                    <button
                      className="primary-button run-button"
                      onClick={() => void runSelectedTask()}
                      disabled={running || inspecting || !selectedAgent}
                    >
                      {running ? 'Running live…' : 'Run task live'}
                    </button>
                  </div>
                  {config && (
                    <div className="muted small">
                      {selectedAgent
                        ? `POSTs task JSON to ${selectedAgent.base_url} (${selectedAgent.stream ? 'SSE stream' : 'JSON response'}) and scores the response with declarative checks${judgeAvailable ? ' plus the suite judge rubric' : ''}.`
                        : 'Connect an agent in the Agents tab, then run tasks against your imported suites.'}
                    </div>
                  )}
                </section>
              ) : (
                <div className="panel empty-panel">
                  <p>Select a task from the sidebar or add a custom task.</p>
                </div>
              )}

              {runError && <div className="error-box">{runError}</div>}

              {running && (
                <div className="panel running-panel">
                  <div className="spinner" />
                  <div>
                    <strong>Running {selectedTask?.id} with {selectedAgent?.name || 'agent'}...</strong>
                    <p className="muted small">
                      {`The agent is responding; ${judgeActive ? 'the judge will score the output' : 'declarative checks will run'} when it returns.`}
                    </p>
                  </div>
                </div>
              )}

              {inspecting && (
                <div className="panel running-panel">
                  <div className="spinner" />
                  <strong>Loading saved run…</strong>
                </div>
              )}

              {currentRun && !running && <RunDetail run={currentRun} />}

              {!currentRun && !running && !inspecting && selectedTask && (
                <div className="panel empty-panel">
                  <h3>Ready to evaluate {selectedTask.id}</h3>
                  <p className="muted">
                    Run it live to capture a Verdict trace, deterministic checks, and judge rubric for this task.
                  </p>
                </div>
              )}
            </>
          )}

          {tab === 'history' && (
            <section className="panel">
              <div className="panel-heading">
                <h3>Saved runs</h3>
                <button className="secondary-button compact" onClick={() => void refreshRuns()}>
                  Refresh
                </button>
              </div>
              {runs.length === 0 ? (
                <div className="empty-note">No runs yet. Run a task to save the first one.</div>
              ) : (
                <div className="history-list">
                  {runs.map((run) => (
                    <div key={run.id} className="history-card">
                      <div className="history-main">
                        <div className="history-top">
                          <span className={`pill ${run.summary?.passed ? 'pill-pass' : 'pill-fail'}`}>
                            {run.summary?.passed ? 'pass' : 'fail'}
                          </span>
                          <strong>{run.label}</strong>
                          <span className="chip">{run.task_id}</span>
                          {run.task_suite && <span className="chip">{run.task_suite}</span>}
                          {run.batch_id && <span className="chip">batch</span>}
                          <span className="chip">{run.agent_name || run.agent_id || 'agent'}</span>
                        </div>
                        <div className="meta-line">
                          <span>{formatDate(run.created_at)}</span>
                          <span>deterministic {run.summary?.deterministic_passed_count}/{run.summary?.deterministic_total}</span>
                          {run.judge && <span>judge {formatScore(run.summary?.judge_score_5)}</span>}
                          <span>{formatMs(run.summary?.latency_ms)}</span>
                        </div>
                        <div className="history-prompt">{run.task_prompt}</div>
                      </div>
                      <div className="agent-actions">
                        <button
                          className="secondary-button compact"
                          onClick={() => void inspectRun(run.id)}
                        >
                          Inspect
                        </button>
                        <button
                          className="secondary-button compact danger"
                          onClick={() => void deleteRun(run.id)}
                        >
                          Delete
                        </button>
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </section>
          )}

          {tab === 'compare' && <CompareView runs={runs} onInspect={(id) => void inspectRun(id)} />}

          {tab === 'agents' && (
            <AgentsPanel
              agents={agents}
              onAgentsChanged={refreshAgents}
              onSelectAgent={(agentId) => {
                setSelectedAgentId(agentId);
                setTab('run');
                setRunError('');
              }}
            />
          )}

          {tab === 'suites' && (
            <SuitesPanel
              suites={suites}
              onChanged={async () => {
                await loadTasks();
              }}
              onUseSuite={useSuite}
              onRunBatch={startBatch}
            />
          )}

          {tab === 'batch' && (
            <BatchPanel
              batches={batches}
              selectedBatch={selectedBatch}
              error={batchError}
              onSelectBatch={selectBatch}
              onCancel={cancelBatch}
              onDelete={deleteBatch}
              onInspectRun={(runId) => void inspectRun(runId)}
              onRefresh={refreshBatches}
            />
          )}
        </main>
      </div>

      {showCustomForm && (
        <CustomTaskModal
          onClose={() => setShowCustomForm(false)}
          onCreated={(task) => {
            setShowCustomForm(false);
            setTasks((current) => [...current, task]);
            const ref = taskRef(task);
            setSelectedTaskRef(ref);
            setCurrentRun(null);
            setTab('run');
            setSuiteFilter('custom');
            void loadTasks(ref);
          }}
        />
      )}
    </div>
  );
}
