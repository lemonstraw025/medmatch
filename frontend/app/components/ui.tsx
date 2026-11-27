import type { Label, Status } from "@/lib/types";

export function MatchBadge({ label }: { label: Label }) {
  const map: Record<Label, { text: string; cls: string; dot: string }> = {
    likely_match: { text: "Likely match", cls: "bg-accent-50 text-accent-700 border-accent-200", dot: "bg-accent-500" },
    possible_match: { text: "Possible match", cls: "bg-amber-50 text-amber-700 border-amber-200", dot: "bg-amber-500" },
    not_eligible: { text: "Not eligible", cls: "bg-slate-100 text-slate-500 border-slate-200", dot: "bg-slate-400" },
    unchecked: { text: "Not checked", cls: "bg-slate-50 text-slate-500 border-slate-200", dot: "bg-slate-300" },
  };
  const { text, cls, dot } = map[label];
  return (
    <span className={`inline-flex shrink-0 items-center gap-1.5 rounded-full border px-2.5 py-1 text-xs font-semibold ${cls}`}>
      <span className={`h-1.5 w-1.5 rounded-full ${dot}`} />
      {text}
    </span>
  );
}

export function StatusIcon({ status }: { status: Status }) {
  const map: Record<Status, { ch: string; cls: string; label: string }> = {
    met: { ch: "✓", cls: "bg-accent-50 text-accent-600 border-accent-200", label: "Met" },
    not_met: { ch: "✕", cls: "bg-rose-50 text-rose-600 border-rose-200", label: "Not met" },
    unknown: { ch: "?", cls: "bg-amber-50 text-amber-600 border-amber-200", label: "Unknown" },
  };
  const { ch, cls, label } = map[status];
  return (
    <span className={`inline-flex h-5 w-5 shrink-0 items-center justify-center rounded-full border text-[11px] font-bold ${cls}`} title={label}>
      {ch}
    </span>
  );
}

export function Spinner({ label, light }: { label?: string; light?: boolean }) {
  return (
    <span className={`inline-flex items-center gap-2 text-sm ${light ? "text-white" : "text-slate-500"}`}>
      <span
        className={`h-4 w-4 animate-spin rounded-full border-2 ${
          light ? "border-white/40 border-t-white" : "border-slate-200 border-t-brand-600"
        }`}
      />
      {label}
    </span>
  );
}

export function Skeleton({ className = "" }: { className?: string }) {
  return <div className={`skeleton ${className}`} />;
}
