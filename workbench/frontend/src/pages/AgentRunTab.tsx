import { useEffect, useMemo, useState } from 'react';
import { Link, useNavigate, useSearchParams } from 'react-router-dom';
import { workbenchApi } from '../api';
import type { AgentInfo, ConfigResponse, RunRecord, SuiteInfo, WorkbenchTask } from '../types';
import { RunDetail } from '../components/RunDetail';
import { ExpectedChips, PromptBlock } from '../components/TaskPieces';
import { errorMessage, pickDefaultTask, taskRef } from '../utils';

export function AgentRunTab({
  agent,
  config,
}: {
  agent: AgentInfo;
  config: ConfigResponse | null;
}) {
  const navigate = useNavigate();
  const [searchParams, setSearchParams] = useSearchParams();
  const taskParam = searchParams.get('task');
  const runParam = searchParams.get('run');

  const [tasks, setTasks] = useState<WorkbenchTask[]>([]);
  const [suites, setSuites] = useState<SuiteInfo[]>([]);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState('');
  const [selectedTaskRef, setSelectedTaskRef] = useState('');
  const [search, setSearch] = useState('');
  const [suiteFilter, setSuiteFilter] = useState('all');
  const [category, setCategory] = useState('all');

  const [judgeEnabled, setJudgeEnabled] = useState(true);
  const [judgeThreshold, setJudgeThreshold] = useState('3.5');
  const [runLabel, setRunLabel] = useState('');
  const [running, setRunning] = useState(false);
  const [runError, setRunError] = useState('');
  const [currentRun, setCurrentRun] = useState<RunRecord | null>(null);
  const [inspecting, setInspecting] = useState(false);

  useEffect(() => {
    setJudgeEnabled(Boolean(config?.judge_available));
  }, [config?.judge_available]);

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    (async () => {
      try {
        const data = await workbenchApi.listTasks(agent.id);
        if (cancelled) return;
        setTasks(data.tasks);
        setSuites(data.suites || []);
        setLoadError('');
        const requested = taskParam ? data.tasks.find((task) => taskRef(task) === taskParam) : null;
        if (requested) {
          setSelectedTaskRef(taskRef(requested));
        } else if (!runParam) {
          const initial = pickDefaultTask(data.tasks);
          setSelectedTaskRef(initial ? taskRef(initial) : '');
        }
      } catch (err) {
        if (!cancelled) setLoadError(errorMessage(err));
      } finally {
        if (!cancelled) setLoading(false);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [agent.id, taskParam, runParam]);

  useEffect(() => {
    if (!runParam) return;
    let cancelled = false;
    setInspecting(true);
    setRunError('');
    workbenchApi
      .getRun(runParam)
      .then((record) => {
        if (!cancelled) setCurrentRun(record);
      })
      .catch((err) => {
        if (!cancelled) setRunError(errorMessage(err));
      })
      .finally(() => {
        if (!cancelled) setInspecting(false);
      });
    return () => {
      cancelled = true;
    };
  }, [runParam]);

  useEffect(() => {
    if (!currentRun) return;
    const recordSuite = currentRun.task_suite || currentRun.suite || 'custom';
    const matching =
      tasks.find(
        (task) => task.id === currentRun.task_id && (task.suite || 'custom') === recordSuite
      ) || tasks.find((task) => task.id === currentRun.task_id);
    if (matching) setSelectedTaskRef(taskRef(matching));
  }, [currentRun, tasks]);

  const categories = useMemo(() => {
    const values = new Set<string>();
    for (const task of tasks) values.add(String(task.metadata?.category || 'other'));
    return Array.from(values).sort();
  }, [tasks]);

  const filteredTasks = useMemo(() => {
    const needle = search.trim().toLowerCase();
    return tasks.filter((task) => {
      if (suiteFilter === 'custom') {
        if (!task.custom) return false;
      } else if (suiteFilter !== 'all' && task.suite !== suiteFilter) {
        return false;
      }
      const taskCategory = String(task.metadata?.category || 'other');
      if (category !== 'all' && taskCategory !== category) return false;
      if (!needle) return true;
      const haystack = [task.id, task.message, ...(task.turns || []), taskCategory, ...task.tier_tags]
        .join(' ')
        .toLowerCase();
      return haystack.includes(needle);
    });
  }, [tasks, search, suiteFilter, category]);

  const selectedTask = tasks.find((task) => taskRef(task) === selectedTaskRef) || null;
  const selectedSuite = selectedTask
    ? suites.find((suite) => suite.id === selectedTask.suite) || null
    : null;
  const judgeAvailable = Boolean(config?.judge_available) && Boolean(selectedSuite?.has_judge);
  const judgeActive = judgeEnabled && judgeAvailable;

  const selectTask = (ref: string) => {
    const task = tasks.find((item) => taskRef(item) === ref) || null;
    setSelectedTaskRef(ref);
    setRunError('');
    setSearchParams({ task: ref }, { replace: true });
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
    const threshold = Number(judgeThreshold);
    if (judgeActive && (!Number.isFinite(threshold) || threshold < 1 || threshold > 5)) {
      setRunError('Judge threshold must be between 1.0 and 5.0.');
      return;
    }
    setRunning(true);
    setRunError('');
    try {
      const record = await workbenchApi.runTask({
        task_id: selectedTask.id,
        suite: selectedTask.suite || 'custom',
        agent_id: agent.id,
        judge: judgeActive,
        judge_threshold: judgeActive ? threshold : 3.5,
        label: runLabel.trim() || undefined,
      });
      setCurrentRun(record);
      setRunLabel('');
      setSearchParams({ task: taskRef(selectedTask) }, { replace: true });
    } catch (err) {
      setRunError(errorMessage(err));
    } finally {
      setRunning(false);
    }
  };

  if (loading) {
    return (
      <div className="panel center-screen small-panel">
        <div className="spinner" />
        <p>Loading tasks...</p>
      </div>
    );
  }

  if (tasks.length === 0) {
    return (
      <div className="panel empty-panel onboarding">
        <div className="onboarding-head">
          <div className="eyebrow">No Tasks Yet</div>
          <h2>Add tasks before running a live evaluation</h2>
          <p className="muted">
            Import a suite JSON for <strong>{agent.name}</strong> or create a custom task on the Tasks
            page.
          </p>
          <button
            className="primary-button compact"
            onClick={() => navigate(`/agents/${agent.id}/tasks`)}
          >
            Go to Tasks
          </button>
        </div>
      </div>
    );
  }

  return (
    <div className="run-workspace">
      {loadError && <div className="error-box">{loadError}</div>}
      <aside className="sidebar run-sidebar">
        <div className="sidebar-head">
          <div>
            <h2>Tasks</h2>
            <span className="muted small">
              {filteredTasks.length} of {tasks.length}
            </span>
          </div>
          <Link className="secondary-button compact" to={`/agents/${agent.id}/tasks`}>
            Manage
          </Link>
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
          aria-label="Filter by suite"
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
          aria-label="Filter by category"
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
            const ref = taskRef(task);
            return (
              <div
                key={ref}
                className={`task-item ${ref === selectedTaskRef ? 'selected' : ''}`}
                onClick={() => selectTask(ref)}
                role="button"
                tabIndex={0}
                onKeyDown={(event) => {
                  if (event.key === 'Enter' || event.key === ' ') selectTask(ref);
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
                  {task.turns?.length
                    ? `${task.turns.length} turns · ${task.turns[0]}`
                    : task.message}
                </div>
                <div className="task-item-bottom">
                  <span className="meta-text">
                    {task.custom ? taskCategory : `${task.suite} · ${taskCategory}`}
                  </span>
                </div>
              </div>
            );
          })}
          {filteredTasks.length === 0 && (
            <div className="empty-note">No tasks match these filters.</div>
          )}
        </div>
      </aside>

      <main className="main-panel">
        {selectedTask ? (
          <section className="panel task-panel">
            <div className="task-panel-head">
              <div>
                <div className="eyebrow">
                  {selectedTask.custom ? 'Custom Task' : `${selectedSuite?.name || selectedTask.suite} Task`}
                </div>
                <h2 className="mono">{selectedTask.id}</h2>
                <div className="meta-line">
                  <span>
                    Suite <strong>{selectedTask.suite || 'custom'}</strong>
                  </span>
                  <span>
                    Category <strong>{String(selectedTask.metadata?.category || 'other')}</strong>
                  </span>
                  {selectedTask.metadata?.public_sample !== undefined && (
                    <span>
                      Split{' '}
                      <strong>
                        {selectedTask.metadata?.public_sample === true ? 'Showcase' : 'Held-out'}
                      </strong>
                    </span>
                  )}
                  {selectedTask.tier_tags.length > 0 && (
                    <span>
                      Tiers <strong>{selectedTask.tier_tags.join(', ')}</strong>
                    </span>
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
              <div className="run-field">
                <span>Agent</span>
                <div className="fixed-agent">
                  <strong>{agent.name}</strong>
                  <span className="muted small">{agent.stream ? 'SSE Stream' : 'JSON Response'}</span>
                </div>
              </div>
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
                disabled={running || inspecting}
              >
                {running ? 'Running...' : 'Run Task'}
              </button>
            </div>
            {config && (
              <div className="muted small">
                Sends task JSON to{' '}
                <span className="mono">{agent.base_url}</span> ({agent.stream ? 'SSE Stream' : 'JSON Response'}) and
                scores the response with declarative checks
                {judgeAvailable ? ' plus the suite judge rubric' : ''}.
              </div>
            )}
          </section>
        ) : (
          <div className="panel empty-panel">
            <p>Select a task from the sidebar to run it.</p>
          </div>
        )}

        {runError && <div className="error-box">{runError}</div>}

        {running && (
          <div className="panel running-panel">
            <div className="spinner" />
            <div>
              <strong>
                Running {selectedTask?.id} with {agent.name}...
              </strong>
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

        {currentRun && !running && !inspecting && <RunDetail run={currentRun} />}

        {!currentRun && !running && !inspecting && selectedTask && (
          <div className="panel empty-panel">
            <h3>Ready to Evaluate {selectedTask.id}</h3>
            <p className="muted">
              Run it live to capture a Verdict trace, deterministic checks, and judge rubric for this task.
            </p>
          </div>
        )}
      </main>
    </div>
  );
}
