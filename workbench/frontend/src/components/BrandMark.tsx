export function BrandMark({
  className,
  tone = 'ink',
}: {
  className?: string;
  tone?: 'ink' | 'paper';
}) {
  const disc = tone === 'paper' ? '#f6f1e6' : '#181512';
  const mark = tone === 'paper' ? '#181512' : '#fffdf8';
  const ring = tone === 'paper' ? 'rgba(24, 21, 18, 0.28)' : 'rgba(255, 253, 248, 0.36)';
  return (
    <svg
      className={className}
      viewBox="0 0 64 64"
      xmlns="http://www.w3.org/2000/svg"
      aria-hidden="true"
      focusable="false"
    >
      <circle cx="32" cy="32" r="30.5" fill={disc} />
      <circle
        cx="32"
        cy="32"
        r="25.2"
        fill="none"
        stroke={ring}
        strokeWidth="1.4"
      />
      <path d="M18.8 18.6H25.9L32 32.1L38.1 18.6H45.2L36 46.4H28Z" fill={mark} />
    </svg>
  );
}
