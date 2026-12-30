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
        <p>Loading tasks and saved runs...</p>
      </div>
    );
  }

  return (
    <div className="app-shell">
      <header className="topbar">
        <div className="brand-lockup">
          <div className="brand-mark" aria-hidden="true">V</div>
          <div>
            <div className="eyebrow">Agent Evaluation Harness</div>
            <h1>Verdict Workbench</h1>
            <p className="subtitle">
              Connect an agent, import a suite, run live, inspect traces and judge scores, then compare versions.
            </p>
          </div>
        </div>
        <div className="topbar-status">
          {config && (
            <div className="status-cluster">
              <span className={`status-badge ${config.judge_available ? 'status-ok' : 'status-neutral'}`}>
                <span className="status-dot" />
                Judge {config.judge_available ? 'Ready' : 'Unavailable'}
              </span>
              <span className={`status-badge ${config.durable ? 'status-ok' : 'status-neutral'}`}>
                <span className="status-dot" />
                Storage {config.storage === 'postgres' ? 'Postgres' : 'SQLite'} {'\u00b7'} {config.durable ? 'Durable' : 'Local'}
              </span>
            </div>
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
              + New Task
            </button>
          </div>
          <input
            className="search-input"
            value={search}
            onChange={(event) => setSearch(event.target.value)}
            placeholder="Search tasks, prompts, categories..."
          />
          <select
            className="filter-select"
            value={suiteFilter}
            onChange={(event) => setSuiteFilter(event.target.value)}
          >
            <option value="all">All Suites</option>
            {suites.map((suite) => (
              <option key={suite.id} value={suite.id}>
                {suite.name} ({suite.task_count})
              </option>
            ))}
            <option value="custom">Custom Tasks</option>
          </select>
          <select
            className="filter-select"
            value={category}
            onChange={(event) => setCategory(event.target.value)}
          >
            <option value="all">All Categories</option>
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
                    <strong className="mono">{task.id}</strong>
                    <div className="task-badges">
                      {task.custom && <span className="badge badge-accent">Custom</span>}
                      {task.metadata?.public_sample === true && (
                        <span className="badge badge-accent">Showcase</span>
                      )}
                      {task.tier_tags.includes('smoke') && <span className="badge">Smoke</span>}
                    </div>
                  </div>
                  <div className="task-preview">
                    {task.turns?.length ? `${task.turns.length} turns · ${task.turns[0]}` : task.message}
                  </div>
                  <div className="task-item-bottom">
                    <span className="meta-text">
                      {task.imported ? `${task.suite} · ${taskCategory}` : taskCategory}
                    </span>
                    {task.custom && (
                      <button
                        className="tiny-button danger"
                        onClick={(event) => {
                          event.stopPropagation();
                          void deleteCustomTask(task);
                        }}
                      >
                        Delete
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
          {config && (
            <div className="sidebar-foot muted small">
              {config.limits.runs_per_hour_per_ip} runs/hour {'·'} {config.limits.max_concurrent_runs} concurrent
              {Object.keys(tiers).length > 0
                ? ` · Tiers: ${Object.entries(tiers).map(([name, ids]) => `${name} (${ids.length})`).join(', ')}`
                : ''}
            </div>
          )}
        </aside>

        <main className="main-panel">
          <nav className="main-tabs">
            <button className={tab === 'run' ? 'main-tab active' : 'main-tab'} onClick={() => setTab('run')}>
              Run & Inspect
            </button>
            <button
              className={tab === 'history' ? 'main-tab active' : 'main-tab'}
              onClick={() => {
                setTab('history');
                void refreshRuns();
              }}
            >
              History <span className="tab-count">{runs.length}</span>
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
              Agents <span className="tab-count">{agents.length}</span>
            </button>
            <button
              className={tab === 'suites' ? 'main-tab active' : 'main-tab'}
              onClick={() => setTab('suites')}
            >
              Suites <span className="tab-count">{suites.length}</span>
            </button>
            <button
              className={tab === 'batch' ? 'main-tab active' : 'main-tab'}
              onClick={() => {
                setTab('batch');
                void refreshBatches();
              }}
            >
              Batch <span className="tab-count">{batches.length}</span>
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
                          ? 'Custom Task'
                          : `${selectedSuite?.name || selectedTask.suite} Task`}
                      </div>
                      <h2 className="mono">{selectedTask.id}</h2>
                      <div className="meta-line">
                        <span>Suite <strong>{selectedTask.suite || 'custom'}</strong></span>
                        <span>Category <strong>{String(selectedTask.metadata?.category || 'other')}</strong></span>
                        {selectedTask.metadata?.public_sample !== undefined && (
                          <span>
                            Split{' '}
                            <strong>
                              {selectedTask.metadata?.public_sample === true ? 'Showcase' : 'Held-out'}
                            </strong>
                          </span>
                        )}
                        {selectedTask.tier_tags.length > 0 && (
                          <span>Tiers <strong>{selectedTask.tier_tags.join(', ')}</strong></span>
                        )}
                      </div>
                    </div>
                    <div className="expected-box">
                      <span className="muted small">Expected Checks</span>
                      <ExpectedChips task={selectedTask} />
                    </div>
                  </div>
                  <PromptBlock task={selectedTask} />

                  <div className="run-config">
                    <label className="run-field">
                      <span>Agent</span>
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
                    <label className="run-field">
                      <span>Scoring</span>
                      <span className="checkbox-inline">
                        <input
                          type="checkbox"
                          checked={judgeActive}
                          disabled={!judgeAvailable}
                          onChange={(event) => setJudgeEnabled(event.target.checked)}
                        />
                        <span>
                          LLM Judge
                          {config && !config.judge_available
                            ? ' (server key missing)'
                            : judgeAvailable
                              ? ' (suite rubric)'
                              : ' (suite has no judge)'}
                        </span>
                      </span>
                    </label>
                    {judgeActive && (
                      <label className="run-field run-field-threshold">
                        <span>Threshold</span>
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
                    <label className="run-field run-field-grow">
                      <span>Run Label</span>
                      <input
                        className="label-input"
                        value={runLabel}
                        onChange={(event) => setRunLabel(event.target.value)}
                        placeholder="Optional label (e.g. prompt-v2)"
                      />
                    </label>
                    <button
                      className="primary-button run-button"
                      onClick={() => void runSelectedTask()}
                      disabled={running || inspecting || !selectedAgent}
                    >
                      {running ? 'Running...' : 'Run Task'}
                    </button>
                  </div>
                  {config && (
                    <div className="muted small">
                      {selectedAgent
                        ? `Sends task JSON to ${selectedAgent.base_url} (${selectedAgent.stream ? 'SSE stream' : 'JSON response'}) and scores the response with declarative checks${judgeAvailable ? ' plus the suite judge rubric' : ''}.`
                        : 'Connect an agent in the Agents tab to run tasks from your imported suites.'}
                    </div>
                  )}
                </section>
              ) : tasks.length === 0 ? (
                <div className="panel empty-panel onboarding">
                  <div className="onboarding-head">
                    <div className="eyebrow">Get Started</div>
                    <h2>Evaluate your first agent in three steps</h2>
                    <p className="muted">
                      Connect an HTTP agent, import a suite, then run a task live and inspect the trace,
                      deterministic checks, and judge rubric.
                    </p>
                  </div>
                  <div className="onboarding-steps">
                    <div className="onboarding-step">
                      <span className="step-number">1</span>
                      <h3>Connect an Agent</h3>
                      <p className="muted small">
                        Add an endpoint URL and API key, then choose JSON or SSE streaming.
                      </p>
                      <button className="primary-button compact" onClick={() => setTab('agents')}>
                        Open Agents
                      </button>
                    </div>
                    <div className="onboarding-step">
                      <span className="step-number">2</span>
                      <h3>Import a Suite</h3>
                      <p className="muted small">
                        Upload suite JSON with tasks, declarative checks, tiers, and an optional judge rubric.
                      </p>
                      <button className="primary-button compact" onClick={() => setTab('suites')}>
                        Open Suites
                      </button>
                    </div>
                    <div className="onboarding-step">
                      <span className="step-number">3</span>
                      <h3>Run &amp; Inspect</h3>
                      <p className="muted small">
                        Run a task live, inspect traces, metrics and judge scores, then compare versions.
                      </p>
                      <button className="secondary-button compact" onClick={() => setTab('suites')}>
                        View Suites
                      </button>
                    </div>
                  </div>
                </div>
              ) : (
                <div className="panel empty-panel">
                  <p>Select a task from the sidebar or create a custom task.</p>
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
                  <strong>Loading saved run...</strong>
                </div>
              )}

              {currentRun && !running && <RunDetail run={currentRun} />}

              {!currentRun && !running && !inspecting && selectedTask && (
                <div className="panel empty-panel">
                  <h3>Ready to Evaluate {selectedTask.id}</h3>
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
                <h3>Saved Runs</h3>
                <button className="secondary-button compact" onClick={() => void refreshRuns()}>
                  Refresh
                </button>
              </div>
              {runs.length === 0 ? (
                <div className="empty-note">No runs yet. Run a task to save the first result.</div>
              ) : (
                <div className="history-list">
                  {runs.map((run) => (
                    <div key={run.id} className="history-card">
                      <div className="history-main">
                        <div className="history-top">
                          <span className={`pill ${run.summary?.passed ? 'pill-pass' : 'pill-fail'}`}>
                            {run.summary?.passed ? 'Pass' : 'Fail'}
                          </span>
                          <strong>{run.label}</strong>
                          <span className="chip mono">{run.task_id}</span>
                          {run.task_suite && <span className="meta-text">{run.task_suite}</span>}
                          {run.batch_id && <span className="badge badge-accent">Batch</span>}
                          <span className="meta-text">{run.agent_name || run.agent_id || 'agent'}</span>
                        </div>
                        <div className="meta-line">
                          <span>{formatDate(run.created_at)}</span>
                          <span>Deterministic {run.summary?.deterministic_passed_count}/{run.summary?.deterministic_total}</span>
                          {run.judge && <span>Judge {formatScore(run.summary?.judge_score_5)}</span>}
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
