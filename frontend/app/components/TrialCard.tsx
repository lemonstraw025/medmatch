"use client";

import type { CriterionItem, TrialItem } from "@/lib/types";
import { MatchBadge, StatusIcon } from "./ui";

export function TrialCard({
  trial,
  onOpenWizard,
}: {
  trial: TrialItem;
  onOpenWizard: (nctId: string) => void;
}) {
  const site = trial.in_country_site;
  const criteria = trial.criteria ?? [];
  const met = criteria.filter((c) => isSatisfied(c));
  const failed = criteria.filter((c) => isBlocking(c));
  const unknown = criteria.filter((c) => c.status === "unknown");

  return (
    <div className="card p-5 transition-all duration-200 hover:-translate-y-0.5 hover:shadow-card-hover">
      <div className="flex items-start justify-between gap-3">
        <h3 className="font-semibold leading-snug text-slate-900">{trial.title}</h3>
        <MatchBadge label={trial.label} />
      </div>

      <div className="mt-2 flex flex-wrap items-center gap-x-2 gap-y-1 text-xs text-slate-500">
        <span className="rounded-md bg-slate-100 px-1.5 py-0.5 font-mono text-[11px] text-slate-500">{trial.nct_id}</span>
        {trial.phase && <><span className="text-slate-300">·</span><span>{trial.phase}</span></>}
        {trial.conditions.length > 0 && (
          <><span className="text-slate-300">·</span><span>{trial.conditions.slice(0, 2).join(", ")}</span></>
        )}
      </div>

      {site && (
        <p className="mt-2.5 flex items-center gap-1.5 text-sm text-slate-600">
          <svg className="h-4 w-4 shrink-0 text-slate-400" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
            <path d="M20 10c0 6-8 12-8 12s-8-6-8-12a8 8 0 0 1 16 0Z" /><circle cx="12" cy="10" r="3" />
          </svg>
          {[site.facility, site.city, site.state].filter(Boolean).join(", ")}
        </p>
      )}

      {trial.checked && criteria.length > 0 && (
        <div className="mt-4 rounded-xl border border-slate-100 bg-slate-50/70 p-3.5">
          <div className="flex flex-wrap gap-x-4 gap-y-1 text-sm">
            <Count n={met.length} label="met" cls="text-accent-600" />
            <Count n={failed.length} label="not met" cls="text-rose-600" />
            <Count n={unknown.length} label="to confirm" cls="text-amber-600" />
          </div>

          {(failed.length > 0 || met.length > 0) && (
            <ul className="mt-3 space-y-2">
              {[...failed, ...met].slice(0, 4).map((c) => (
                <CriterionRow key={c.criterion_id} c={c} />
              ))}
            </ul>
          )}
        </div>
      )}

      <div className="mt-4 flex items-center justify-between gap-3">
        <a href={trial.url} target="_blank" rel="noreferrer" className="text-sm font-medium text-brand-600 hover:text-brand-700 hover:underline">
          Trial details
        </a>
        <button
          onClick={() => onOpenWizard(trial.nct_id)}
          className={trial.checked ? "btn-secondary py-2 text-sm" : "btn-primary py-2 text-sm"}
        >
          {trial.checked ? "Review eligibility" : "Check eligibility"}
          {!trial.checked && (
            <svg className="h-4 w-4" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round"><path d="m9 18 6-6-6-6" /></svg>
          )}
        </button>
      </div>
    </div>
  );
}

function Count({ n, label, cls }: { n: number; label: string; cls: string }) {
  return (
    <span className={`font-semibold ${n > 0 ? cls : "text-slate-400"}`}>
      {n} <span className="font-normal text-slate-500">{label}</span>
    </span>
  );
}

function CriterionRow({ c }: { c: CriterionItem }) {
  return (
    <li className="flex items-start gap-2">
      <StatusIcon status={c.status} />
      <p className="text-sm leading-snug text-slate-700">{c.text}</p>
    </li>
  );
}

function isSatisfied(c: CriterionItem): boolean {
  return (c.type === "inclusion" && c.status === "met") || (c.type === "exclusion" && c.status === "not_met");
}
function isBlocking(c: CriterionItem): boolean {
  return (c.type === "inclusion" && c.status === "not_met") || (c.type === "exclusion" && c.status === "met");
}
