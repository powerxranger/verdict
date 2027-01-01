import type { AgentInfo } from './types';

export type BatchDeltaTone = 'up' | 'down' | 'flat';

export type BatchDelta = {
  label: string;
  compactLabel: string;
  tone: BatchDeltaTone;
};

export function previousFullBatchDelta(agent: AgentInfo): BatchDelta | null {
  if (agent.stats_basis !== 'latest_full_batch') return null;
  const previous = agent.previous_full_batch;
  if (!previous || agent.passed_runs == null || !previous.run_count) return null;
  const diff = agent.passed_runs - previous.passed_runs;
  const previousLabel = `${previous.passed_runs}/${previous.run_count}`;
  if (diff === 0) {
    return {
      label: `Same as previous full batch (${previousLabel})`,
      compactLabel: `Same as prev (${previousLabel})`,
      tone: 'flat',
    };
  }
  const sign = diff > 0 ? '+' : '\u2212';
  const abs = Math.abs(diff);
  const taskLabel = `task${abs === 1 ? '' : 's'}`;
  return {
    label: `${sign}${abs} ${taskLabel} vs previous full batch (${previousLabel})`,
    compactLabel: `${sign}${abs} ${taskLabel} vs prev (${previousLabel})`,
    tone: diff > 0 ? 'up' : 'down',
  };
}

export function formatMs(value?: number | null): string {
  if (value === null || value === undefined) return '—';
  if (value < 1000) return `${Math.round(value)} ms`;
  return `${(value / 1000).toFixed(1)} s`;
}

export function formatUsd(value?: number | null): string {
  if (value === null || value === undefined) return '—';
  if (value === 0) return '$0.00';
  if (value < 0.01) return `$${value.toFixed(4)}`;
  return `$${value.toFixed(2)}`;
}

export function formatScore(value?: number | null): string {
  if (value === null || value === undefined) return '—';
  return `${value.toFixed(2)} / 5`;
}

export function formatPercent(value?: number | null): string {
  if (value === null || value === undefined) return '—';
  const sign = value > 0 ? '+' : '';
  return `${sign}${Math.round(value * 100)}%`;
}

export function formatDate(value?: string | null): string {
  if (!value) return '—';
  const parsed = new Date(value);
  if (Number.isNaN(parsed.getTime())) return value;
  return parsed.toLocaleString(undefined, {
    month: 'short',
    day: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
  });
}

type MetricLike = {
  name: string;
  metadata?: Record<string, unknown> | null;
};

export function isJudgeMetric(metricOrName: string | MetricLike): boolean {
  if (typeof metricOrName === 'string') {
    return (
      metricOrName === 'plan_quality' ||
      metricOrName.startsWith('judge_') ||
      metricOrName.endsWith('_quality')
    );
  }
  const metadata = metricOrName.metadata || {};
  if (metadata && typeof metadata === 'object' && metadata.overall_5 != null) {
    return true;
  }
  return isJudgeMetric(metricOrName.name);
}

export function prettyLabel(name: string): string {
  return name
    .replace(/_/g, ' ')
    .replace(/\b\w/g, (char) => char.toUpperCase());
}
