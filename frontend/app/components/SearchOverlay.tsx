"use client";

import { useEffect, useState } from "react";
import { LogoMark } from "./Logo";

const MESSAGES = [
  "Reading your profile…",
  "Searching recruiting trials…",
  "Matching eligibility criteria…",
  "Ranking the best fits for you…",
  "Almost there…",
];

export function SearchOverlay({ show }: { show: boolean }) {
  const [i, setI] = useState(0);

  useEffect(() => {
    if (!show) {
      setI(0);
      return;
    }
    const t = setInterval(() => setI((n) => Math.min(n + 1, MESSAGES.length - 1)), 2600);
    return () => clearInterval(t);
  }, [show]);

  if (!show) return null;

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-50/80 backdrop-blur-sm animate-fade-in">
      <div className="flex flex-col items-center px-6 text-center">
        <div className="relative mb-7 flex h-20 w-20 items-center justify-center">
          <span className="absolute inset-0 animate-pulse-ring rounded-full bg-brand-300" />
          <span className="absolute inset-0 rounded-full bg-white shadow-card ring-1 ring-slate-200/60" />
          <LogoMark className="relative h-11 w-11" />
        </div>
        <p key={i} className="animate-fade-up text-[17px] font-semibold text-slate-900">
          {MESSAGES[i]}
        </p>
        <p className="mt-1.5 text-sm text-slate-500">This can take a moment — we&apos;re being thorough.</p>

        <div className="mt-6 h-1.5 w-56 overflow-hidden rounded-full bg-slate-200">
          <div
            className="h-full rounded-full bg-gradient-to-r from-brand-500 to-accent-400 transition-all duration-700 ease-out"
            style={{ width: `${((i + 1) / MESSAGES.length) * 100}%` }}
          />
        </div>
      </div>
    </div>
  );
}
