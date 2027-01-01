export interface WorkbenchTask {
  id: string;
  agent_id?: string | null;
  message: string;
  turns?: string[] | null;
  expected: Record<string, unknown>;
  metadata: Record<string, unknown>;
  custom: boolean;
  imported?: boolean;
  suite?: string;
  ref?: string;
  tier_tags: string[];
}

export interface SuiteInfo {
  id: string;
  agent_id?: string | null;
  name: string;
  description: string;
  task_count: number;
  tiers: Record<string, string[]>;
  has_judge: boolean;
}

export interface SuitesResponse {
  suites: SuiteInfo[];
}

export interface TasksResponse {
  suite: string;
  description: string;
  tiers: Record<string, string[]>;
  suites?: SuiteInfo[];
  tasks: WorkbenchTask[];
}

export interface ConfigResponse {
  judge_available: boolean;
  storage: string;
  durable: boolean;
  limits: {
    runs_per_hour_per_ip: number;
    runs_per_hour_global: number;
    max_concurrent_runs: number;
    max_custom_tasks: number;
    batches_per_hour_per_ip: number;
    max_batch_tasks: number;
    max_concurrent_batches: number;
    submissions_per_hour_per_ip?: number;
  };
}

export interface MetricResult {
  name: string;
  passed?: boolean | null;
  score?: number | null;
  detail?: string | null;
  metadata?: Record<string, unknown>;
}

export interface TraceStep {
  name: string;
  input?: unknown;
  output?: unknown;
  status: 'ok' | 'error' | 'skipped';
  error?: string | null;
  started_at?: number | null;
  finished_at?: number | null;
  metadata?: Record<string, unknown>;
}

export interface Trace {
  task_id: string;
  input: Record<string, unknown>;
  output?: unknown;
  expected?: unknown;
  steps: TraceStep[];
  tool_calls: unknown[];
  latency_ms?: number | null;
  cost_usd?: number | null;
  metadata: Record<string, unknown>;
}

export interface RunResult {
  suite: string;
  agent: string;
  task_id: string;
  trace: Trace;
  metrics: MetricResult[];
  metadata: Record<string, unknown>;
  started_at: string;
  finished_at: string;
}

export interface RunSummary {
  passed: boolean;
  deterministic_passed: boolean;
  deterministic_passed_count: number;
  deterministic_total: number;
  judge_passed?: boolean | null;
  judge_score_5?: number | null;
  judge_error?: string | null;
  judge_model?: string | null;
  judge_criteria?: Record<string, number> | null;
  judge_rationales?: Record<string, string> | null;
  failed_metrics: string[];
  latency_ms?: number | null;
  cost_usd?: number | null;
  llm_calls?: number | null;
  model?: string | null;
}

export interface RunRecord {
  id: string;
  label: string;
  created_at: string;
  task_id: string;
  task_suite?: string | null;
  task_prompt: string;
  task_turns?: string[] | null;
  agent_id?: string;
  agent_name?: string;
  judge: boolean;
  judge_threshold: number;
  agent: string;
  suite: string;
  summary: RunSummary;
  result: RunResult;
}

export interface RunListItem {
  id: string;
  label: string;
  created_at: string;
  task_id: string;
  task_suite?: string | null;
  batch_id?: string | null;
  task_prompt: string;
  agent_id?: string;
  agent_name?: string;
  judge: boolean;
  summary: RunSummary;
}

export interface SplitDelta {
  split: string;
  baseline_runs: number;
  baseline_passed: number;
  baseline_pass_rate?: number | null;
  candidate_runs: number;
  candidate_passed: number;
  candidate_pass_rate?: number | null;
  pass_rate_delta?: number | null;
}

export interface MetricDelta {
  name: string;
  baseline_passed?: number | null;
  baseline_scored?: number | null;
  candidate_passed?: number | null;
  candidate_scored?: number | null;
  pass_rate_delta?: number | null;
  baseline_mean_score?: number | null;
  candidate_mean_score?: number | null;
  mean_score_delta?: number | null;
  baseline_count: number;
  candidate_count: number;
}

export interface TaskChange {
  task_id: string;
  change: 'regression' | 'improvement' | 'unchanged' | 'added' | 'removed';
  baseline_passed: number;
  baseline_runs: number;
  candidate_passed: number;
  candidate_runs: number;
  baseline_failed_metrics: string[];
  candidate_failed_metrics: string[];
}

export interface CompareReport {
  baseline: string;
  candidate: string;
  baseline_runs: number;
  candidate_runs: number;
  metric_deltas: MetricDelta[];
  split_deltas?: SplitDelta[];
  task_changes: TaskChange[];
  regressions: number;
  improvements: number;
  unchanged: number;
  added: number;
  removed: number;
  generated_at: string;
}

export interface RunRef {
  id: string;
  label: string;
  task_id: string;
  created_at: string;
  summary: RunSummary;
}

export interface CompareResponse {
  baseline: RunRef;
  candidate: RunRef;
  report: CompareReport;
}

export interface CreateTaskPayload {
  id?: string;
  agent_id?: string;
  message?: string;
  turns?: string[];
  expected?: Record<string, unknown>;
  metadata?: Record<string, unknown>;
}

export interface PreviousFullBatchStats {
  id: string;
  created_at?: string | null;
  run_count: number;
  passed_runs: number;
  pass_rate?: number | null;
  judge_avg_5?: number | null;
}

export interface AgentInfo {
  id: string;
  name: string;
  description?: string;
  website_url?: string;
  adapter: string;
  base_url: string;
  auth_header: string;
  auth_scheme: string;
  stream: boolean;
  built_in: boolean;
  has_auth: boolean;
  suite_count?: number;
  task_count?: number;
  run_count?: number;
  passed_runs?: number;
  pass_rate?: number | null;
  judge_avg_5?: number | null;
  last_run_at?: string | null;
  total_run_count?: number;
  stats_basis?: 'latest_full_batch' | 'all_runs';
  latest_batch_id?: string | null;
  latest_batch_at?: string | null;
  previous_full_batch?: PreviousFullBatchStats | null;
}

export interface AgentsResponse {
  agents: AgentInfo[];
}

export interface SubmitAgentResponse {
  agent: AgentInfo;
  owner_token: string;
  owner_token_once: boolean;
}

export interface CreateAgentPayload {
  id?: string;
  name: string;
  base_url: string;
  description?: string;
  website_url?: string;
  api_key?: string;
  auth_header?: string;
  auth_scheme?: string;
  stream?: boolean;
}

export interface AgentTestResponse {
  success: boolean;
  detail: string;
  latency_ms?: number | null;
  output?: unknown;
}

export interface BatchResultItem {
  run_id: string | null;
  task_id: string;
  passed: boolean;
  deterministic_passed: boolean;
  deterministic_passed_count: number;
  deterministic_total: number;
  judge_score_5?: number | null;
  judge_passed?: boolean | null;
  failed_metrics: string[];
  latency_ms?: number | null;
  cost_usd?: number | null;
  error?: string | null;
}

export interface BatchSummary {
  total: number;
  completed: number;
  passed: number;
  failed: number;
  pass_rate?: number | null;
  judge_avg_5?: number | null;
  latency_ms_total: number;
  cost_usd_total: number;
  errors: number;
}

export type BatchStatus = 'queued' | 'running' | 'completed' | 'cancelled' | 'failed' | 'interrupted';

export interface BatchJob {
  id: string;
  created_at: string;
  label: string;
  suite: string;
  suite_name: string;
  agent_id: string;
  agent_name: string;
  judge: boolean;
  judge_threshold: number;
  tier?: string | null;
  status: BatchStatus;
  total: number;
  completed: number;
  passed: number;
  current_task_id?: string | null;
  results: BatchResultItem[];
  summary: BatchSummary;
  error?: string | null;
  started_at?: string | null;
  completed_at?: string | null;
  cancelled_at?: string | null;
  cancel_requested?: boolean;
}

export type BatchListItem = Omit<BatchJob, 'results'>;
