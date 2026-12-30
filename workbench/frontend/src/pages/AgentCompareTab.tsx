import { useEffect, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { workbenchApi } from '../api';
import type { AgentInfo, RunListItem } from '../types';
import { CompareView } from '../components/CompareView';
import { Loader } from '../components/Loader';
import { errorMessage } from '../utils';

export function AgentCompareTab({ agent }: { agent: AgentInfo }) {
  const navigate = useNavigate();
  const [runs, setRuns] = useState<RunListItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    workbenchApi
      .listRuns(agent.id, 200)
      .then((data) => {
        if (!cancelled) setRuns(data.runs);
      })
      .catch((err) => {
        if (!cancelled) setError(errorMessage(err));
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [agent.id]);

  if (loading) {
    return (
      <div className="panel loader-panel">
        <Loader variant="panel" label="Loading runs" detail="Preparing run history for comparison" />
      </div>
    );
  }

  return (
    <div className="agent-tab-stack">
      {error && <div className="error-box">{error}</div>}
      <CompareView
        runs={runs}
        runHref={`/agents/${agent.id}/run`}
        onInspect={(runId) => navigate(`/agents/${agent.id}/run?run=${encodeURIComponent(runId)}`)}
      />
    </div>
  );
}
