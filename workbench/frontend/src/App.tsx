import { useEffect, useState } from 'react';
import {
  Link,
  Navigate,
  NavLink,
  Route,
  Routes,
  useLocation,
} from 'react-router-dom';
import { getOwnedAgentIds, hasAdminKey, setAdminKey, workbenchApi } from './api';
import type { AgentInfo, ConfigResponse } from './types';
import { errorMessage } from './utils';
import { Loader } from './components/Loader';
import { BrandMark } from './components/BrandMark';
import { AdminModal } from './components/AdminModal';
import { HomePage } from './pages/HomePage';
import { AgentPage } from './pages/AgentPage';
import { AgentsDirectoryPage } from './pages/AgentsDirectoryPage';
import { MethodologyPage } from './pages/MethodologyPage';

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
  const [adminUnlocked, setAdminUnlocked] = useState(false);
  const [adminModalOpen, setAdminModalOpen] = useState(false);
  const [ownedAgentIds, setOwnedAgentIds] = useState<string[]>(() => getOwnedAgentIds());

  const refreshAgents = async () => {
    const data = await workbenchApi.listAgents();
    setAgents(data.agents);
    setOwnedAgentIds(getOwnedAgentIds());
  };

  useEffect(() => {
    if (!loading) return;
    const timer = window.setInterval(() => {
      setLoadStep((current) => (current + 1) % LOAD_MESSAGES.length);
    }, 900);
    return () => window.clearInterval(timer);
  }, [loading]);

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
        if (!configData.admin_required) {
          setAdminUnlocked(true);
        } else if (hasAdminKey()) {
          try {
            await workbenchApi.verifyAdmin();
            if (!cancelled) setAdminUnlocked(true);
          } catch {
            setAdminKey(null);
            if (!cancelled) setAdminUnlocked(false);
          }
        }
        if (!cancelled) setOwnedAgentIds(getOwnedAgentIds());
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

  const sectionKey =
    location.pathname === '/agents'
      ? '/agents'
      : location.pathname.startsWith('/agents/')
        ? location.pathname.split('/').slice(0, 3).join('/')
        : location.pathname;

  useEffect(() => {
    window.scrollTo({ top: 0, behavior: 'smooth' });
  }, [sectionKey]);

  const lockAdmin = () => {
    setAdminKey(null);
    setAdminUnlocked(!config?.admin_required);
  };

  const canEdit = adminUnlocked || !config?.admin_required;
  const navClass = ({ isActive }: { isActive: boolean }) =>
    isActive ? 'nav-link active' : 'nav-link';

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
      <header className="navbar">
        <Link to="/" className="navbar-brand">
          <BrandMark className="brand-mark" />
          <span>Verdict</span>
        </Link>
        <nav className="navbar-links" aria-label="Primary navigation">
          <NavLink to="/" end className={navClass}>
            Home
          </NavLink>
          <NavLink to="/agents" end className={navClass}>
            Agents
          </NavLink>
          {agents.slice(0, 6).map((agent) => (
            <NavLink key={agent.id} to={`/agents/${agent.id}`} className={navClass}>
              {agent.name}
            </NavLink>
          ))}
          <NavLink to="/methodology" className={navClass}>
            Methodology
          </NavLink>
        </nav>
        <div className="navbar-actions">
          {config && (
            <span
              className="nav-status"
              title={`Judge ${config.judge_available ? 'ready' : 'unavailable'} · Storage ${config.storage}${config.durable ? ' (durable)' : ''}`}
            >
              <span className={`nav-status-dot ${config.judge_available ? 'ok' : ''}`} />
              {config.storage === 'postgres' ? 'Postgres' : 'SQLite'}
            </span>
          )}
          <a
            className="nav-link nav-external"
            href="https://github.com/powerxranger/verdict"
            target="_blank"
            rel="noreferrer"
          >
            GitHub {'\u2197'}
          </a>
          {canEdit ? (
            <Link to="/#connect" className="primary-button compact nav-connect">
              + Connect
            </Link>
          ) : (
            <button className="primary-button compact" onClick={() => setAdminModalOpen(true)}>
              Unlock Admin
            </button>
          )}
          {config?.admin_required && adminUnlocked && (
            <button className="secondary-button compact" onClick={lockAdmin}>
              Lock
            </button>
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
              <HomePage
                config={config}
                adminUnlocked={canEdit}
                onAgentsChanged={refreshAgents}
              />
            }
          />
          <Route path="/agents" element={<AgentsDirectoryPage agents={agents} />} />
          <Route path="/methodology" element={<MethodologyPage />} />
          <Route
            path="/agents/:agentId/*"
            element={
              <AgentPage
                config={config}
                agents={agents}
                refreshAgents={refreshAgents}
                adminCanEdit={canEdit}
                ownedAgentIds={ownedAgentIds}
              />
            }
          />
          <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
      </div>

      {adminModalOpen && (
        <AdminModal
          onClose={() => setAdminModalOpen(false)}
          onUnlocked={() => {
            setAdminUnlocked(true);
            setAdminModalOpen(false);
          }}
        />
      )}
    </div>
  );
}
