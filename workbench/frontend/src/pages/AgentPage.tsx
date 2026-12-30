import { useEffect, useState } from 'react';
import {
  Link,
  Navigate,
  NavLink,
  Route,
  Routes,
  useLocation,
  useNavigate,
  useParams,
} from 'react-router-dom';
import { forgetOwnerToken, workbenchApi } from '../api';
import type { AgentInfo, AgentTestResponse, ConfigResponse } from '../types';
import { AgentEditModal } from '../components/AgentEditModal';
import { OwnerTokenModal } from '../components/OwnerTokenModal';
import { errorMessage } from '../utils';
import { AgentTasksTab } from './AgentTasksTab';
import { AgentRunTab } from './AgentRunTab';
import { AgentHistoryTab } from './AgentHistoryTab';
import { AgentCompareTab } from './AgentCompareTab';
import { AgentBatchTab } from './AgentBatchTab';
import { AgentOverviewTab } from './AgentOverviewTab';

export function AgentPage({
  config,
  agents,
  refreshAgents,
  ownedAgentIds,
}: {
  config: ConfigResponse | null;
  agents: AgentInfo[];
  refreshAgents: () => Promise<void>;
  ownedAgentIds: string[];
}) {
  const { agentId } = useParams<{ agentId: string }>();
  const navigate = useNavigate();
  const location = useLocation();
  const agent = agents.find((item) => item.id === agentId) || null;
  const canEdit = Boolean(agent && ownedAgentIds.includes(agent.id));
  const [editOpen, setEditOpen] = useState(false);
  const [ownerModalOpen, setOwnerModalOpen] = useState(false);
  const [testing, setTesting] = useState(false);
  const [testResult, setTestResult] = useState<AgentTestResponse | null>(null);
  const [ownerTokenNotice, setOwnerTokenNotice] = useState(
    () => (location.state as { ownerToken?: string } | null)?.ownerToken || ''
  );

  useEffect(() => {
    setTestResult(null);
  }, [agentId]);

  useEffect(() => {
    const stateToken = (location.state as { ownerToken?: string } | null)?.ownerToken;
    if (stateToken) {
      setOwnerTokenNotice(stateToken);
      navigate(location.pathname + location.search, { replace: true, state: null });
    }
  }, [location.pathname, location.search, location.state, navigate]);

  if (!agent) {
    return (
      <div className="panel empty-panel">
        <div className="eyebrow">Not Found</div>
        <h2>Agent "{agentId}" was not found</h2>
        <p className="muted">
          It may have been deleted, or the link may be wrong. Browse the public registry to choose
          another agent.
        </p>
        <div className="agent-actions">
          <Link className="primary-button compact" to="/agents">
            Browse Agents
          </Link>
          <Link className="secondary-button compact" to="/#connect">
            Publish an Agent
          </Link>
        </div>
      </div>
    );
  }

  const testConnection = async () => {
    setTesting(true);
    try {
      const result = await workbenchApi.testAgent(agent.id);
      setTestResult(result);
    } catch (err) {
      setTestResult({ success: false, detail: errorMessage(err) });
    } finally {
      setTesting(false);
    }
  };

  const deleteAgent = async () => {
    if (!window.confirm(`Delete agent "${agent.name}" and return to the agents directory?`)) return;
    try {
      await workbenchApi.deleteAgent(agent.id);
      forgetOwnerToken(agent.id);
      await refreshAgents();
      navigate('/agents');
    } catch (err) {
      setTestResult({ success: false, detail: errorMessage(err) });
    }
  };

  const tabClass = ({ isActive }: { isActive: boolean }) =>
    isActive ? 'agent-tab active' : 'agent-tab';

  return (
    <div className="agent-page">
      {ownerTokenNotice && (
        <section className="panel owner-token-banner">
          <div className="owner-token-copy">
            <strong>Agent published.</strong>{' '}
            <span>
              This one-time owner token is saved in this browser. Copy it now to manage the agent
              from another browser or device (use <strong>Owner Token</strong> on this page to enter it).
            </span>
            <code className="owner-token-value">{ownerTokenNotice}</code>
          </div>
          <div className="agent-actions">
            <button
              className="secondary-button compact"
              onClick={() => void navigator.clipboard?.writeText(ownerTokenNotice)}
            >
              Copy Token
            </button>
            <button
              className="secondary-button compact"
              onClick={() => setOwnerTokenNotice('')}
            >
              Dismiss
            </button>
          </div>
        </section>
      )}
      <section className="panel agent-header-panel">
        <div className="agent-header-main">
          <Link to="/agents" className="back-link">
            {'\u2190'} All Agents
          </Link>
          <h1>{agent.name}</h1>
          <div className="agent-header-sub">
            <span className="mono" title={agent.base_url}>
              {agent.base_url}
            </span>
            <span>
              {agent.stream ? 'SSE' : 'JSON'}
              {agent.has_auth ? ' \u00b7 Auth' : ''} {'\u00b7'} {agent.suite_count ?? 0} suite
              {(agent.suite_count ?? 0) === 1 ? '' : 's'} {'\u00b7'} {agent.task_count ?? 0} tasks{' '}
              {'\u00b7'} {agent.run_count ?? 0} runs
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
          {canEdit && (
            <>
              <button
                className="secondary-button compact"
                onClick={() => void testConnection()}
                disabled={testing}
              >
                {testing ? 'Testing...' : 'Test'}
              </button>
              <button className="secondary-button compact" onClick={() => setEditOpen(true)}>
                Edit
              </button>
              <button className="secondary-button compact danger" onClick={() => void deleteAgent()}>
                Delete
              </button>
            </>
          )}
          {!canEdit && (
            <button
              className="secondary-button compact"
              onClick={() => setOwnerModalOpen(true)}
            >
              Owner Token
            </button>
          )}
        </div>
        {testResult && (
          <div className={`agent-test-result agent-header-result ${testResult.success ? 'pass' : 'fail'}`}>
            {testResult.success ? 'Connection OK' : 'Connection Failed'}: {testResult.detail}
            {typeof testResult.latency_ms === 'number' ? ` (${testResult.latency_ms} ms)` : ''}
          </div>
        )}
      </section>

      <nav className="agent-tabs" aria-label="Agent workspace tabs">
        <NavLink to={`/agents/${agent.id}`} end className={tabClass}>
          Overview
        </NavLink>
        <NavLink to={`/agents/${agent.id}/tasks`} className={tabClass}>
          Tasks
        </NavLink>
        <NavLink to={`/agents/${agent.id}/run`} className={tabClass}>
          Run &amp; Inspect
        </NavLink>
        <NavLink to={`/agents/${agent.id}/history`} className={tabClass}>
          Runs
        </NavLink>
        <NavLink to={`/agents/${agent.id}/compare`} className={tabClass}>
          Compare
        </NavLink>
        <NavLink to={`/agents/${agent.id}/batch`} className={tabClass}>
          Batch
        </NavLink>
      </nav>

      <Routes>
        <Route index element={<AgentOverviewTab agent={agent} />} />
        <Route
          path="tasks"
          element={
            <AgentTasksTab
              agent={agent}
              config={config}
              onAgentChanged={refreshAgents}
              canEdit={canEdit}
            />
          }
        />
        <Route
          path="run"
          element={<AgentRunTab agent={agent} config={config} canEdit={canEdit} />}
        />
        <Route path="history" element={<AgentHistoryTab agent={agent} canEdit={canEdit} />} />
        <Route path="compare" element={<AgentCompareTab agent={agent} />} />
        <Route path="batch" element={<AgentBatchTab agent={agent} canEdit={canEdit} />} />
        <Route path="*" element={<Navigate to={`/agents/${agent.id}`} replace />} />
      </Routes>

      {ownerModalOpen && !canEdit && (
        <OwnerTokenModal
          agent={agent}
          onClose={() => setOwnerModalOpen(false)}
          onUnlocked={async () => {
            await refreshAgents();
            setOwnerModalOpen(false);
          }}
        />
      )}

      {editOpen && canEdit && (
        <AgentEditModal
          agent={agent}
          onClose={() => setEditOpen(false)}
          onSaved={async () => {
            await refreshAgents();
            setEditOpen(false);
          }}
        />
      )}
    </div>
  );
}
