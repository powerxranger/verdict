import { useState } from 'react';
import type { MetricResult, RunRecord } from '../types';
import {
  formatDate,
  formatMs,
  formatScore,
  formatUsd,
  isJudgeMetric,
  prettyLabel,
} from '../format';

type DetailTab = 'overview' | 'trace' | 'output';

function StatusPill({ passed }: { passed: boolean | null | undefined }) {
  if (passed === null || passed === undefined) {
    return <span className="pill pill-neutral">n/a</span>;
  }
  return (
    <span className={`pill ${passed ? 'pill-pass' : 'pill-fail'}`}>
      {passed ? 'pass' : 'fail'}
    </span>
  );
}

function MetricRow({ metric }: { metric: MetricResult }) {
  const judge = isJudgeMetric(metric.name);
  const score =
    metric.score !== null && metric.score !== undefined
      ? `${Math.round(metric.score * 100)}%`
      : null;
  return (
    <div className={`metric-row ${metric.passed === false ? 'metric-row-fail' : ''}`}>
      <div className="metric-row-head">
        <span className="metric-name">
          {judge ? '★ ' : ''}
          {prettyLabel(metric.name)}
        </span>
        <div className="metric-badges">
          {score && <span className="score-chip">{score}</span>}
          <StatusPill passed={metric.passed} />
        </div>
      </div>
      {metric.detail && <div className="metric-detail">{metric.detail}</div>}
      {metric.passed === undefined && metric.score === undefined && (
        <div className="metric-detail">informational metric</div>
      )}
    </div>
  );
}

function JsonBlock({ value }: { value: unknown }) {
  return (
    <pre className="json-block">{JSON.stringify(value, null, 2)}</pre>
  );
}

function PlanSummary({ output }: { output: any }) {
  if (!output) {
    return <div className="empty-note">No response payload was returned for this run.</div>;
  }
  const plan = output.plan || {};
  const usage = output.usage || {};
  return (
    <div className="output-stack">
      {output.answer && (
        <section>
          <h4>Answer</h4>
          <div className="answer-text">{output.answer}</div>
        </section>
      )}
      {output.plan && (
        <section>
          <h4>Structured plan</h4>
          <div className="kv-grid">
            <div>
              <span>Destination</span>
              <strong>{plan.destination_title || '—'}</strong>
            </div>
            <div>
              <span>Duration</span>
              <strong>{plan.duration_label || '—'}</strong>
            </div>
            <div>
              <span>Budget</span>
              <strong>{plan.estimated_budget || '—'}</strong>
            </div>
            <div>
              <span>Currency</span>
              <strong>{plan.currency_code || '—'}</strong>
            </div>
            <div>
              <span>Days</span>
              <strong>{plan.itinerary_days?.length ?? 0}</strong>
            </div>
            <div>
              <span>Hotels</span>
              <strong>{plan.hotels?.length ?? 0}</strong>
            </div>
          </div>
          {plan.itinerary_days?.length > 0 && (
            <div className="day-list">
              {plan.itinerary_days.map((day: any) => (
                <div key={day.day_number} className="day-card">
                  <strong>
                    Day {day.day_number}: {day.title}
                  </strong>
                  <div className="day-lines">
                    {day.morning && <span>AM · {day.morning}</span>}
                    {day.afternoon && <span>PM · {day.afternoon}</span>}
                    {day.evening && <span>Eve · {day.evening}</span>}
                  </div>
                </div>
              ))}
            </div>
          )}
          <details className="json-details">
            <summary>Full structured plan JSON</summary>
            <JsonBlock value={plan} />
          </details>
        </section>
      )}
      <details className="json-details">
        <summary>Trace output JSON</summary>
        <JsonBlock value={output} />
      </details>
      {Object.keys(usage).length > 0 && (
        <details className="json-details">
          <summary>Usage metadata</summary>
          <JsonBlock value={usage} />
        </details>
      )}
    </div>
  );
}

export function RunDetail({ run }: { run: RunRecord }) {
  const [tab, setTab] = useState<DetailTab>('overview');
  const summary = run.summary;
  const metrics = run.result.metrics || [];
  const judgeMetrics = metrics.filter((m) => isJudgeMetric(m.name));
  const deterministic = metrics.filter((m) => !isJudgeMetric(m.name));
  const trace = run.result.trace;
  const output = trace.output as any;
  const steps = trace.steps || [];
  const judgeCriteria = summary.judge_criteria || {};
  const judgeRationales = summary.judge_rationales || {};

  return (
    <div className="run-detail">
      <div className="run-detail-header">
        <div>
          <div className="eyebrow">Latest result</div>
          <h2>{run.label}</h2>
          <div className="meta-line">
            <span>Task: {run.task_id}</span>
            {run.result.metadata?.public_sample === true && <span>split: showcase</span>}
            <span>{formatDate(run.created_at)}</span>
            <span>{run.id}</span>
          </div>
        </div>
        <div className="summary-chips">
          <span className={`pill pill-large ${summary.passed ? 'pill-pass' : 'pill-fail'}`}>
            {summary.passed ? 'PASS' : 'FAIL'}
          </span>
          <span className="summary-chip">
            deterministic {summary.deterministic_passed_count}/{summary.deterministic_total}
          </span>
          {run.judge && (
            <span className="summary-chip">
              judge {formatScore(summary.judge_score_5)}
              {summary.judge_passed === false ? ' · below threshold' : ''}
            </span>
          )}
          <span className="summary-chip">{formatMs(summary.latency_ms)}</span>
          <span className="summary-chip">{formatUsd(summary.cost_usd)}</span>
          <button
            className="secondary-button compact"
            onClick={() => {
              const blob = new Blob([JSON.stringify(run, null, 2)], { type: 'application/json' });
              const url = URL.createObjectURL(blob);
              const anchor = document.createElement('a');
              anchor.href = url;
              anchor.download = `${run.id}.json`;
              anchor.click();
              URL.revokeObjectURL(url);
            }}
          >
            Export JSON
          </button>
        </div>
      </div>

      <div className="sub-tabs">
        {(
          [
            ['overview', 'Metrics & judge'],
            ['trace', `Trace (${steps.length})`],
            ['output', 'Response'],
          ] as [DetailTab, string][]
        ).map(([key, label]) => (
          <button
            key={key}
            className={tab === key ? 'sub-tab active' : 'sub-tab'}
            onClick={() => setTab(key)}
          >
            {label}
          </button>
        ))}
      </div>

      {tab === 'overview' && (
        <div className="overview-grid">
          <section className="panel">
            <h3>Deterministic checks</h3>
            <div className="metric-list">
              {deterministic.map((metric) => (
                <MetricRow key={metric.name} metric={metric} />
              ))}
            </div>
          </section>
          <section className="panel">
            <h3>
              Judge {summary.judge_model ? <span className="muted">· {summary.judge_model}</span> : null}
            </h3>
            {summary.judge_error && <div className="error-box">{summary.judge_error}</div>}
            {run.judge ? (
              <>
                <div className="judge-headline">
                  <div className="judge-score">{formatScore(summary.judge_score_5)}</div>
                  <div className="muted">
                    threshold {run.judge_threshold.toFixed(1)} · {summary.judge_passed ? 'pass' : 'below threshold'}
                  </div>
                </div>
                {Object.keys(judgeCriteria).length > 0 && (
                  <div className="criteria-list">
                    {Object.entries(judgeCriteria).map(([name, score]) => (
                      <div key={name} className="criteria-row">
                        <div className="criteria-row-head">
                          <span>{prettyLabel(name)}</span>
                          <strong>{score}/5</strong>
                        </div>
                        <div className="criteria-bar">
                          <div style={{ width: `${(Number(score) / 5) * 100}%` }} />
                        </div>
                        {judgeRationales[name] && (
                          <div className="criteria-note">{judgeRationales[name]}</div>
                        )}
                      </div>
                    ))}
                  </div>
                )}
                {judgeMetrics.length > 0 && (
                  <div className="metric-list metric-list-judge">
                    {judgeMetrics.map((metric) => (
                      <MetricRow key={metric.name} metric={metric} />
                    ))}
                  </div>
                )}
              </>
            ) : (
              <div className="empty-note">Judge was disabled for this run (deterministic checks only).</div>
            )}
          </section>
        </div>
      )}

      {tab === 'trace' && (
        <section className="panel">
          <div className="panel-heading">
            <h3>Execution trace</h3>
            <span className="muted">
              {trace.metadata?.base_url ? `${trace.metadata.base_url} · ` : ''}
              {trace.metadata?.llm_calls ? `${trace.metadata.llm_calls} LLM calls · ` : ''}
              {formatMs(trace.latency_ms)}
            </span>
          </div>
          {steps.length === 0 ? (
            <div className="empty-note">No steps were recorded for this run.</div>
          ) : (
            <div className="timeline">
              {steps.map((step, index) => {
                const duration =
                  step.started_at !== null &&
                  step.started_at !== undefined &&
                  step.finished_at !== null &&
                  step.finished_at !== undefined
                    ? (step.finished_at - step.started_at) * 1000
                    : null;
                const metadata = step.metadata || {};
                const metaEntries = Object.entries(metadata).filter(
                  ([key]) => key !== 'elapsed_ms'
                );
                return (
                  <div key={`${step.name}-${index}`} className={`timeline-item timeline-${step.status}`}>
                    <div className="timeline-dot" />
                    <div className="timeline-body">
                      <div className="timeline-head">
                        <strong>{step.name}</strong>
                        <span className={`pill ${step.status === 'ok' ? 'pill-pass' : 'pill-fail'}`}>
                          {step.status}
                        </span>
                        {duration !== null && <span className="muted">{formatMs(duration)}</span>}
                        {metadata.turn !== undefined && (
                          <span className="chip">turn {String(metadata.turn)}</span>
                        )}
                      </div>
                      {step.error && <div className="error-box">{step.error}</div>}
                      {metaEntries.length > 0 && (
                        <div className="meta-chips">
                          {metaEntries.map(([key, value]) => (
                            <span key={key} className="meta-chip">
                              <em>{key}:</em>{' '}
                              {typeof value === 'string' ? value : JSON.stringify(value)}
                            </span>
                          ))}
                        </div>
                      )}
                    </div>
                  </div>
                );
              })}
            </div>
          )}
          <details className="json-details">
            <summary>Trace JSON</summary>
            <JsonBlock value={trace} />
          </details>
        </section>
      )}

      {tab === 'output' && (
        <section className="panel">
          <PlanSummary output={output} />
        </section>
      )}
    </div>
  );
}
