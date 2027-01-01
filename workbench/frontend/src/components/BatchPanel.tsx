import { Link } from 'react-router-dom';
import type { BatchJob, BatchListItem } from '../types';
import { formatDate, formatMs, formatScore } from '../format';

function statusPillClass(status: string): string {
  if (status === 'completed') return 'pill pill-pass';
  if (status === 'cancelled' || status === 'failed' || status === 'interrupted') return 'pill pill-fail';
  return 'pill pill-neutral';
}

function statusLabel(status: string): string {
  return status.charAt(0).toUpperCase() + status.slice(1);
}

function formatCost(value?: number | null): string {
  if (typeof value !== 'number') return '—';
  return `$${value.toFixed(4)}`;
}

export function BatchPanel({
  agentId,
  canEdit = true,
  batches,
  selectedBatch,
  error,
  onSelectBatch,
  onCancel,
  onDelete,
  onInspectRun,
  onRefresh,
}: {
  agentId: string;
  canEdit?: boolean;
  batches: BatchListItem[];
  selectedBatch: BatchJob | null;
  error: string;
  onSelectBatch: (batchId: string) => void | Promise<void>;
  onCancel: (batchId: string) => void | Promise<void>;
  onDelete: (batchId: string) => void | Promise<void>;
  onInspectRun: (runId: string) => void | Promise<void>;
  onRefresh: () => void | Promise<void>;
}) {
  const active = selectedBatch
    ? selectedBatch.status === 'queued' || selectedBatch.status === 'running'
    : false;
  const pct = selectedBatch && selectedBatch.total > 0
    ? Math.round((selectedBatch.completed / selectedBatch.total) * 100)
    : 0;

  return (
    <>
      {error && <div className="error-box">{error}</div>}

      {selectedBatch && (
        <section className="panel">
          <div className="panel-heading">
            <div>
              <div className="eyebrow">Batch Run</div>
              <h3>{selectedBatch.label}</h3>
              <div className="meta-line">
                <span>{selectedBatch.suite_name}</span>
                <span>{selectedBatch.judge ? 'Judge On' : 'Checks Only'}</span>
                {selectedBatch.created_at && <span>{formatDate(selectedBatch.created_at)}</span>}
              </div>
            </div>
            <div className="agent-actions">
              <span className={statusPillClass(selectedBatch.status)}>{statusLabel(selectedBatch.status)}</span>
              {canEdit && active && (
                <button
                  className="secondary-button compact danger"
                  onClick={() => void onCancel(selectedBatch.id)}
                >
                  Cancel Batch
                </button>
              )}
              {canEdit && !active && (
                <button
                  className="secondary-button compact danger"
                  onClick={() => void onDelete(selectedBatch.id)}
                >
                  Delete Record
                </button>
              )}
            </div>
          </div>

          <div className="batch-progress">
            <div className="progress-track">
              <div
                className={`progress-fill ${selectedBatch.status === 'completed' ? 'complete' : ''}`}
                style={{ width: `${pct}%` }}
              />
            </div>
            <div className="muted small">
              {selectedBatch.completed} of {selectedBatch.total} tasks ({pct}%)
              {selectedBatch.current_task_id ? ` · running ${selectedBatch.current_task_id}…` : ''}
              {selectedBatch.cancel_requested && active ? ' · Cancellation requested' : ''}
            </div>
          </div>

          {selectedBatch.error && <div className="error-box">{selectedBatch.error}</div>}

          <div className="inline-stats batch-stats">
            <span>
              <strong>
                {selectedBatch.summary.passed}/{selectedBatch.summary.completed}
              </strong>{' '}
              passed
              {selectedBatch.summary.pass_rate != null
                ? ` (${Math.round(selectedBatch.summary.pass_rate * 100)}%)`
                : ''}
            </span>
            <span>
              Judge <strong>{formatScore(selectedBatch.summary.judge_avg_5)}</strong>
            </span>
            <span>
              Latency <strong>{formatMs(selectedBatch.summary.latency_ms_total)}</strong>
            </span>
            <span>
              Cost <strong>{formatCost(selectedBatch.summary.cost_usd_total)}</strong>
            </span>
          </div>

          <div className="batch-results">
            {selectedBatch.results.map((item) => (
              <div
                key={`${item.task_id}-${item.run_id || 'error'}`}
                className={`batch-result-row ${item.passed ? 'batch-result-pass' : 'batch-result-fail'}`}
              >
                <div className="batch-result-main">
                  <div className="history-top">
                    <span className={`pill ${item.passed ? 'pill-pass' : 'pill-fail'}`}>
                      {item.passed ? 'Pass' : 'Fail'}
                    </span>
                    <strong>{item.task_id}</strong>
                    {item.failed_metrics.length > 0 && (
                      <span className="chip">Failed: {item.failed_metrics.join(', ')}</span>
                    )}
                    {item.error && <span className="chip">Error</span>}
                  </div>
                  <div className="meta-line">
                    <span>
                      Deterministic {item.deterministic_passed_count}/{item.deterministic_total}
                    </span>
                    {item.judge_score_5 != null && (
                      <span>Judge {formatScore(item.judge_score_5)}</span>
                    )}
                    <span>{formatMs(item.latency_ms)}</span>
                  </div>
                  {item.error && <div className="error-box">{item.error}</div>}
                </div>
                {item.run_id && (
                  <button
                    className="secondary-button compact"
                    onClick={() => void onInspectRun(item.run_id as string)}
                  >
                    Inspect
                  </button>
                )}
              </div>
            ))}
            {selectedBatch.results.length === 0 && (
              <div className="empty-note">
                {active ? 'Waiting for the first task to finish…' : 'No task results recorded.'}
              </div>
            )}
          </div>
        </section>
      )}

      <section className="panel list-panel">
        <div className="panel-heading">
          <div>
            <h3>Batch Runs</h3>
            <p className="muted small">Run a suite or tier from Tasks.</p>
          </div>
          <div className="agent-actions">
            {canEdit && (
              <Link className="secondary-button compact" to={`/agents/${agentId}/tasks`}>
                Start from Tasks
              </Link>
            )}
            <button className="secondary-button compact" onClick={() => void onRefresh()}>
              Refresh
            </button>
          </div>
        </div>
        {batches.length === 0 ? (
          <div className="empty-note">
            No batch runs yet. Import a suite in the Tasks tab and click Run Smoke or Run All.
          </div>
        ) : (
          <div className="history-list">
            {batches.map((batch) => (
              <div
                key={batch.id}
                className={`history-card ${selectedBatch?.id === batch.id ? 'selected-batch' : ''}`}
              >
                <div className="history-main">
                  <div className="history-top">
                    <span className={statusPillClass(batch.status)}>{statusLabel(batch.status)}</span>
                    <strong>{batch.label}</strong>
                    <span className="chip">{batch.suite_name}</span>
                  </div>
                  <div className="meta-line">
                    <span>
                      {batch.completed}/{batch.total} tasks
                    </span>
                    <span>
                      Passed {batch.summary.passed}
                      {batch.summary.completed > 0
                        ? ` (${Math.round((batch.summary.pass_rate || 0) * 100)}%)`
                        : ''}
                    </span>
                    {batch.summary.judge_avg_5 != null && (
                      <span>Judge {formatScore(batch.summary.judge_avg_5)}</span>
                    )}
                    {batch.created_at && <span>{formatDate(batch.created_at)}</span>}
                  </div>
                </div>
                <button
                  className="secondary-button compact"
                  onClick={() => void onSelectBatch(batch.id)}
                >
                  View
                </button>
              </div>
            ))}
          </div>
        )}
      </section>
    </>
  );
}
