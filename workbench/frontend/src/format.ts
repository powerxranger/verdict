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
