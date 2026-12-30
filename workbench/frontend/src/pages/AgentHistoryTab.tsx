import { useEffect, useMemo, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { workbenchApi } from '../api';
import type { AgentInfo, RunListItem } from '../types';
import { formatDate, formatMs, formatScore } from '../format';
import { Loader } from '../components/Loader';
import { errorMessage } from '../utils';

export function AgentHistoryTab({ agent }: { agent: AgentInfo }) {
  const navigate = useNavigate();
  const [runs, setRuns] = useState<RunListItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');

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
    } catch (err) {
      setError(errorMessage(err));
    }
  };

  return (
    <div className="agent-tab-stack">
      {error && <div className="error-box">{error}</div>}
      <section className="panel">
        <div className="panel-heading">
          <div>
            <div className="eyebrow">Run History</div>
            <h2>{agent.name} Runs</h2>
            <p className="muted small">Every saved evaluation run for this agent.</p>
          </div>
          <button className="secondary-button compact" onClick={() => void load()}>
            Refresh
          </button>
        </div>

        <div className="batch-summary-grid">
          <div className="summary-card">
            <span className="muted small">Total Runs</span>
            <strong>{runs.length}</strong>
            <span className="muted small">saved in history</span>
          </div>
          <div className="summary-card">
            <span className="muted small">Passed</span>
            <strong>{stats.passed}</strong>
            <span className="muted small">
              {stats.passRate !== null ? `${stats.passRate}% pass rate` : 'No runs yet'}
            </span>
          </div>
          <div className="summary-card">
            <span className="muted small">Judge Average</span>
            <strong>{formatScore(stats.judgeAvg)}</strong>
            <span className="muted small">Mean rubric score out of 5</span>
          </div>
          <div className="summary-card">
            <span className="muted small">Latest Run</span>
            <strong>{runs[0] ? formatDate(runs[0].created_at) : '—'}</strong>
            <span className="muted small">{runs[0]?.task_id || 'No runs yet'}</span>
          </div>
        </div>

        {loading ? (
          <div className="loader-panel">
            <Loader variant="panel" label="Loading run history" detail="Fetching saved evaluations and judge scores" />
          </div>
        ) : runs.length === 0 ? (
          <div className="empty-note">
            No runs yet for this agent. Open Run &amp; Inspect to evaluate a task.
          </div>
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
                  </div>
                  <div className="meta-line">
                    <span>{formatDate(run.created_at)}</span>
                    <span>
                      Deterministic {run.summary?.deterministic_passed_count}/
                      {run.summary?.deterministic_total}
                    </span>
                    {run.judge && <span>Judge {formatScore(run.summary?.judge_score_5)}</span>}
                    <span>{formatMs(run.summary?.latency_ms)}</span>
                  </div>
                  <div className="history-prompt">{run.task_prompt}</div>
                </div>
                <div className="agent-actions">
                  <button
                    className="secondary-button compact"
                    onClick={() => navigate(`/agents/${agent.id}/run?run=${encodeURIComponent(run.id)}`)}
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
    </div>
  );
}
