import { agentIdentity } from '../agentIdentity';
import type { AgentInfo } from '../types';

export function AgentMonogram({
  agent,
  size = 'md',
}: {
  agent: Pick<AgentInfo, 'id' | 'name'>;
  size?: 'sm' | 'md' | 'lg';
}) {
  const identity = agentIdentity(agent);
  return (
    <span
      className={`agent-monogram agent-monogram-${size}`}
      style={{ backgroundColor: identity.color }}
      aria-hidden="true"
    >
      {identity.monogram}
    </span>
  );
}
