import { useMemo, useState } from 'react';
import { Link } from 'react-router-dom';
import type { AgentInfo } from '../types';
import { formatDate, formatScore, previousFullBatchDelta } from '../format';
import { AgentMonogram } from '../components/AgentMonogram';

type SortKey = 'default' | 'name' | 'pass_rate' | 'judge' | 'runs' | 'last_run';
type TransportFilter = 'all' | 'sse' | 'json';
type AccessFilter = 'all' | 'auth' | 'open';

const SORT_OPTIONS: Array<{ value: SortKey; label: string }> = [
  { value: 'default', label: 'Default order' },
  { value: 'name', label: 'Name (A\u2013Z)' },
  { value: 'pass_rate', label: 'Pass Rate (high \u2192 low)' },
  { value: 'judge', label: 'Judge Avg (high \u2192 low)' },
  { value: 'runs', label: 'Most Runs' },
  { value: 'last_run', label: 'Last Run (newest)' },
];

function compareDesc(a: number | null | undefined, b: number | null | undefined): number {
  const aMissing = a === null || a === undefined;
  const bMissing = b === null || b === undefined;
  if (aMissing && bMissing) return 0;
  if (aMissing) return 1;
  if (bMissing) return -1;
  return (b as number) - (a as number);
}

function compareLastRun(a: AgentInfo, b: AgentInfo): number {
  if (!a.last_run_at && !b.last_run_at) return 0;
  if (!a.last_run_at) return 1;
  if (!b.last_run_at) return -1;
  return b.last_run_at.localeCompare(a.last_run_at);
}

function byName(a: AgentInfo, b: AgentInfo): number {
  return a.name.localeCompare(b.name, undefined, { sensitivity: 'base' });
}

function BatchDelta({ agent }: { agent: AgentInfo }) {
  const delta = previousFullBatchDelta(agent);
  if (!delta) return null;
  return <span className={`stat-delta ${delta.tone}`}>{delta.compactLabel}</span>;
}

function sortAgents(agents: AgentInfo[], sort: SortKey): AgentInfo[] {
  if (sort === 'default') return agents;
  const indexed = agents.map((agent, index) => ({ agent, index }));
  indexed.sort((left, right) => {
    const a = left.agent;
    const b = right.agent;
    if (sort === 'name') return byName(a, b) || left.index - right.index;
    if (sort === 'pass_rate') {
      return (
        compareDesc(a.pass_rate, b.pass_rate) ||
        compareDesc(a.judge_avg_5, b.judge_avg_5) ||
        (b.run_count ?? 0) - (a.run_count ?? 0) ||
        byName(a, b)
      );
    }
    if (sort === 'judge') {
      return (
        compareDesc(a.judge_avg_5, b.judge_avg_5) ||
        compareDesc(a.pass_rate, b.pass_rate) ||
        byName(a, b)
      );
    }
    if (sort === 'runs') {
      return (b.run_count ?? 0) - (a.run_count ?? 0) || byName(a, b);
    }
    return compareLastRun(a, b) || byName(a, b);
  });
  return indexed.map((item) => item.agent);
}

export function AgentsDirectoryPage({ agents }: { agents: AgentInfo[] }) {
  const [query, setQuery] = useState('');
  const [sort, setSort] = useState<SortKey>('default');
  const [transport, setTransport] = useState<TransportFilter>('all');
  const [access, setAccess] = useState<AccessFilter>('all');

  const filtersActive =
    query.trim() !== '' || sort !== 'default' || transport !== 'all' || access !== 'all';

  const clearFilters = () => {
    setQuery('');
    setSort('default');
    setTransport('all');
    setAccess('all');
  };

  const visibleAgents = useMemo(() => {
    const needle = query.trim().toLowerCase();
    const filtered = agents.filter((agent) => {
      if (transport === 'sse' && !agent.stream) return false;
      if (transport === 'json' && agent.stream) return false;
      if (access === 'auth' && !agent.has_auth) return false;
      if (access === 'open' && agent.has_auth) return false;
      if (!needle) return true;
      const haystack = [
        agent.id,
        agent.name,
        agent.description ?? '',
        agent.base_url,
        agent.website_url ?? '',
      ]
        .join(' ')
        .toLowerCase();
      return haystack.includes(needle);
    });
    return sortAgents(filtered, sort);
  }, [agents, query, sort, transport, access]);

  return (
    <div className="directory-page">
      <div className="page-intro">
        <div className="eyebrow">Public Registry</div>
        <h1>Agents</h1>
        <p className="muted">
          Every agent workspace and its evaluation results are public. Open any agent to inspect its
          tasks, runs, judge scores, and comparisons.{' '}
          <Link className="link-button" to="/methodology">
            How scoring works {'\u2192'}
          </Link>
        </p>
      </div>

      {agents.length === 0 ? (
        <div className="panel empty-panel">
          <h3>No agents yet</h3>
          <p className="muted">Connect an agent from the home page to publish its workspace.</p>
        </div>
      ) : (
        <>
          <section className="panel directory-toolbar" aria-label="Search, sort, and filter agents">
            <div className="directory-search">
              <input
                className="search-input"
                value={query}
                onChange={(event) => setQuery(event.target.value)}
                placeholder="Search agents by name, description, or endpoint..."
                aria-label="Search agents"
              />
            </div>
            <div className="directory-controls">
              <label className="directory-control">
                <span>Sort</span>
                <select
                  className="filter-select"
                  value={sort}
                  onChange={(event) => setSort(event.target.value as SortKey)}
                >
                  {SORT_OPTIONS.map((option) => (
                    <option key={option.value} value={option.value}>
                      {option.label}
                    </option>
                  ))}
                </select>
              </label>
              <label className="directory-control">
                <span>Transport</span>
                <select
                  className="filter-select"
                  value={transport}
                  onChange={(event) => setTransport(event.target.value as TransportFilter)}
                >
                  <option value="all">All transports</option>
                  <option value="sse">SSE stream</option>
                  <option value="json">JSON response</option>
                </select>
              </label>
              <label className="directory-control">
                <span>Access</span>
                <select
                  className="filter-select"
                  value={access}
                  onChange={(event) => setAccess(event.target.value as AccessFilter)}
                >
                  <option value="all">All access</option>
                  <option value="auth">API key</option>
                  <option value="open">Open</option>
                </select>
              </label>
            </div>
          </section>

          <div className="directory-summary">
            <span className="muted small">
              Showing {visibleAgents.length} of {agents.length} agent
              {agents.length === 1 ? '' : 's'}
            </span>
            {filtersActive && (
              <button type="button" className="link-button" onClick={clearFilters}>
                Clear filters
              </button>
            )}
          </div>

          {visibleAgents.length === 0 ? (
            <div className="panel empty-panel">
              <h3>No agents match these filters</h3>
              <p className="muted">Try a different search term, transport, or access filter.</p>
              <button type="button" className="secondary-button compact" onClick={clearFilters}>
                Clear Filters
              </button>
            </div>
          ) : (
            <div className="directory-list">
              {visibleAgents.map((agent) => (
                <article key={agent.id} className="panel directory-row">
                  <div className="directory-main">
                    <div className="directory-identity">
                      <AgentMonogram agent={agent} size="md" />
                      <div className="directory-identity-text">
                        <div className="directory-title-row">
                          <h2>
                            <Link to={`/agents/${agent.id}`}>{agent.name}</Link>
                          </h2>
                          <span className="badge">{agent.stream ? 'SSE' : 'JSON'}</span>
                          {agent.has_auth && <span className="badge">Auth</span>}
                        </div>
                        {agent.description && (
                          <p className="directory-desc">{agent.description}</p>
                        )}
                        <div className="directory-url mono" title={agent.base_url}>
                          {agent.base_url}
                        </div>
                        {agent.website_url && (
                          <a
                            className="inline-site-link"
                            href={agent.website_url}
                            target="_blank"
                            rel="noreferrer"
                          >
                            Visit website {'\u2197'}
                          </a>
                        )}
                      </div>
                    </div>
                  </div>
                  <div className="directory-stats">
                    <div>
                      <span>Suites</span>
                      <strong>{agent.suite_count ?? 0}</strong>
                    </div>
                    <div>
                      <span>Tasks</span>
                      <strong>{agent.task_count ?? 0}</strong>
                    </div>
                    <div>
                      <span>Total Runs</span>
                      <strong>{agent.total_run_count ?? agent.run_count ?? 0}</strong>
                    </div>
                    <div className="stat-highlight">
                      <span>Pass Rate</span>
                      <strong>
                        {agent.pass_rate != null
                          ? `${Math.round(agent.pass_rate * 100)}%`
                          : '\u2014'}
                      </strong>
                      {agent.pass_rate != null && (
                        <span className="stat-meter" aria-hidden="true">
                          <span
                            style={{
                              width: `${Math.round(agent.pass_rate * 100)}%`,
                              background: 'var(--good)',
                            }}
                          />
                        </span>
                      )}
                      <BatchDelta agent={agent} />
                    </div>
                    <div className="stat-highlight">
                      <span>Judge Avg</span>
                      <strong>{formatScore(agent.judge_avg_5)}</strong>
                      {agent.judge_avg_5 != null && (
                        <span className="stat-meter" aria-hidden="true">
                          <span
                            style={{
                              width: `${Math.min(100, (agent.judge_avg_5 / 5) * 100)}%`,
                              background: 'var(--rust)',
                            }}
                          />
                        </span>
                      )}
                    </div>
                  </div>
                  <div className="directory-foot">
                    <span className="muted small">
                      {agent.last_run_at
                        ? `Last run ${formatDate(agent.last_run_at)}`
                        : 'No runs yet'}
                    </span>
                    <Link className="primary-button compact" to={`/agents/${agent.id}`}>
                      Open Workspace
                    </Link>
                  </div>
                </article>
              ))}
            </div>
          )}
        </>
      )}
    </div>
  );
}
