import { useState } from 'react';
import { Link } from 'react-router-dom';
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
    return <span className="pill pill-neutral">N/A</span>;
  }
  return (
    <span className={`pill ${passed ? 'pill-pass' : 'pill-fail'}`}>
      {passed ? 'Pass' : 'Fail'}
    </span>
  );
}

function MetricRow({ metric }: { metric: MetricResult }) {
  const judge = isJudgeMetric(metric);
  const score =
    metric.score !== null && metric.score !== undefined
      ? `${Math.round(metric.score * 100)}%`
      : null;
  return (
    <div className={`metric-row ${metric.passed === false ? 'metric-row-fail' : ''}`}>
      <div className="metric-row-head">
        <span className="metric-name">
          {prettyLabel(metric.name)}
          {judge && <span className="metric-tag">Judge</span>}
        </span>
        <div className="metric-badges">
          {score && <span className="score-chip">{score}</span>}
          {metric.passed !== null && metric.passed !== undefined && (
            <StatusPill passed={metric.passed} />
          )}
        </div>
      </div>
      {metric.detail && <div className="metric-detail">{metric.detail}</div>}
    </div>
  );
}

function JsonBlock({ value }: { value: unknown }) {
  return <pre className="json-block">{JSON.stringify(value, null, 2)}</pre>;
}

function OutputValue({ value }: { value: unknown }) {
  if (value === null || value === undefined) {
    return <span className="muted">—</span>;
  }
  if (typeof value === 'string') {
    return <p className="output-text">{value}</p>;
  }
  if (typeof value === 'number' || typeof value === 'boolean') {
    return <strong className="output-scalar">{String(value)}</strong>;
  }
  if (Array.isArray(value)) {
    if (value.length === 0) return <span className="muted">None</span>;
    const simple = value.every(
      (item) => typeof item === 'string' || typeof item === 'number' || typeof item === 'boolean'
    );
    if (simple) {
      const shortStrings =
        value.length <= 6 &&
        value.every((item) => typeof item === 'string' && item.length <= 40);
      if (shortStrings) {
        return (
          <div className="value-chips">
            {value.map((item, index) => (
              <span key={index} className="value-chip">
                {String(item)}
              </span>
            ))}
          </div>
        );
      }
      return (
        <ul className="output-list">
          {value.map((item, index) => (
            <li key={index}>{String(item)}</li>
          ))}
        </ul>
      );
    }
    return (
      <details className="json-details">
        <summary>{value.length} items</summary>
        <JsonBlock value={value} />
      </details>
    );
  }
  if (typeof value === 'object') {
    const count = Object.keys(value as Record<string, unknown>).length;
    return (
      <details className="json-details">
        <summary>{count} fields</summary>
        <JsonBlock value={value} />
      </details>
    );
  }
  return <span>{String(value)}</span>;
}

function GenericOutput({ output }: { output: unknown }) {
  if (output === null || output === undefined) {
    return <div className="empty-note">No response payload was returned for this run.</div>;
  }
  if (typeof output !== 'object' || Array.isArray(output)) {
    return (
      <div className="output-stack">
        <section>
          <h4>Response</h4>
          <OutputValue value={output} />
        </section>
      </div>
    );
  }

  const record = output as Record<string, unknown>;
  const proseKey = ['answer', 'text', 'response', 'message', 'output'].find(
    (key) => typeof record[key] === 'string' && String(record[key]).trim().length > 0
  );
  const prose = proseKey ? String(record[proseKey]) : null;
  const entries = Object.entries(record).filter(([key]) => key !== proseKey);

  return (
    <div className="output-stack">
      {prose && (
        <section>
          <h4>Answer</h4>
          <div className="answer-text">{prose}</div>
        </section>
      )}
      {entries.length > 0 && (
        <section>
          <h4>Structured Output</h4>
          <div className="output-fields">
            {entries.map(([key, value]) => (
              <div key={key} className="output-field">
                <span className="output-field-label">{prettyLabel(key)}</span>
                <div className="output-field-value">
                  <OutputValue value={value} />
                </div>
              </div>
            ))}
          </div>
        </section>
      )}
      <details className="json-details raw-json">
        <summary>Raw Output JSON</summary>
        <JsonBlock value={output} />
      </details>
    </div>
  );
}

export function RunDetail({ run }: { run: RunRecord }) {
  const [tab, setTab] = useState<DetailTab>('overview');
  const summary = run.summary;
  const metrics = run.result.metrics || [];
  const judgeMetrics = metrics.filter((metric) => isJudgeMetric(metric));
  const deterministic = metrics.filter((metric) => !isJudgeMetric(metric));
  const trace = run.result.trace;
  const output = trace.output;
  const steps = trace.steps || [];
  const judgeCriteria = summary.judge_criteria || {};
  const judgeRationales = summary.judge_rationales || {};

  return (
    <div className={`run-detail ${summary.passed ? 'run-detail-pass' : 'run-detail-fail'}`}>
      <div className="run-detail-header">
        <div>
          <div className="eyebrow">Run Result</div>
          <h2>{run.label}</h2>
          <div className="meta-line">
            <span>
              Task <strong className="mono">{run.task_id}</strong>
            </span>
            {run.result.metadata?.public_sample === true && <span>Split: Showcase</span>}
            <span>{formatDate(run.created_at)}</span>
            <span className="mono">{run.id}</span>
          </div>
        </div>
        <div className="summary-chips">
          <span className={`pill pill-large ${summary.passed ? 'pill-pass' : 'pill-fail'}`}>
            {summary.passed ? 'Pass' : 'Fail'}
          </span>
          <span className="summary-chip">
            Deterministic {summary.deterministic_passed_count}/{summary.deterministic_total}
          </span>
          {run.judge && summary.judge_score_5 != null && (
            <span className="summary-chip">
              Judge {formatScore(summary.judge_score_5)}
              {summary.judge_passed === false ? ' \u00b7 Below Threshold' : ''}
            </span>
          )}
          <span className="summary-chip">{formatMs(summary.latency_ms)}</span>
          <span className="summary-chip">{formatUsd(summary.cost_usd)}</span>
          {run.agent_id && (
            <Link
              className="secondary-button compact"
              to={`/agents/${encodeURIComponent(run.agent_id)}/compare?candidate=${encodeURIComponent(run.id)}`}
            >
              Compare
            </Link>
          )}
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
            ['overview', 'Metrics & Judge'],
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
            <div className="panel-heading">
              <h3>Deterministic Checks</h3>
              <span className="muted small">
                {summary.deterministic_passed_count}/{summary.deterministic_total} passed
              </span>
            </div>
            <div className="metric-list">
              {deterministic.length === 0 ? (
                <div className="empty-note">No deterministic checks were recorded.</div>
              ) : (
                deterministic.map((metric) => <MetricRow key={metric.name} metric={metric} />)
              )}
            </div>
          </section>
          <section className="panel">
            <div className="panel-heading">
              <h3>Judge Review</h3>
              {summary.judge_model && <span className="muted small mono">{summary.judge_model}</span>}
            </div>
            {summary.judge_error && <div className="error-box">{summary.judge_error}</div>}
            {run.judge && summary.judge_score_5 != null ? (
              <>
                <div className="judge-headline">
                  <div className="judge-score">{formatScore(summary.judge_score_5)}</div>
                  <div className="muted small">
                    Threshold {run.judge_threshold.toFixed(1)} ·{' '}
                    {summary.judge_passed ? 'Passed' : 'Below Threshold'}
                  </div>
                </div>
                {Object.keys(judgeCriteria).length > 0 && (
                  <div className="criteria-list">
                    {Object.entries(judgeCriteria).map(([name, score]) => {
                      const numeric = Number(score);
                      const tone =
                        Number.isFinite(numeric) && numeric < 3.5
                          ? 'criteria-row-low'
                          : 'criteria-row-ok';
                      return (
                        <div key={name} className={`criteria-row ${tone}`}>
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
                      );
                    })}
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
            ) : run.judge ? (
              <div className="empty-note">
                Judge was not scored for this run (gate not met or judge skipped).
              </div>
            ) : (
              <div className="empty-note">
                Judge scoring was not enabled for this run {'\u2014'} deterministic checks only.
              </div>
            )}
          </section>
        </div>
      )}

      {tab === 'trace' && (
        <section className="panel">
          <div className="panel-heading">
            <h3>Execution Trace</h3>
            <span className="muted small mono">
              {trace.metadata?.base_url ? `${trace.metadata.base_url} · ` : ''}
              {trace.metadata?.llm_calls ? `${trace.metadata.llm_calls} LLM Calls · ` : ''}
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
                        <strong className="mono">{step.name}</strong>
                        <span className={`pill ${step.status === 'ok' ? 'pill-pass' : 'pill-fail'}`}>
                          {step.status === 'ok' ? 'OK' : step.status === 'error' ? 'Error' : 'Skipped'}
                        </span>
                        {duration !== null && <span className="muted small">{formatMs(duration)}</span>}
                        {metadata.turn !== undefined && (
                          <span className="chip">Turn {String(metadata.turn)}</span>
                        )}
                      </div>
                      {step.error && <div className="error-box">{step.error}</div>}
                      {metaEntries.length > 0 && (
                        <div className="meta-chips">
                          {metaEntries.map(([key, value]) => (
                            <span key={key} className="meta-chip">
                              <em>{prettyLabel(key)}:</em>{' '}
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
            <summary>Raw Trace JSON</summary>
            <JsonBlock value={trace} />
          </details>
        </section>
      )}

      {tab === 'output' && (
        <section className="panel">
          <div className="panel-heading">
            <h3>Response Output</h3>
            <span className="muted small">Raw payload is always available below.</span>
          </div>
          <GenericOutput output={output} />
        </section>
      )}
    </div>
  );
}
