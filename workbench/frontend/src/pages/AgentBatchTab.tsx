import { useEffect, useState } from 'react';
import { useNavigate, useSearchParams } from 'react-router-dom';
import { workbenchApi } from '../api';
import type { AgentInfo, BatchJob, BatchListItem } from '../types';
import { BatchPanel } from '../components/BatchPanel';
import { Loader } from '../components/Loader';
import { errorMessage } from '../utils';

export function AgentBatchTab({
  agent,
  canEdit,
  refreshAgents,
}: {
  agent: AgentInfo;
  canEdit: boolean;
  refreshAgents: () => Promise<void>;
}) {
  const navigate = useNavigate();
  const [searchParams] = useSearchParams();
  const batchParam = searchParams.get('batch');
  const [batches, setBatches] = useState<BatchListItem[]>([]);
  const [selectedBatch, setSelectedBatch] = useState<BatchJob | null>(null);
  const [error, setError] = useState('');
  const [loading, setLoading] = useState(true);

  const refreshBatches = async () => {
    try {
      const data = await workbenchApi.listBatches(agent.id);
      setBatches(data.batches);
    } catch (err) {
      setError(errorMessage(err));
    }
  };

  useEffect(() => {
    let cancelled = false;
    (async () => {
      try {
        const data = await workbenchApi.listBatches(agent.id);
        if (cancelled) return;
        setBatches(data.batches);
        const wantedId = batchParam || data.batches[0]?.id;
        if (wantedId) {
          const job = await workbenchApi.getBatch(wantedId);
          if (job.agent_id && job.agent_id !== agent.id) {
            navigate(`/agents/${job.agent_id}/batch?batch=${encodeURIComponent(job.id)}`, {
              replace: true,
            });
            return;
          }
          if (!cancelled) setSelectedBatch(job);
        } else {
          setSelectedBatch(null);
        }
      } catch (err) {
        if (!cancelled) setError(errorMessage(err));
      } finally {
        if (!cancelled) setLoading(false);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [agent.id, batchParam, navigate]);

  useEffect(() => {
    if (!selectedBatch) return;
    if (selectedBatch.status !== 'queued' && selectedBatch.status !== 'running') return;
    let cancelled = false;
    const timer = window.setInterval(async () => {
      try {
        const latest = await workbenchApi.getBatch(selectedBatch.id);
        if (cancelled) return;
        setSelectedBatch(latest);
        if (latest.status !== 'queued' && latest.status !== 'running') {
          await refreshBatches();
          refreshAgents().catch(() => {});
        }
      } catch {
        // Ignore transient polling errors; the next tick retries.
      }
    }, 1500);
    return () => {
      cancelled = true;
      window.clearInterval(timer);
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [selectedBatch?.id, selectedBatch?.status]);

  const selectBatch = async (batchId: string) => {
    setError('');
    try {
      const job = await workbenchApi.getBatch(batchId);
      setSelectedBatch(job);
      navigate(`/agents/${agent.id}/batch?batch=${encodeURIComponent(batchId)}`, { replace: true });
    } catch (err) {
      setError(errorMessage(err));
    }
  };

  const cancelBatch = async (batchId: string) => {
    try {
      await workbenchApi.cancelBatch(batchId);
      setSelectedBatch(await workbenchApi.getBatch(batchId));
      await refreshBatches();
    } catch (err) {
      setError(errorMessage(err));
    }
  };

  const deleteBatch = async (batchId: string) => {
    if (!window.confirm('Delete this batch record? Individual task runs remain in Runs.')) return;
    try {
      await workbenchApi.deleteBatch(batchId);
      if (selectedBatch?.id === batchId) setSelectedBatch(null);
      navigate(`/agents/${agent.id}/batch`, { replace: true });
      await refreshBatches();
      refreshAgents().catch(() => {});
    } catch (err) {
      setError(errorMessage(err));
    }
  };

  if (loading) {
    return (
      <div className="panel loader-panel">
        <Loader variant="panel" label="Loading batch runs" detail="Fetching batch progress, results, and summaries" />
      </div>
    );
  }

  return (
    <div className="agent-tab-stack">
      <BatchPanel
        agentId={agent.id}
        canEdit={canEdit}
        batches={batches}
        selectedBatch={selectedBatch}
        error={error}
        onSelectBatch={selectBatch}
        onCancel={cancelBatch}
        onDelete={deleteBatch}
        onInspectRun={(runId) =>
          navigate(`/agents/${agent.id}/run?run=${encodeURIComponent(runId)}`)
        }
        onRefresh={refreshBatches}
      />
    </div>
  );
}
