import { useEffect, useRef, useState } from 'react';
import { Link, useLocation } from 'react-router-dom';
import type { AgentInfo } from '../types';
import { AgentMonogram } from './AgentMonogram';

export function AgentsMenu({ agents }: { agents: AgentInfo[] }) {
  const location = useLocation();
  const [open, setOpen] = useState(false);
  const [offsetLeft, setOffsetLeft] = useState(0);
  const rootRef = useRef<HTMLDivElement | null>(null);
  const buttonRef = useRef<HTMLButtonElement | null>(null);
  const active = location.pathname === '/agents' || location.pathname.startsWith('/agents/');

  useEffect(() => {
    setOpen(false);
  }, [location.pathname]);

  useEffect(() => {
    if (!open) return;
    const handlePointer = (event: MouseEvent | TouchEvent) => {
      if (rootRef.current && !rootRef.current.contains(event.target as Node)) {
        setOpen(false);
      }
    };
    const handleKey = (event: KeyboardEvent) => {
      if (event.key === 'Escape') {
        setOpen(false);
        buttonRef.current?.focus();
      }
    };
    const handleResize = () => setOpen(false);
    document.addEventListener('mousedown', handlePointer);
    document.addEventListener('touchstart', handlePointer);
    document.addEventListener('keydown', handleKey);
    window.addEventListener('resize', handleResize);
    return () => {
      document.removeEventListener('mousedown', handlePointer);
      document.removeEventListener('touchstart', handlePointer);
      document.removeEventListener('keydown', handleKey);
      window.removeEventListener('resize', handleResize);
    };
  }, [open]);

  const toggleMenu = () => {
    if (open) {
      setOpen(false);
      return;
    }
    const rect = buttonRef.current?.getBoundingClientRect();
    if (rect) {
      const panelWidth = Math.min(280, window.innerWidth - 32);
      const maxLeft = Math.max(16, window.innerWidth - panelWidth - 16);
      const visibleLeft = Math.min(Math.max(rect.left, 16), maxLeft);
      setOffsetLeft(Math.round(visibleLeft - rect.left));
    } else {
      setOffsetLeft(0);
    }
    setOpen(true);
  };

  return (
    <div className="agents-menu" ref={rootRef}>
      <button
        type="button"
        ref={buttonRef}
        className={
          active || open ? 'nav-link nav-menu-trigger active' : 'nav-link nav-menu-trigger'
        }
        aria-expanded={open}
        aria-controls="agents-menu-panel"
        aria-haspopup="true"
        onClick={toggleMenu}
      >
        Agents
        <svg className="nav-caret" viewBox="0 0 12 12" aria-hidden="true" focusable="false">
          <path
            d="M2.5 4.5 6 8l3.5-3.5"
            fill="none"
            stroke="currentColor"
            strokeWidth="1.6"
            strokeLinecap="round"
            strokeLinejoin="round"
          />
        </svg>
      </button>
      {open && (
        <div
          className="agents-menu-panel"
          id="agents-menu-panel"
          style={{ left: `${offsetLeft}px` }}
        >
          <div className="agents-menu-card">
            <Link
              to="/agents"
              className="agents-menu-item agents-menu-all"
              onClick={() => setOpen(false)}
            >
              <span>All Agents</span>
              <span className="agents-menu-arrow" aria-hidden="true">
                {'\u2192'}
              </span>
            </Link>
            {agents.length > 0 && <div className="agents-menu-divider" role="separator" />}
            <div className="agents-menu-list">
              {agents.map((agent) => (
                <Link
                  key={agent.id}
                  to={`/agents/${agent.id}`}
                  className="agents-menu-item"
                  onClick={() => setOpen(false)}
                >
                  <span className="agents-menu-agent">
                    <AgentMonogram agent={agent} size="sm" />
                    <span className="agents-menu-name">{agent.name}</span>
                  </span>
                  <span className="agents-menu-meta">
                    {agent.pass_rate != null
                      ? `${Math.round(agent.pass_rate * 100)}% pass`
                      : 'No runs'}
                  </span>
                </Link>
              ))}
              {agents.length === 0 && (
                <div className="agents-menu-empty">No public agents yet.</div>
              )}
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
