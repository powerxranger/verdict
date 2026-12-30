import { BrandMark } from './BrandMark';

export function Loader({
  label = 'Loading...',
  detail,
  variant = 'page',
}: {
  label?: string;
  detail?: string;
  variant?: 'page' | 'panel' | 'inline';
}) {
  return (
    <div className={`verdict-loader loader-${variant}`} role="status" aria-live="polite">
      <div className="loader-visual" aria-hidden="true">
        <span className="loader-ring ring-one" />
        <span className="loader-ring ring-two" />
        <span className="loader-core">
          <BrandMark />
        </span>
      </div>
      <div className="loader-copy">
        <div className="loader-label">{label}</div>
        {detail && <div className="loader-detail">{detail}</div>}
      </div>
      {variant !== 'inline' && (
        <div className="loader-pipeline" aria-hidden="true">
          <span className="loader-step">
            <span className="loader-step-dot" />
            Agent
          </span>
          <span className="loader-step">
            <span className="loader-step-dot" />
            Trace
          </span>
          <span className="loader-step">
            <span className="loader-step-dot" />
            Checks
          </span>
          <span className="loader-step">
            <span className="loader-step-dot" />
            Judge
          </span>
        </div>
      )}
    </div>
  );
}
