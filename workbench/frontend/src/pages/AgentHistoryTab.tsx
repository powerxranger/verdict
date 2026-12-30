import { useEffect, useMemo, useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { workbenchApi } from '../api';
import type { AgentInfo, RunListItem } from '../types';
import { formatDate, formatMs, formatScore } from '../format';
import { Loader } from '../components/Loader';
import { errorMessage } from '../utils';

export function AgentHistoryTab({ agent, canEdit }: { agent: AgentInfo; canEdit: boolean }) {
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

  const compareHref = (runId: string) => {
    const other = runs.find((run) => run.id !== runId);
    if (!other) {
      return `/agents/${agent.id}/compare?candidate=${encodeURIComponent(runId)}`;
    }
    return `/agents/${agent.id}/compare?baseline=${encodeURIComponent(other.id)}&candidate=${encodeURIComponent(runId)}`;
  };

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
          <div className="panel-title-row">
            <h2>Runs</h2>
            <span className="muted small">
              {runs.length} total {'\u00b7'} {stats.passed} passed
              {stats.passRate !== null ? ` (${stats.passRate}%)` : ''} {'\u00b7'} Judge avg{' '}
              {formatScore(stats.judgeAvg)}
            </span>
          </div>
          <button className="secondary-button compact" onClick={() => void load()}>
            Refresh
          </button>
        </div>

        {loading ? (
          <div className="loader-panel">
            <Loader variant="panel" label="Loading run history" detail="Fetching saved evaluations and judge scores" />
          </div>
        ) : runs.length === 0 ? (
          <div className="empty-note">
            No runs yet.{' '}
            <Link className="link-button" to={`/agents/${agent.id}/run`}>
              Evaluate a task in Run &amp; Inspect {'\u2192'}
            </Link>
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
        )}
      </section>
    </div>
  );
}
