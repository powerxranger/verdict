import { useEffect, useState } from 'react';
import { Link, Navigate, Route, Routes } from 'react-router-dom';
import { workbenchApi } from './api';
import type { AgentInfo, ConfigResponse } from './types';
import { errorMessage } from './utils';
import { HomePage } from './pages/HomePage';
import { AgentPage } from './pages/AgentPage';

export default function App() {
  const [config, setConfig] = useState<ConfigResponse | null>(null);
  const [agents, setAgents] = useState<AgentInfo[]>([]);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState('');

  const refreshAgents = async () => {
    const data = await workbenchApi.listAgents();
    setAgents(data.agents);
  };

  useEffect(() => {
    let cancelled = false;
    (async () => {
      try {
        const [configData, agentsData] = await Promise.all([
          workbenchApi.getConfig(),
          workbenchApi.listAgents(),
        ]);
        if (cancelled) return;
        setConfig(configData);
        setAgents(agentsData.agents);
        setLoadError('');
      } catch (err) {
        if (!cancelled) setLoadError(errorMessage(err));
      } finally {
        if (!cancelled) setLoading(false);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, []);

  if (loading) {
    return (
      <div className="app-shell center-screen">
        <div className="spinner" />
        <p>Loading Verdict Workbench...</p>
      </div>
    );
  }

  return (
    <div className="app-shell">
      <header className="topbar">
        <div className="brand-lockup">
          <div className="brand-mark" aria-hidden="true">
            V
          </div>
          <div>
            <div className="eyebrow">Agent Evaluation Harness</div>
            <h1>
              <Link to="/" className="brand-link">
                Verdict Workbench
              </Link>
            </h1>
            <p className="subtitle">
              Connect an HTTP agent, import a suite, run live, inspect traces and judge scores, then
              compare versions.
            </p>
          </div>
        </div>
        <div className="topbar-status">
          {config && (
            <div className="status-cluster">
              <span
                className={`status-badge ${config.judge_available ? 'status-ok' : 'status-neutral'}`}
              >
                <span className="status-dot" />
                Judge {config.judge_available ? 'Ready' : 'Unavailable'}
              </span>
              <span className={`status-badge ${config.durable ? 'status-ok' : 'status-neutral'}`}>
                <span className="status-dot" />
                Storage {config.storage === 'postgres' ? 'Postgres' : 'SQLite'} {'\u00b7'}{' '}
                {config.durable ? 'Durable' : 'Local'}
              </span>
            </div>
          )}
        </div>
      </header>

      {loadError && (
        <div className="error-box banner-error">
          {loadError} Check that the Workbench API is running and VITE_WORKBENCH_API_URL points at it.
        </div>
      )}

      <Routes>
        <Route
          path="/"
          element={
            <HomePage config={config} agents={agents} onAgentsChanged={refreshAgents} />
          }
        />
        <Route
          path="/agents/:agentId/*"
          element={
            <AgentPage config={config} agents={agents} refreshAgents={refreshAgents} />
          }
        />
        <Route path="*" element={<Navigate to="/" replace />} />
      </Routes>
    </div>
  );
}
