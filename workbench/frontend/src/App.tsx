import { useEffect, useState } from 'react';
import { Link, Navigate, Route, Routes, useLocation } from 'react-router-dom';
import { workbenchApi } from './api';
import type { AgentInfo, ConfigResponse } from './types';
import { errorMessage } from './utils';
import { Loader } from './components/Loader';
import { HomePage } from './pages/HomePage';
import { AgentPage } from './pages/AgentPage';

const LOAD_MESSAGES = [
  'Initializing Verdict...',
  'Loading agent registry...',
  'Hydrating workspaces...',
  'Syncing recent runs...',
];

export default function App() {
  const location = useLocation();
  const [config, setConfig] = useState<ConfigResponse | null>(null);
  const [agents, setAgents] = useState<AgentInfo[]>([]);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState('');
  const [loadStep, setLoadStep] = useState(0);

  const refreshAgents = async () => {
    const data = await workbenchApi.listAgents();
    setAgents(data.agents);
  };

  useEffect(() => {
    if (!loading) return;
    const timer = window.setInterval(() => {
      setLoadStep((current) => (current + 1) % LOAD_MESSAGES.length);
    }, 900);
    return () => window.clearInterval(timer);
  }, [loading]);

  const sectionKey = location.pathname.startsWith('/agents/')
    ? location.pathname.split('/').slice(0, 3).join('/')
    : location.pathname;

  useEffect(() => {
    window.scrollTo({ top: 0, behavior: 'smooth' });
  }, [sectionKey]);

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
      <div className="loader-screen">
        <Loader
          variant="page"
          label={LOAD_MESSAGES[loadStep]}
          detail="Agent-agnostic evaluation workbench"
        />
        <div className="loader-screen-footer">
          JSON + SSE transport {'\u00b7'} Declarative checks {'\u00b7'} Rubric judge {'\u00b7'} Durable history
        </div>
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

      <div className="route-view" key={sectionKey}>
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
    </div>
  );
}
