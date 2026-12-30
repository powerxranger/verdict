import type { WorkbenchTask } from '../types';

export function ExpectedChips({ task }: { task: WorkbenchTask }) {
  const expected = task.expected || {};
  const chips: string[] = [];
  if (Array.isArray(expected.must_mention) && expected.must_mention.length) {
    chips.push(`mentions: ${expected.must_mention.join(', ')}`);
  }
  if (Array.isArray(expected.must_not_mention) && expected.must_not_mention.length) {
    chips.push(`must not mention: ${expected.must_not_mention.join(', ')}`);
  }
  if (typeof expected.regex === 'string' && expected.regex.trim()) {
    chips.push(`regex: ${expected.regex}`);
  }
  if (expected.fields && typeof expected.fields === 'object') {
    chips.push(`fields: ${Object.keys(expected.fields as Record<string, unknown>).join(', ')}`);
  }
  if (Array.isArray(expected.checks) && expected.checks.length) {
    const types = Array.from(
      new Set(
        expected.checks
          .map((item) =>
            item && typeof item === 'object'
              ? String((item as Record<string, unknown>).type || '')
              : ''
          )
          .filter(Boolean)
      )
    );
    chips.push(`${expected.checks.length} checks: ${types.join(', ')}`);
  }
  if (!chips.length) chips.push('output present');
  return (
    <div className="meta-chips">
      {chips.map((chip) => (
        <span key={chip} className="chip">
          {chip}
        </span>
      ))}
    </div>
  );
}

export function PromptBlock({ task }: { task: WorkbenchTask }) {
  const turns = task.turns && task.turns.length > 0 ? task.turns : null;
  if (turns) {
    return (
      <div className="prompt-turns">
        {turns.map((turn, index) => (
          <div key={index} className="prompt-turn">
            <span className="turn-label">Turn {index + 1}</span>
            <span>{turn}</span>
          </div>
        ))}
      </div>
    );
  }
  return <div className="prompt-message">{task.message}</div>;
}
