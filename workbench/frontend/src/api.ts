import type {
  AgentInfo,
  AgentTestResponse,
  AgentsResponse,
  BatchJob,
  BatchListItem,
  CompareResponse,
  ConfigResponse,
  CreateAgentPayload,
  CreateTaskPayload,
  RunListItem,
  RunRecord,
  SubmitAgentResponse,
  SuiteInfo,
  SuitesResponse,
  TasksResponse,
  WorkbenchTask,
} from './types';

const BASE_URL = (import.meta.env.VITE_WORKBENCH_API_URL || '').replace(/\/+$/, '');
const ADMIN_KEY_STORAGE = 'verdict_admin_key';
const OWNER_TOKENS_STORAGE = 'verdict_owner_tokens';

function readOwnerTokens(): Record<string, string> {
  try {
    const raw = window.localStorage.getItem(OWNER_TOKENS_STORAGE);
    if (!raw) return {};
    const parsed = JSON.parse(raw);
    if (!parsed || typeof parsed !== 'object' || Array.isArray(parsed)) return {};
    const tokens: Record<string, string> = {};
    for (const [agentId, token] of Object.entries(parsed)) {
      if (typeof agentId === 'string' && typeof token === 'string' && token) {
        tokens[agentId] = token;
      }
    }
    return tokens;
  } catch {
    return {};
  }
}

let ownerTokens: Record<string, string> = readOwnerTokens();

function writeOwnerTokens(tokens: Record<string, string>): void {
  ownerTokens = tokens;
  try {
    if (Object.keys(tokens).length) {
      window.localStorage.setItem(OWNER_TOKENS_STORAGE, JSON.stringify(tokens));
    } else {
      window.localStorage.removeItem(OWNER_TOKENS_STORAGE);
    }
  } catch {
    // Ignore storage failures.
  }
}

export function getOwnedAgentIds(): string[] {
  return Object.keys(ownerTokens);
}

export function rememberOwnerToken(agentId: string, token: string): void {
  const cleaned = (token || '').trim();
  if (!agentId || !cleaned) return;
  writeOwnerTokens({ ...ownerTokens, [agentId]: cleaned });
}

export function forgetOwnerToken(agentId: string): void {
  if (!(agentId in ownerTokens)) return;
  const next = { ...ownerTokens };
  delete next[agentId];
  writeOwnerTokens(next);
}

export function getOwnerTokensHeader(): string | null {
  const values = Object.values(ownerTokens);
  return values.length ? values.join(',') : null;
}

let adminKey = '';
try {
  adminKey = window.localStorage.getItem(ADMIN_KEY_STORAGE) || '';
} catch {
  adminKey = '';
}

export function setAdminKey(value: string | null): void {
  adminKey = (value || '').trim();
  try {
    if (adminKey) window.localStorage.setItem(ADMIN_KEY_STORAGE, adminKey);
    else window.localStorage.removeItem(ADMIN_KEY_STORAGE);
  } catch {
    // Ignore storage failures (private browsing, etc.).
  }
}

export function hasAdminKey(): boolean {
  return Boolean(adminKey);
}

export class ApiError extends Error {
  status: number;
  constructor(message: string, status: number) {
    super(message);
    this.name = 'ApiError';
    this.status = status;
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let response: Response;
  try {
    response = await fetch(`${BASE_URL}${path}`, {
      ...init,
      headers: {
        ...(init?.body ? { 'Content-Type': 'application/json' } : {}),
        ...(adminKey ? { 'X-Workbench-Key': adminKey } : {}),
        ...(getOwnerTokensHeader() ? { 'X-Agent-Owner-Tokens': getOwnerTokensHeader() as string } : {}),
        ...(init?.headers || {}),
      },
    });
  } catch {
    throw new ApiError('Could not reach the Workbench API. Is the backend running?', 0);
  }

  let data: any = null;
  try {
    data = await response.json();
  } catch {
    // Keep data null and fall back to a generic message below.
  }
  if (!response.ok) {
    const detail =
      typeof data?.detail === 'string'
        ? data.detail
        : data?.detail
          ? JSON.stringify(data.detail)
          : `Request failed with HTTP ${response.status}`;
    throw new ApiError(detail, response.status);
  }
  return data as T;
}

export const workbenchApi = {
  getConfig: () => request<ConfigResponse>('/api/config'),
  verifyAdmin: () =>
    request<{ ok: boolean; admin_required: boolean }>('/api/admin/verify'),
  verifyOwnerToken: (agentId: string, token: string) =>
    request<{ ok: boolean; agent_id: string }>(
      `/api/agents/${encodeURIComponent(agentId)}/verify-owner`,
      { headers: { 'X-Agent-Owner-Tokens': token } }
    ),
  listTasks: (agentId?: string) =>
    request<TasksResponse>(
      agentId ? `/api/tasks?agent_id=${encodeURIComponent(agentId)}` : '/api/tasks'
    ),
  listSuites: (agentId?: string) =>
    request<SuitesResponse>(
      agentId ? `/api/suites?agent_id=${encodeURIComponent(agentId)}` : '/api/suites'
    ),
  importSuite: (payload: unknown) =>
    request<{ suite: SuiteInfo; task_count: number }>('/api/suites/import', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  deleteSuite: (suiteId: string) =>
    request<{ success: boolean }>(`/api/suites/${encodeURIComponent(suiteId)}`, {
      method: 'DELETE',
    }),
  createTask: (payload: CreateTaskPayload) =>
    request<{ task: WorkbenchTask }>('/api/tasks', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  deleteTask: (taskId: string) =>
    request<{ success: boolean }>(`/api/tasks/${encodeURIComponent(taskId)}`, {
      method: 'DELETE',
    }),
  listAgents: () => request<AgentsResponse>('/api/agents'),
  getAgent: (agentId: string) =>
    request<{ agent: AgentInfo }>(`/api/agents/${encodeURIComponent(agentId)}`),
  createAgent: (payload: CreateAgentPayload) =>
    request<{ agent: AgentInfo }>('/api/agents', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  submitAgent: (payload: CreateAgentPayload) =>
    request<SubmitAgentResponse>('/api/agents/submit', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  updateAgent: (
    agentId: string,
    payload: {
      name?: string;
      base_url?: string;
      description?: string;
      website_url?: string;
      api_key?: string;
      clear_api_key?: boolean;
      auth_header?: string;
      auth_scheme?: string;
      stream?: boolean;
    }
  ) =>
    request<{ agent: AgentInfo }>(`/api/agents/${encodeURIComponent(agentId)}`, {
      method: 'PUT',
      body: JSON.stringify(payload),
    }),
  deleteAgent: (agentId: string) =>
    request<{ success: boolean }>(`/api/agents/${encodeURIComponent(agentId)}`, {
      method: 'DELETE',
    }),
  testAgent: (agentId: string) =>
    request<AgentTestResponse>(`/api/agents/${encodeURIComponent(agentId)}/test`, {
      method: 'POST',
    }),
  listRuns: (agentId?: string, limit?: number) => {
    const params = new URLSearchParams();
    if (agentId) params.set('agent_id', agentId);
    if (limit) params.set('limit', String(limit));
    const query = params.toString();
    return request<{ runs: RunListItem[] }>(`/api/runs${query ? `?${query}` : ''}`);
  },
  getRun: (runId: string) =>
    request<RunRecord>(`/api/runs/${encodeURIComponent(runId)}`),
  deleteRun: (runId: string) =>
    request<{ success: boolean }>(`/api/runs/${encodeURIComponent(runId)}`, {
      method: 'DELETE',
    }),
  runTask: (payload: {
    task_id: string;
    suite?: string;
    agent_id?: string;
    judge: boolean;
    judge_threshold?: number;
    label?: string;
  }) =>
    request<RunRecord>('/api/runs', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  compare: (baseline: string, candidate: string) =>
    request<CompareResponse>(
      `/api/compare?baseline=${encodeURIComponent(baseline)}&candidate=${encodeURIComponent(candidate)}`
    ),
  startBatch: (payload: {
    suite: string;
    agent_id: string;
    judge?: boolean;
    judge_threshold?: number;
    tier?: string;
    task_ids?: string[];
    label?: string;
  }) =>
    request<BatchJob>('/api/batches', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  listBatches: (agentId?: string) =>
    request<{ batches: BatchListItem[] }>(
      agentId ? `/api/batches?agent_id=${encodeURIComponent(agentId)}` : '/api/batches'
    ),
  getBatch: (batchId: string) =>
    request<BatchJob>(`/api/batches/${encodeURIComponent(batchId)}`),
  cancelBatch: (batchId: string) =>
    request<BatchJob>(`/api/batches/${encodeURIComponent(batchId)}/cancel`, {
      method: 'POST',
    }),
  deleteBatch: (batchId: string) =>
    request<{ success: boolean }>(`/api/batches/${encodeURIComponent(batchId)}`, {
      method: 'DELETE',
    }),
};
