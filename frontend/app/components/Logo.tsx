export function LogoMark({ className = "h-9 w-9" }: { className?: string }) {
  return (
    <svg className={className} viewBox="0 0 40 40" fill="none" xmlns="http://www.w3.org/2000/svg" aria-hidden>
      <defs>
        <linearGradient id="mm-grad" x1="4" y1="2" x2="36" y2="38" gradientUnits="userSpaceOnUse">
          <stop stopColor="#4a72f5" />
          <stop offset="1" stopColor="#1d39ac" />
        </linearGradient>
        <linearGradient id="mm-pulse" x1="8" y1="20" x2="32" y2="20" gradientUnits="userSpaceOnUse">
          <stop stopColor="#6ee5c4" />
          <stop offset="1" stopColor="#ffffff" />
        </linearGradient>
      </defs>
      {/* Rounded shield — trust / care */}
      <path
        d="M20 2.5l12.5 4.3c.9.3 1.5 1.1 1.5 2v9.5c0 8.4-5.3 15.9-14 18.9-8.7-3-14-10.5-14-18.9V8.8c0-.9.6-1.7 1.5-2L20 2.5z"
        fill="url(#mm-grad)"
      />
      {/* Heartbeat pulse line */}
      <path
        d="M9 21.2h5.2l2.3-5.4 3.6 9.2 2.6-5.1 1.6 1.3H31"
        stroke="url(#mm-pulse)"
        strokeWidth="2.4"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
    </svg>
  );
}

export function Logo() {
  return (
    <div className="flex items-center gap-2.5">
      <LogoMark className="h-8 w-8" />
      <span className="text-[17px] font-bold tracking-tight text-slate-900">
        Med<span className="text-brand-600">Match</span>
      </span>
    </div>
  );
}
