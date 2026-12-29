import { useEffect, useMemo, useState } from 'react';
import { workbenchApi } from '../api';
import type { CompareResponse, RunListItem } from '../types';
import { formatDate, formatPercent, formatScore, isJudgeMetric, prettyLabel } from '../format';

interface CompareViewProps {
  runs: RunListItem[];
  onInspect: (runId: string) => void;
}

export function CompareView({ runs, onInspect }: CompareViewProps) {
  const [baselineId, setBaselineId] = useState('');
  const [candidateId, setCandidateId] = useState('');
  const [result, setResult] = useState<CompareResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');

  useEffect(() => {
    if (runs.length === 0) return;
    setCandidateId((current) => current || runs[0]?.id || '');
    setBaselineId((current) => current || runs[1]?.id || runs[0]?.id || '');
  }, [runs]);

  const canCompare = Boolean(baselineId && candidateId && baselineId !== candidateId);
  const report = result?.report;

  const sortedDeltas = useMemo(() => {
    if (!report) return [];
    return [...report.metric_deltas].sort((a, b) => {
      const aChanged = Math.abs((a.mean_score_delta || 0) + (a.pass_rate_delta || 0));
      const bChanged = Math.abs((b.mean_score_delta || 0) + (b.pass_rate_delta || 0));
      const aJudge = isJudgeMetric(a.name) ? 1 : 0;
      const bJudge = isJudgeMetric(b.name) ? 1 : 0;
      return bChanged - aChanged || bJudge - aJudge || a.name.localeCompare(b.name);
    });
  }, [report]);

  const handleCompare = async () => {
    if (!canCompare) return;
    setLoading(true);
    setError('');
    try {
      setResult(await workbenchApi.compare(baselineId, candidateId));
    } catch (err: any) {
      setError(err?.message || 'Could not compare runs.');
      setResult(null);
    } finally {
      setLoading(false);
    }
  };

  if (runs.length < 2) {
    return (
      <div className="panel empty-panel">
        <h3>Compare runs</h3>
        <p className="muted">
          Run a task at least twice to compare iterations side by side. Saved runs on the server will appear here.
        </p>
      </div>
    );
  }

  return (
    <div className="compare-view">
      <section className="panel">
        <h3>Compare two runs</h3>
        <p className="muted">
          Pick a baseline and a candidate. Compare deterministic checks and judge scores per metric.
        </p>
        <div className="compare-controls">
          <label>
            <span>Baseline</span>
            <select value={baselineId} onChange={(event) => setBaselineId(event.target.value)}>
              {runs.map((run) => (
                <option key={run.id} value={run.id}>
                  {run.label} · {run.task_id} · {formatDate(run.created_at)}
                </option>
              ))}
            </select>
          </label>
          <label>
            <span>Candidate</span>
            <select value={candidateId} onChange={(event) => setCandidateId(event.target.value)}>
              {runs.map((run) => (
                <option key={run.id} value={run.id}>
                  {run.label} · {run.task_id} · {formatDate(run.created_at)}
                </option>
              ))}
            </select>
          </label>
          <button className="primary-button" disabled={!canCompare || loading} onClick={handleCompare}>
            {loading ? 'Comparing…' : 'Compare runs'}
          </button>
        </div>
        {!canCompare && <div className="empty-note">Choose two different runs.</div>}
        {error && <div className="error-box">{error}</div>}
      </section>

      {result && report && (
        <>
          <div className="compare-summary-grid">
            <div className="stat-card">
              <span>Regressions</span>
              <strong className={report.regressions > 0 ? 'text-bad' : ''}>{report.regressions}</strong>
            </div>
            <div className="stat-card">
              <span>Improvements</span>
              <strong className={report.improvements > 0 ? 'text-good' : ''}>{report.improvements}</strong>
            </div>
            <div className="stat-card">
              <span>Unchanged</span>
              <strong>{report.unchanged}</strong>
            </div>
            <div className="stat-card stat-card-wide">
              <span>Baseline</span>
              <strong>{result.baseline.label}</strong>
              <div className="meta-line">
                <button className="link-button" onClick={() => onInspect(result.baseline.id)}>
                  inspect baseline
                </button>
              </div>
            </div>
            <div className="stat-card stat-card-wide">
              <span>Candidate</span>
              <strong>{result.candidate.label}</strong>
              <div className="meta-line">
                <button className="link-button" onClick={() => onInspect(result.candidate.id)}>
                  inspect candidate
                </button>
              </div>
            </div>
          </div>

          {report.split_deltas && report.split_deltas.length > 0 && (
            <section className="panel">
              <h3>Eval split</h3>
              <p className="muted small">
                Held-out excludes the four Roamly landing-page showcase prompts.
              </p>
              <div className="table-wrap">
                <table className="data-table">
                  <thead>
                    <tr>
                      <th>Split</th>
                      <th>Baseline pass</th>
                      <th>Candidate pass</th>
                      <th>Delta</th>
                    </tr>
                  </thead>
                  <tbody>
                    {report.split_deltas.map((split) => {
                      const label = split.split === 'held_out' ? 'Held-out' : 'Showcase';
                      const baselineRate =
                        split.baseline_runs > 0
                          ? `${split.baseline_passed}/${split.baseline_runs} (${Math.round(
                              (split.baseline_passed / split.baseline_runs) * 100
                            )}%)`
                          : '—';
                      const candidateRate =
                        split.candidate_runs > 0
                          ? `${split.candidate_passed}/${split.candidate_runs} (${Math.round(
                              (split.candidate_passed / split.candidate_runs) * 100
                            )}%)`
                          : '—';
                      const delta = split.pass_rate_delta;
                      return (
                        <tr key={split.split}>
                          <td>{label}</td>
                          <td>{baselineRate}</td>
                          <td>{candidateRate}</td>
                          <td className={delta && delta < 0 ? 'text-bad' : delta && delta > 0 ? 'text-good' : ''}>
                            {formatPercent(delta)}
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            </section>
          )}

          <section className="panel">
            <h3>Task changes</h3>
            <div className="table-wrap">
              <table className="data-table">
                <thead>
                  <tr>
                    <th>Task</th>
                    <th>Change</th>
                    <th>Baseline</th>
                    <th>Candidate</th>
                    <th>Failed metrics (candidate)</th>
                  </tr>
                </thead>
                <tbody>
                  {report.task_changes.map((change) => (
                    <tr key={change.task_id}>
                      <td>{change.task_id}</td>
                      <td>
                        <span className={`pill ${change.change === 'regression' ? 'pill-fail' : change.change === 'improvement' ? 'pill-pass' : 'pill-neutral'}`}>
                          {change.change}
                        </span>
                      </td>
                      <td>
                        {change.baseline_passed}/{change.baseline_runs} passed
                        <div className="muted small">{formatScore(result.baseline.summary.judge_score_5)}</div>
                      </td>
                      <td>
                        {change.candidate_passed}/{change.candidate_runs} passed
                        <div className="muted small">{formatScore(result.candidate.summary.judge_score_5)}</div>
                      </td>
                      <td>{change.candidate_failed_metrics.join(', ') || '—'}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </section>

          <section className="panel">
            <h3>Metric deltas</h3>
            <div className="table-wrap">
              <table className="data-table">
                <thead>
                  <tr>
                    <th>Metric</th>
                    <th>Baseline</th>
                    <th>Candidate</th>
                    <th>Score delta</th>
                    <th>Pass rate delta</th>
                  </tr>
                </thead>
                <tbody>
                  {sortedDeltas.map((delta) => {
                    const scoreDelta = delta.mean_score_delta;
                    const passDelta = delta.pass_rate_delta;
                    const changed = Math.abs(scoreDelta || 0) > 0.0001 || Math.abs(passDelta || 0) > 0.0001;
                    return (
                      <tr key={delta.name} className={changed ? 'row-changed' : ''}>
                        <td>
                          {isJudgeMetric(delta.name) ? '★ ' : ''}
                          {prettyLabel(delta.name)}
                        </td>
                        <td>
                          {delta.baseline_passed !== null && delta.baseline_passed !== undefined
                            ? `${delta.baseline_passed}/${delta.baseline_scored ?? 0}`
                            : '—'}
                          {delta.baseline_mean_score !== null && delta.baseline_mean_score !== undefined && (
                            <span className="muted small"> · {Math.round(delta.baseline_mean_score * 100)}%</span>
                          )}
                        </td>
                        <td>
                          {delta.candidate_passed !== null && delta.candidate_passed !== undefined
                            ? `${delta.candidate_passed}/${delta.candidate_scored ?? 0}`
                            : '—'}
                          {delta.candidate_mean_score !== null && delta.candidate_mean_score !== undefined && (
                            <span className="muted small"> · {Math.round(delta.candidate_mean_score * 100)}%</span>
                          )}
                        </td>
                        <td className={scoreDelta && scoreDelta < 0 ? 'text-bad' : scoreDelta && scoreDelta > 0 ? 'text-good' : ''}>
                          {scoreDelta !== null && scoreDelta !== undefined
                            ? `${scoreDelta > 0 ? '+' : ''}${(scoreDelta * 100).toFixed(1)} pts`
                            : '—'}
                        </td>
                        <td className={passDelta && passDelta < 0 ? 'text-bad' : passDelta && passDelta > 0 ? 'text-good' : ''}>
                          {formatPercent(passDelta)}
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          </section>
        </>
      )}
    </div>
  );
}
