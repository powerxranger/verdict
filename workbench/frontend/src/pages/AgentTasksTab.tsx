import { useEffect, useMemo, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { workbenchApi } from '../api';
import type { ConfigResponse, AgentInfo, SuiteInfo, TasksResponse, WorkbenchTask } from '../types';
import { SuitesPanel } from '../components/SuitesPanel';
import { Loader } from '../components/Loader';
import { CustomTaskModal } from '../components/CustomTaskModal';
import { errorMessage, pickDefaultTask, taskRef } from '../utils';

export function AgentTasksTab({
  agent,
  config,
  onAgentChanged,
}: {
  agent: AgentInfo;
  config: ConfigResponse | null;
  onAgentChanged: () => Promise<void>;
}) {
  const navigate = useNavigate();
  const [tasks, setTasks] = useState<WorkbenchTask[]>([]);
  const [suites, setSuites] = useState<SuiteInfo[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [search, setSearch] = useState('');
  const [suiteFilter, setSuiteFilter] = useState('all');
  const [category, setCategory] = useState('all');
  const [showCustomForm, setShowCustomForm] = useState(false);
  const [batchJudge, setBatchJudge] = useState(true);
  const [batchThreshold, setBatchThreshold] = useState('3.5');

  const load = async () => {
    try {
      const data: TasksResponse = await workbenchApi.listTasks(agent.id);
      setTasks(data.tasks);
      setSuites(data.suites || []);
      setError('');
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    setLoading(true);
    setSuiteFilter('all');
    setCategory('all');
    setSearch('');
    void load();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [agent.id]);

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

  const openTask = (task: WorkbenchTask) => {
    navigate(`/agents/${agent.id}/run?task=${encodeURIComponent(taskRef(task))}`);
  };

  const refreshAll = async () => {
    await load();
    await onAgentChanged();
  };

  const startBatch = async (suiteId: string, tier?: string) => {
    const suite = suites.find((item) => item.id === suiteId);
    if (!suite) return;
    const count = tier
      ? Array.isArray(suite.tiers?.[tier])
        ? suite.tiers[tier].length
        : 0
      : suite.task_count;
    const ok = window.confirm(
      `Run ${count} task${count === 1 ? '' : 's'} sequentially against ${agent.name}? Live agent calls and judge costs apply.`
    );
    if (!ok) return;
    const threshold = Number(batchThreshold);
    if (!Number.isFinite(threshold) || threshold < 1 || threshold > 5) {
      setError('Judge threshold must be between 1.0 and 5.0.');
      return;
    }
    const useJudge = batchJudge && Boolean(config?.judge_available) && Boolean(suite.has_judge);
    try {
      const job = await workbenchApi.startBatch({
        suite: suite.id,
        agent_id: agent.id,
        judge: useJudge,
        judge_threshold: threshold,
        tier: tier || undefined,
        label: `${suite.name} · ${tier || 'all tasks'}`,
      });
      navigate(`/agents/${agent.id}/batch?batch=${encodeURIComponent(job.id)}`);
    } catch (err) {
      setError(errorMessage(err));
    }
  };

  const deleteCustomTask = async (task: WorkbenchTask) => {
    if (!task.custom) return;
    if (!window.confirm(`Delete custom task "${task.id}"?`)) return;
    try {
      await workbenchApi.deleteTask(task.id);
      await refreshAll();
    } catch (err) {
      setError(errorMessage(err));
    }
  };

  if (loading) {
    return (
      <div className="panel loader-panel">
        <Loader
          variant="panel"
          label="Loading agent tasks"
          detail="Fetching suites, declarative checks, and custom tasks"
        />
      </div>
    );
  }

  return (
    <div className="agent-tab-stack">
      {error && <div className="error-box">{error}</div>}

      <div className="batch-defaults">
        <span className="batch-defaults-label">Batch Defaults</span>
        <label className="checkbox-inline">
          <input
            type="checkbox"
            checked={batchJudge && Boolean(config?.judge_available)}
            disabled={!config?.judge_available}
            onChange={(event) => setBatchJudge(event.target.checked)}
          />
          <span>LLM Judge</span>
        </label>
        {batchJudge && config?.judge_available && (
          <label className="inline-label">
            <span>Threshold</span>
            <input
              className="threshold-input"
              type="number"
              min={1}
              max={5}
              step={0.1}
              value={batchThreshold}
              onChange={(event) => setBatchThreshold(event.target.value)}
            />
          </label>
        )}
        <span className="muted small">Applied when running a batch from suite cards below.</span>
      </div>

      <SuitesPanel
        agentId={agent.id}
        agentName={agent.name}
        suites={suites}
        onChanged={refreshAll}
        onUseSuite={async (suiteId) => {
          const suiteTasks = tasks.filter((task) => task.suite === suiteId);
          const first = pickDefaultTask(suiteTasks);
          if (first) openTask(first);
        }}
        onRunBatch={startBatch}
      />

      <section className="panel">
        <div className="panel-heading">
          <div>
            <div className="eyebrow">Task Library</div>
            <h2>{agent.name} Tasks</h2>
            <p className="muted small">
              All tasks assigned to this agent across its imported suites and custom tasks.
              {tasks.length > 0 && ` ${filteredTasks.length} of ${tasks.length} shown.`}
            </p>
          </div>
          <button className="primary-button compact" onClick={() => setShowCustomForm(true)}>
            + New Task
          </button>
        </div>

        <div className="task-library-controls">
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
        </div>

        {filteredTasks.length === 0 ? (
          <div className="empty-note">
            {tasks.length === 0
              ? 'No tasks yet for this agent. Import a suite above or create a custom task.'
              : 'No tasks match these filters.'}
          </div>
        ) : (
          <div className="task-library">
            {filteredTasks.map((task) => {
              const taskCategory = String(task.metadata?.category || 'other');
              return (
                <div
                  key={taskRef(task)}
                  className="task-item task-library-card"
                  onClick={() => openTask(task)}
                  role="button"
                  tabIndex={0}
                  onKeyDown={(event) => {
                    if (event.key === 'Enter' || event.key === ' ') openTask(task);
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
                      {task.custom ? `custom · ${taskCategory}` : `${task.suite} · ${taskCategory}`}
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
          </div>
        )}
      </section>

      {showCustomForm && (
        <CustomTaskModal
          agentId={agent.id}
          onClose={() => setShowCustomForm(false)}
          onCreated={(task) => {
            setShowCustomForm(false);
            void refreshAll();
            openTask(task);
          }}
        />
      )}
    </div>
  );
}
