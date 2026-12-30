export function BrandMark({ className }: { className?: string }) {
  return (
    <svg
      className={className}
      viewBox="0 0 64 64"
      xmlns="http://www.w3.org/2000/svg"
      aria-hidden="true"
      focusable="false"
    >
      <circle cx="32" cy="32" r="30.5" fill="#1e1b18" />
      <circle
        cx="32"
        cy="32"
        r="25.2"
        fill="none"
        stroke="#fffdf8"
        strokeOpacity="0.36"
        strokeWidth="1.4"
      />
      <path d="M18.8 18.6H25.9L32 32.1L38.1 18.6H45.2L36 46.4H28Z" fill="#fffdf8" />
    </svg>
  );
}
