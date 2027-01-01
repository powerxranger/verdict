import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { workbenchApi } from '../api';
import type { AgentInfo, BatchListItem, RunListItem } from '../types';
import { formatDate, formatMs, formatScore, previousFullBatchDelta } from '../format';
import { errorMessage } from '../utils';

export function AgentOverviewTab({ agent }: { agent: AgentInfo }) {
  const [runs, setRuns] = useState<RunListItem[]>([]);
  const [batches, setBatches] = useState<BatchListItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    Promise.all([workbenchApi.listRuns(agent.id, 6), workbenchApi.listBatches(agent.id)])
      .then(([runsData, batchesData]) => {
        if (cancelled) return;
        setRuns(runsData.runs);
        setBatches(batchesData.batches);
      })
      .catch((err) => {
        if (!cancelled) setError(errorMessage(err));
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [agent.id]);

  const passPct = agent.pass_rate != null ? Math.round(agent.pass_rate * 100) : null;
  const judgeValue = agent.judge_avg_5 != null ? agent.judge_avg_5.toFixed(2) : null;
  const batchDelta = previousFullBatchDelta(agent);

  return (
    <div className="agent-tab-stack">
      {error && <div className="error-box">{error}</div>}
      <section className="panel overview-card">
        <div className="overview-head">
          <div>
            {agent.description ? (
              <p className="overview-desc">{agent.description}</p>
            ) : (
              <p className="overview-desc muted">No description provided for this agent.</p>
            )}
            <div className="meta-line">
              <span className="mono" title={agent.base_url}>
                {agent.base_url}
              </span>
            </div>
          </div>
          <div className="agent-actions">
            {agent.website_url && (
              <a
                className="secondary-button compact"
                href={agent.website_url}
                target="_blank"
                rel="noreferrer"
              >
                Visit Website {'\u2197'}
              </a>
            )}
            <Link className="primary-button compact" to={`/agents/${agent.id}/run`}>
              Run a Task
            </Link>
          </div>
        </div>

        <div className="scorecard">
          <div className="scorecard-main">
            <div className="score-block">
              <span className="score-label">Pass Rate</span>
              <div className="score-value-row">
                <strong className="score-big">{passPct != null ? `${passPct}%` : '—'}</strong>
                <span className="score-sub">
                  {agent.run_count != null
                    ? agent.stats_basis === 'latest_full_batch'
                      ? `${agent.passed_runs ?? 0} of ${agent.run_count} tasks passed ? latest batch`
                      : `${agent.passed_runs ?? 0} of ${agent.run_count} runs passed`
                    : 'No runs yet'}
                </span>
              </div>
              <div className="score-meter" aria-hidden="true">
                <span
                  style={{
                    width: `${passPct ?? 0}%`,
                    background: 'var(--good)',
                  }}
                />
              </div>
              {batchDelta && (
                <span className={`score-delta ${batchDelta.tone}`}>{batchDelta.label}</span>
              )}
            </div>
            <div className="score-block">
              <span className="score-label">Judge Avg</span>
              <div className="score-value-row">
                <strong className="score-big score-big-rust">
                  {judgeValue ?? '—'}
                </strong>
                {judgeValue && <span className="score-scale">/ 5</span>}
                <span className="score-sub">
                  {agent.stats_basis === 'latest_full_batch'
                    ? 'latest judged batch average'
                    : 'across judged runs'}
                </span>
              </div>
              <div className="score-meter" aria-hidden="true">
                <span
                  style={{
                    width: `${agent.judge_avg_5 != null ? Math.min(100, (agent.judge_avg_5 / 5) * 100) : 0}%`,
                    background: 'var(--rust)',
                  }}
                />
              </div>
            </div>
          </div>
          <div className="scorecard-facts">
            <div>
              <span>Suites</span>
              <strong>{agent.suite_count ?? 0}</strong>
            </div>
            <div>
              <span>Tasks</span>
              <strong>{agent.task_count ?? 0}</strong>
            </div>
            <div>
              <span>Total Runs</span>
              <strong>{agent.total_run_count ?? agent.run_count ?? 0}</strong>
            </div>
            <div>
              <span>Last Run</span>
              <strong>{agent.last_run_at ? formatDate(agent.last_run_at) : '—'}</strong>
            </div>
          </div>
        </div>
      </section>

      {loading ? (
        <div className="panel empty-panel">
          <p className="muted">Loading recent results...</p>
        </div>
      ) : (
        <div className="overview-grid-2">
          <section className="panel">
            <div className="panel-heading">
              <h2>Latest Runs</h2>
              <Link className="link-button" to={`/agents/${agent.id}/history`}>
                All Runs {'\u2192'}
              </Link>
            </div>
            {runs.length === 0 ? (
              <div className="empty-note">
                No runs yet.{' '}
                <Link className="link-button" to={`/agents/${agent.id}/run`}>
                  Run a task {'\u2192'}
                </Link>
              </div>
            ) : (
              <div className="compact-run-list">
                {runs.map((run) => (
                  <Link
                    key={run.id}
                    to={`/agents/${agent.id}/run?run=${encodeURIComponent(run.id)}`}
                    className="compact-run-row"
                  >
                    <span className={`pill ${run.summary?.passed ? 'pill-pass' : 'pill-fail'}`}>
                      {run.summary?.passed ? 'Pass' : 'Fail'}
                    </span>
                    <span className="compact-run-main">
                      <strong>{run.task_id}</strong>
                      <span className="muted small">
                        {run.task_suite || 'custom'} · {formatDate(run.created_at)}
                      </span>
                    </span>
                    <span className="compact-run-meta muted small">
                      {run.summary?.judge_score_5 != null
                        ? `Judge ${formatScore(run.summary.judge_score_5)}`
                        : `Det ${run.summary?.deterministic_passed_count}/${run.summary?.deterministic_total}`}
                      {' · '}
                      {formatMs(run.summary?.latency_ms)}
                    </span>
                  </Link>
                ))}
              </div>
            )}
          </section>

          <section className="panel">
            <div className="panel-heading">
              <h2>Latest Batches</h2>
              <Link className="link-button" to={`/agents/${agent.id}/batch`}>
                All Batches {'\u2192'}
              </Link>
            </div>
            {batches.length === 0 ? (
              <div className="empty-note">
                No batches yet.{' '}
                <Link className="link-button" to={`/agents/${agent.id}/tasks`}>
                  Start one from Tasks {'\u2192'}
                </Link>
              </div>
            ) : (
              <div className="compact-run-list">
                {batches.slice(0, 4).map((batch) => (
                  <Link
                    key={batch.id}
                    to={`/agents/${agent.id}/batch?batch=${encodeURIComponent(batch.id)}`}
                    className="compact-run-row"
                  >
                    <span className={`pill ${batch.status === 'completed' ? 'pill-pass' : 'pill-neutral'}`}>
                      {batch.status.charAt(0).toUpperCase() + batch.status.slice(1)}
                    </span>
                    <span className="compact-run-main">
                      <strong>{batch.label}</strong>
                      <span className="muted small">
                        {batch.completed}/{batch.total} tasks · {formatDate(batch.created_at)}
                      </span>
                    </span>
                    <span className="compact-run-meta muted small">
                      {batch.summary.passed} passed
                      {batch.summary.judge_avg_5 != null
                        ? ` · Judge ${formatScore(batch.summary.judge_avg_5)}`
                        : ''}
                    </span>
                  </Link>
                ))}
              </div>
            )}
          </section>
        </div>
      )}
    </div>
  );
}
