import { useEffect, useMemo, useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { workbenchApi } from '../api';
import type { AgentInfo, RunListItem } from '../types';
import { formatDate, formatMs, formatScore } from '../format';
import { CompareView } from '../components/CompareView';
import { Loader } from '../components/Loader';
import { errorMessage } from '../utils';

export function AgentRunsTab({
  agent,
  canEdit,
  mode,
  refreshAgents,
}: {
  agent: AgentInfo;
  canEdit: boolean;
  mode: 'history' | 'compare';
  refreshAgents: () => Promise<void>;
}) {
  const navigate = useNavigate();
  const [runs, setRuns] = useState<RunListItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [visibleCount, setVisibleCount] = useState(25);

  const load = async () => {
    try {
      const data = await workbenchApi.listRuns(agent.id, 200);
      setRuns(data.runs);
      setError('');
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    setLoading(true);
    setVisibleCount(25);
    void load();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [agent.id]);

  const stats = useMemo(() => {
    const passed = runs.filter((run) => run.summary?.passed).length;
    const judgeScores = runs
      .map((run) => run.summary?.judge_score_5)
      .filter((value): value is number => typeof value === 'number');
    return {
      passed,
      passRate: runs.length ? Math.round((passed / runs.length) * 100) : null,
      judgeAvg: judgeScores.length
        ? judgeScores.reduce((sum, value) => sum + value, 0) / judgeScores.length
        : null,
    };
  }, [runs]);

  const deleteRun = async (runId: string) => {
    if (!window.confirm('Delete this saved run?')) return;
    try {
      await workbenchApi.deleteRun(runId);
      await load();
      refreshAgents().catch(() => {});
    } catch (err) {
      setError(errorMessage(err));
    }
  };

  const compareHref = (runId: string) => {
    const run = runs.find((item) => item.id === runId);
    const other =
      runs.find((item) => item.id !== runId && run && item.task_id === run.task_id) ||
      runs.find((item) => item.id !== runId);
    if (!other) {
      return `/agents/${agent.id}/compare?candidate=${encodeURIComponent(runId)}`;
    }
    return `/agents/${agent.id}/compare?baseline=${encodeURIComponent(other.id)}&candidate=${encodeURIComponent(runId)}`;
  };

  const visibleRuns = runs.slice(0, visibleCount);

  if (loading) {
    return (
      <div className="agent-tab-stack">
        <div className="panel loader-panel">
          <Loader variant="panel" label="Loading runs" detail="Fetching saved evaluations and judge scores" />
        </div>
      </div>
    );
  }

  return (
    <div className="agent-tab-stack">
      {error && <div className="error-box">{error}</div>}
      <div className="runs-toolbar">
        <div className="runs-summary">
          <h2>Runs</h2>
          <span className="muted small">
            {runs.length} total {'\u00b7'} {stats.passed} passed
            {stats.passRate !== null ? ` (${stats.passRate}%)` : ''} {'\u00b7'} Judge avg{' '}
            {formatScore(stats.judgeAvg)}
          </span>
        </div>
        <nav className="sub-tabs runs-mode-tabs" aria-label="Runs view">
          <Link
            className={mode === 'history' ? 'sub-tab active' : 'sub-tab'}
            to={`/agents/${agent.id}/history`}
            aria-current={mode === 'history' ? 'page' : undefined}
          >
            History
          </Link>
          <Link
            className={mode === 'compare' ? 'sub-tab active' : 'sub-tab'}
            to={`/agents/${agent.id}/compare`}
            aria-current={mode === 'compare' ? 'page' : undefined}
          >
            Compare
          </Link>
        </nav>
        {mode === 'history' && (
          <button className="secondary-button compact" onClick={() => void load()}>
            Refresh
          </button>
        )}
      </div>

      {mode === 'compare' ? (
        <CompareView
          runs={runs}
          runHref={`/agents/${agent.id}/run`}
          onInspect={(runId) =>
            navigate(`/agents/${agent.id}/run?run=${encodeURIComponent(runId)}`)
          }
        />
      ) : runs.length === 0 ? (
        <div className="panel empty-panel">
          <h3>No runs yet</h3>
          <p className="muted">Run a task to start building evaluation history for {agent.name}.</p>
          <div className="agent-actions">
            <Link className="primary-button compact" to={`/agents/${agent.id}/run`}>
              Run a Task
            </Link>
            <Link className="secondary-button compact" to={`/agents/${agent.id}/tasks`}>
              Browse Tasks
            </Link>
          </div>
        </div>
      ) : (
        <section className="panel list-panel">
          <div className="history-list">
            {visibleRuns.map((run) => (
              <div key={run.id} className="history-card">
                <div className="history-main">
                  <div className="history-top">
                    <span className={`pill ${run.summary?.passed ? 'pill-pass' : 'pill-fail'}`}>
                      {run.summary?.passed ? 'Pass' : 'Fail'}
                    </span>
                    <strong className="mono">{run.task_id}</strong>
                    {run.batch_id && <span className="badge badge-accent">Batch</span>}
                    {run.task_suite && <span className="meta-text">{run.task_suite}</span>}
                    <span className="history-date">{formatDate(run.created_at)}</span>
                  </div>
                  <div className="meta-line">
                    <span>
                      Det {run.summary?.deterministic_passed_count}/
                      {run.summary?.deterministic_total}
                    </span>
                    {run.summary?.judge_score_5 != null && (
                      <span>Judge {formatScore(run.summary.judge_score_5)}</span>
                    )}
                    <span>{formatMs(run.summary?.latency_ms)}</span>
                  </div>
                  <div className="history-prompt">{run.task_prompt}</div>
                </div>
                <div className="agent-actions">
                  <button
                    className="secondary-button compact"
                    onClick={() =>
                      navigate(`/agents/${agent.id}/run?run=${encodeURIComponent(run.id)}`)
                    }
                  >
                    Inspect
                  </button>
                  {runs.length > 1 && (
                    <Link className="secondary-button compact" to={compareHref(run.id)}>
                      Compare
                    </Link>
                  )}
                  {canEdit && (
                    <button
                      className="secondary-button compact danger"
                      onClick={() => void deleteRun(run.id)}
                    >
                      Delete
                    </button>
                  )}
                </div>
              </div>
            ))}
          </div>
          {runs.length > visibleCount && (
            <div className="runs-more">
              <button
                type="button"
                className="secondary-button compact"
                onClick={() => setVisibleCount((count) => count + 25)}
              >
                Show more ({runs.length - visibleCount} remaining)
              </button>
            </div>
          )}
        </section>
      )}
    </div>
  );
}
