import type { ReactNode } from 'react';

function IconBase({ children, className }: { children: ReactNode; className?: string }) {
  return (
    <svg
      className={className ? `icon ${className}` : 'icon'}
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.7"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
      focusable="false"
    >
      {children}
    </svg>
  );
}

export function OverviewIcon({ className }: { className?: string }) {
  return (
    <IconBase className={className}>
      <path d="M4 20V11" />
      <path d="M10 20V4" />
      <path d="M16 20v-8" />
      <path d="M22 20H2" />
    </IconBase>
  );
}

export function TasksIcon({ className }: { className?: string }) {
  return (
    <IconBase className={className}>
      <path d="M9 6h11" />
      <path d="M9 12h11" />
      <path d="M9 18h11" />
      <path d="m3.5 6 1.4 1.4L7.5 4.8" />
      <path d="m3.5 12 1.4 1.4 2.6-2.6" />
      <path d="m3.5 18 1.4 1.4 2.6-2.6" />
    </IconBase>
  );
}

export function RunsIcon({ className }: { className?: string }) {
  return (
    <IconBase className={className}>
      <path d="M3.5 12a8.5 8.5 0 1 0 2.8-6.3" />
      <path d="M3.5 4.5v4.3h4.3" />
      <path d="M12 7.5V12l3 1.8" />
    </IconBase>
  );
}

export function BatchesIcon({ className }: { className?: string }) {
  return (
    <IconBase className={className}>
      <path d="M12 3 3 7.8l9 4.8 9-4.8L12 3Z" />
      <path d="m3 12 9 4.8 9-4.8" />
      <path d="m3 16.2 9 4.8 9-4.8" />
    </IconBase>
  );
}

export function ConnectIcon({ className }: { className?: string }) {
  return (
    <IconBase className={className}>
      <path d="M10 13.8a4 4 0 0 0 5.7 0l3.1-3.1a4 4 0 0 0-5.7-5.7l-1.5 1.5" />
      <path d="M14 10.2a4 4 0 0 0-5.7 0l-3.1 3.1a4 4 0 0 0 5.7 5.7l1.5-1.5" />
    </IconBase>
  );
}

export function SuiteIcon({ className }: { className?: string }) {
  return (
    <IconBase className={className}>
      <path d="M7 3h7l4 4v14H7a1 1 0 0 1-1-1V4a1 1 0 0 1 1-1Z" />
      <path d="M14 3v4h4" />
      <path d="M9.5 12h6" />
      <path d="M9.5 16h6" />
    </IconBase>
  );
}

export function CompareIcon({ className }: { className?: string }) {
  return (
    <IconBase className={className}>
      <path d="M4 7h13" />
      <path d="m13.5 3.5 3.5 3.5-3.5 3.5" />
      <path d="M20 17H7" />
      <path d="m10.5 13.5-3.5 3.5 3.5 3.5" />
    </IconBase>
  );
}
