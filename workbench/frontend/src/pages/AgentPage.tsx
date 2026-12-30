import { useEffect, useState } from 'react';
import { Link, Navigate, NavLink, Route, Routes, useNavigate, useParams } from 'react-router-dom';
import { workbenchApi } from '../api';
import type { AgentInfo, AgentTestResponse, ConfigResponse } from '../types';
import { AgentEditModal } from '../components/AgentEditModal';
import { errorMessage } from '../utils';
import { AgentTasksTab } from './AgentTasksTab';
import { AgentRunTab } from './AgentRunTab';
import { AgentHistoryTab } from './AgentHistoryTab';
import { AgentCompareTab } from './AgentCompareTab';
import { AgentBatchTab } from './AgentBatchTab';

export function AgentPage({
  config,
  agents,
  refreshAgents,
}: {
  config: ConfigResponse | null;
  agents: AgentInfo[];
  refreshAgents: () => Promise<void>;
}) {
  const { agentId } = useParams<{ agentId: string }>();
  const navigate = useNavigate();
  const agent = agents.find((item) => item.id === agentId) || null;
  const [editOpen, setEditOpen] = useState(false);
  const [testing, setTesting] = useState(false);
  const [testResult, setTestResult] = useState<AgentTestResponse | null>(null);

  useEffect(() => {
    setTestResult(null);
  }, [agentId]);

  if (!agent) {
    return (
      <div className="panel empty-panel">
        <div className="eyebrow">Not Found</div>
        <h2>Agent "{agentId}" was not found</h2>
        <p className="muted">It may have been deleted. Return to the home page to choose an agent.</p>
        <p>
          <Link className="primary-button compact" to="/">
            Back to Home
          </Link>
        </p>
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
    if (!window.confirm(`Delete agent "${agent.name}" and return to the home page?`)) return;
    try {
      await workbenchApi.deleteAgent(agent.id);
      await refreshAgents();
      navigate('/');
    } catch (err) {
      setTestResult({ success: false, detail: errorMessage(err) });
    }
  };

  const tabClass = ({ isActive }: { isActive: boolean }) =>
    isActive ? 'agent-tab active' : 'agent-tab';

  return (
    <div className="agent-page">
      <section className="panel agent-header-panel">
        <div className="agent-header-main">
          <Link to="/" className="back-link">
            {'\u2190'} All Agents
          </Link>
          <div className="eyebrow">Agent Workspace</div>
          <h1>{agent.name}</h1>
          <div className="meta-line">
            <span className="mono">{agent.id}</span>
            <span className="mono">{agent.base_url}</span>
          </div>
          <div className="agent-header-badges">
            <span className="badge">{agent.stream ? 'SSE Stream' : 'JSON Response'}</span>
            {agent.has_auth && <span className="badge">Auth Configured</span>}
            <span className="badge">{agent.suite_count ?? 0} Suites</span>
            <span className="badge">{agent.task_count ?? 0} Tasks</span>
            <span className="badge">{agent.run_count ?? 0} Runs</span>
          </div>
        </div>
        <div className="agent-actions">
          <button
            className="secondary-button compact"
            onClick={() => void testConnection()}
            disabled={testing}
          >
            {testing ? 'Testing...' : 'Test Connection'}
          </button>
          <button className="secondary-button compact" onClick={() => setEditOpen(true)}>
            Edit Agent
          </button>
          <button className="secondary-button compact danger" onClick={() => void deleteAgent()}>
            Delete Agent
          </button>
        </div>
        {testResult && (
          <div className={`agent-test-result agent-header-result ${testResult.success ? 'pass' : 'fail'}`}>
            {testResult.success ? 'Connection OK' : 'Connection Failed'}: {testResult.detail}
            {typeof testResult.latency_ms === 'number' ? ` (${testResult.latency_ms} ms)` : ''}
          </div>
        )}
      </section>

      <nav className="agent-tabs" aria-label="Agent workspace tabs">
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
        <Route index element={<Navigate to="tasks" replace />} />
        <Route
          path="tasks"
          element={
            <AgentTasksTab agent={agent} config={config} onAgentChanged={refreshAgents} />
          }
        />
        <Route path="run" element={<AgentRunTab agent={agent} config={config} />} />
        <Route path="history" element={<AgentHistoryTab agent={agent} />} />
        <Route path="compare" element={<AgentCompareTab agent={agent} />} />
        <Route path="batch" element={<AgentBatchTab agent={agent} />} />
        <Route path="*" element={<Navigate to="tasks" replace />} />
      </Routes>

      {editOpen && (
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
