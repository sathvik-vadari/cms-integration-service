export function Logo({ className = "w-7 h-7" }: { className?: string }) {
  return (
    <svg
      className={className}
      viewBox="0 0 512 512"
      xmlns="http://www.w3.org/2000/svg"
    >
      <defs>
        <linearGradient id="logo-g" x1="0%" y1="0%" x2="100%" y2="100%">
          <stop offset="0%" stopColor="#3b82f6" />
          <stop offset="100%" stopColor="#1d4ed8" />
        </linearGradient>
      </defs>
      <rect width="512" height="512" rx="112" fill="url(#logo-g)" />
      <g
        fill="none"
        stroke="#fff"
        strokeWidth="36"
        strokeLinecap="round"
        strokeLinejoin="round"
      >
        <path d="M316 156 A120 120 0 0 1 356 316" />
        <path d="M196 356 A120 120 0 0 1 156 196" />
        <polyline points="280,136 320,156 300,196" strokeWidth="32" />
        <polyline points="232,376 192,356 212,316" strokeWidth="32" />
      </g>
      <circle cx="256" cy="256" r="28" fill="#fff" />
    </svg>
  );
}
