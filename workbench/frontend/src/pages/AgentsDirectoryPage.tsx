import { Link } from 'react-router-dom';
import type { AgentInfo } from '../types';
import { formatDate, formatScore } from '../format';

export function AgentsDirectoryPage({ agents }: { agents: AgentInfo[] }) {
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
        <div className="directory-list">
          {agents.map((agent) => (
            <article key={agent.id} className="panel directory-row">
              <div className="directory-main">
                <div className="directory-title-row">
                  <h2>
                    <Link to={`/agents/${agent.id}`}>{agent.name}</Link>
                  </h2>
                  <span className="badge">{agent.stream ? 'SSE' : 'JSON'}</span>
                  {agent.has_auth && <span className="badge">Auth</span>}
                </div>
                {agent.description && <p className="directory-desc">{agent.description}</p>}
                <div className="directory-url mono">{agent.base_url}</div>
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
                  <span>Runs</span>
                  <strong>{agent.run_count ?? 0}</strong>
                </div>
                <div>
                  <span>Pass Rate</span>
                  <strong>
                    {agent.pass_rate != null ? `${Math.round(agent.pass_rate * 100)}%` : '—'}
                  </strong>
                </div>
                <div>
                  <span>Judge Avg</span>
                  <strong>{formatScore(agent.judge_avg_5)}</strong>
                </div>
              </div>
              <div className="directory-foot">
                <span className="muted small">
                  {agent.last_run_at ? `Last run ${formatDate(agent.last_run_at)}` : 'No runs yet'}
                </span>
                <Link className="primary-button compact" to={`/agents/${agent.id}`}>
                  Open Workspace
                </Link>
              </div>
            </article>
          ))}
        </div>
      )}
    </div>
  );
}
