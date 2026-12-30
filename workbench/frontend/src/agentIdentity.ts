import type { AgentInfo } from './types';

export interface AgentIdentity {
  color: string;
  soft: string;
  monogram: string;
}

const IDENTITIES: Record<string, { color: string; soft: string }> = {
  'roamly-ai': { color: '#245442', soft: '#e1ebe5' },
  'recipe-agent': { color: '#b4532a', soft: '#f7e7dc' },
};

const PALETTE: Array<{ color: string; soft: string }> = [
  { color: '#245442', soft: '#e1ebe5' },
  { color: '#b4532a', soft: '#f7e7dc' },
  { color: '#9c6a14', soft: '#f6eedb' },
  { color: '#6f4059', soft: '#f0e3ea' },
  { color: '#2f5f6b', soft: '#e2edef' },
];

function hash(value: string): number {
  let result = 0;
  for (let index = 0; index < value.length; index += 1) {
    result = (result * 31 + value.charCodeAt(index)) >>> 0;
  }
  return result;
}

function monogramFor(name: string): string {
  const firstWord = name.trim().split(/\s+/).filter(Boolean)[0] || 'A';
  return firstWord.charAt(0).toUpperCase() + firstWord.slice(1, 2).toLowerCase();
}

export function agentIdentity(agent: Pick<AgentInfo, 'id' | 'name'>): AgentIdentity {
  const preset =
    IDENTITIES[agent.id] || PALETTE[hash(agent.id || agent.name) % PALETTE.length];
  return { ...preset, monogram: monogramFor(agent.name) };
}
