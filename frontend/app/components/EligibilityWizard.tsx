"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { api } from "@/lib/api";
import type { CriterionItem, QuestionModel, TrialItem } from "@/lib/types";
import { LogoMark } from "./Logo";
import { MatchBadge, Spinner, StatusIcon } from "./ui";

type Phase = "loading" | "question" | "answering" | "done";

export function EligibilityWizard({
  trial,
  sessionId,
  onTrials,
  onClose,
}: {
  trial: TrialItem;
  sessionId: string;
  onTrials: (trials: TrialItem[]) => void;
  onClose: () => void;
}) {
  const [phase, setPhase] = useState<Phase>("loading");
  const [question, setQuestion] = useState<QuestionModel | null>(null);
  const [criteria, setCriteria] = useState<CriterionItem[]>(trial.criteria ?? []);
  const [answered, setAnswered] = useState(0);
  const [error, setError] = useState<string | null>(null);
  const [current, setCurrent] = useState<TrialItem>(trial);
  const started = useRef(false);

  // Estimate progress from remaining askable unknowns.
  const remainingUnknown = criteria.filter((c) => c.status === "unknown" && c.attribute).length;
  const total = answered + remainingUnknown;
  const progress = total > 0 ? Math.round((answered / total) * 100) : phase === "done" ? 100 : 0;

  const syncTrial = useCallback(
    (trials: TrialItem[]) => {
      onTrials(trials);
      const updated = trials.find((t) => t.nct_id === trial.nct_id);
      if (updated) {
        setCurrent(updated);
        if (updated.criteria) setCriteria(updated.criteria);
      }
    },
    [onTrials, trial.nct_id],
  );

  // Kick off the first eligibility check when the wizard opens.
  useEffect(() => {
    if (started.current) return;
    started.current = true;
    (async () => {
      try {
        const r = await api.checkTrial(trial.nct_id, sessionId);
        setCriteria(r.criteria);
        syncTrial(r.trials);
        if (r.question) {
          setQuestion(r.question);
          setPhase("question");
        } else {
          setPhase("done");
        }
      } catch (e) {
        setError(e instanceof Error ? e.message : String(e));
        setPhase("done");
      }
    })();
  }, [trial.nct_id, sessionId, syncTrial]);

  // ESC to close
  useEffect(() => {
    const h = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", h);
    return () => window.removeEventListener("keydown", h);
  }, [onClose]);

  const answer = async (attribute: string, value: string) => {
    setPhase("answering");
    setError(null);
    try {
      const r = await api.answer(sessionId, attribute, value);
      syncTrial(r.trials);
      setAnswered((n) => n + 1);
      // Fetch the next question (and refreshed criteria) for this trial.
      const next = await api.checkTrial(trial.nct_id, sessionId);
      setCriteria(next.criteria);
      syncTrial(next.trials);
      if (next.question) {
        setQuestion(next.question);
        setPhase("question");
      } else {
        setPhase("done");
      }
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
      setPhase("question");
    }
  };

  return (
    <div className="fixed inset-0 z-50 flex flex-col bg-slate-50 animate-fade-in">
      {/* Top bar */}
      <header className="border-b border-slate-200/70 bg-white/80 backdrop-blur-md">
        <div className="mx-auto flex w-full max-w-2xl items-center gap-3 px-5 py-3.5">
          <LogoMark className="h-7 w-7" />
          <div className="min-w-0 flex-1">
            <p className="truncate text-sm font-semibold text-slate-900">Eligibility check</p>
            <p className="truncate text-xs text-slate-500">{trial.title}</p>
          </div>
          <button
            onClick={onClose}
            className="rounded-lg p-2 text-slate-400 transition hover:bg-slate-100 hover:text-slate-700"
            aria-label="Close"
          >
            <svg className="h-5 w-5" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round">
              <path d="M18 6 6 18M6 6l12 12" />
            </svg>
          </button>
        </div>
        {/* Progress bar */}
        <div className="h-1 w-full bg-slate-100">
          <div
            className="h-full rounded-r-full bg-gradient-to-r from-brand-500 to-accent-400 transition-all duration-500 ease-out"
            style={{ width: `${phase === "loading" ? 8 : progress}%` }}
          />
        </div>
      </header>

      {/* Body */}
      <div className="flex-1 overflow-y-auto">
        <div className="mx-auto flex w-full max-w-2xl flex-col px-5 py-8 sm:py-12">
          {error && (
            <div className="mb-5 rounded-xl border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-700">
              {error}
            </div>
          )}

          {(phase === "loading" || phase === "answering") && <WizardLoading answering={phase === "answering"} />}

          {phase === "question" && question && (
            <QuestionStep
              key={question.attribute + answered}
              question={question}
              index={answered + 1}
              remaining={remainingUnknown}
              onAnswer={answer}
              onSkip={() => setPhase("done")}
            />
          )}

          {phase === "done" && (
            <DoneStep trial={current} criteria={criteria} answered={answered} onClose={onClose} />
          )}
        </div>
      </div>
    </div>
  );
}

function WizardLoading({ answering }: { answering: boolean }) {
  return (
    <div className="flex flex-col items-center py-16 text-center animate-fade-in">
      <div className="relative mb-6 flex h-16 w-16 items-center justify-center">
        <span className="absolute inset-0 animate-pulse-ring rounded-full bg-brand-300" />
        <span className="absolute inset-0 rounded-full bg-white shadow-card ring-1 ring-slate-200/60" />
        <LogoMark className="relative h-9 w-9" />
      </div>
      <p className="text-[15px] font-semibold text-slate-900">
        {answering ? "Updating your match…" : "Reading the trial criteria…"}
      </p>
      <p className="mt-1 text-sm text-slate-500">Just a moment.</p>
    </div>
  );
}

function QuestionStep({
  question,
  index,
  remaining,
  onAnswer,
  onSkip,
}: {
  question: QuestionModel;
  index: number;
  remaining: number;
  onAnswer: (attribute: string, value: string) => void;
  onSkip: () => void;
}) {
  return (
    <div className="animate-slide-in">
      <div className="mb-2 flex items-center justify-between">
        <p className="text-xs font-semibold uppercase tracking-wide text-brand-600">
          Question {index}
        </p>
        {index > 1 && (
          <button onClick={onSkip} className="text-xs font-medium text-slate-400 transition hover:text-slate-600">
            See my result{remaining > 1 ? ` · skip ${remaining - 1} more` : ""} →
          </button>
        )}
      </div>
      <h2 className="text-balance text-[24px] font-bold leading-snug tracking-tight text-slate-900 sm:text-[27px]">
        {question.question}
      </h2>
      <p className="mt-2.5 text-sm text-slate-500">
        Pick the answer that fits best. This helps us confirm whether you qualify.
      </p>

      <div className="mt-7 space-y-2.5">
        {question.options.map((opt, i) => (
          <button
            key={opt}
            onClick={() => onAnswer(question.attribute, opt)}
            className="group flex w-full items-center gap-3.5 rounded-2xl border border-slate-200 bg-white px-5 py-4 text-left shadow-soft transition-all hover:-translate-y-px hover:border-brand-300 hover:shadow-card focus-visible:border-brand-400 focus-visible:ring-4 focus-visible:ring-brand-100"
          >
            <span className="flex h-7 w-7 shrink-0 items-center justify-center rounded-lg border border-slate-200 bg-slate-50 text-sm font-semibold text-slate-500 transition group-hover:border-brand-200 group-hover:bg-brand-50 group-hover:text-brand-600">
              {i + 1}
            </span>
            <span className="text-[15px] font-medium text-slate-800">{opt}</span>
            <svg
              className="ml-auto h-5 w-5 text-slate-300 transition group-hover:translate-x-0.5 group-hover:text-brand-500"
              viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round"
            >
              <path d="m9 18 6-6-6-6" />
            </svg>
          </button>
        ))}
      </div>

      <p className="mt-6 text-xs text-slate-400">
        Not certain? Choose <span className="font-medium text-slate-500">&ldquo;Not sure&rdquo;</span> — you can always confirm later with the trial team.
      </p>
    </div>
  );
}

function DoneStep({
  trial,
  criteria,
  answered,
  onClose,
}: {
  trial: TrialItem;
  criteria: CriterionItem[];
  answered: number;
  onClose: () => void;
}) {
  const met = criteria.filter((c) => isSatisfied(c));
  const failed = criteria.filter((c) => isBlocking(c));
  const unknown = criteria.filter((c) => c.status === "unknown");

  const headline =
    trial.label === "likely_match"
      ? "You look like a strong match"
      : trial.label === "possible_match"
        ? "You may be a match"
        : trial.label === "not_eligible"
          ? "This trial likely isn't a fit"
          : "Eligibility reviewed";

  return (
    <div className="animate-fade-up">
      <div className="flex flex-col items-center text-center">
        <div
          className={`mb-4 flex h-14 w-14 items-center justify-center rounded-2xl ${
            trial.label === "likely_match"
              ? "bg-accent-50 text-accent-600"
              : trial.label === "not_eligible"
                ? "bg-slate-100 text-slate-400"
                : "bg-amber-50 text-amber-500"
          }`}
        >
          {trial.label === "not_eligible" ? (
            <svg className="h-7 w-7" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round"><path d="M18 6 6 18M6 6l12 12" /></svg>
          ) : (
            <svg className="h-7 w-7" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round"><path d="M20 6 9 17l-5-5" /></svg>
          )}
        </div>
        <h2 className="text-[24px] font-bold tracking-tight text-slate-900">{headline}</h2>
        <div className="mt-2.5"><MatchBadge label={trial.label} /></div>
        {answered > 0 && (
          <p className="mt-3 text-sm text-slate-500">
            Thanks — you answered {answered} question{answered === 1 ? "" : "s"}. Here&apos;s where you stand.
          </p>
        )}
      </div>

      {/* Counts */}
      <div className="mt-7 grid grid-cols-3 gap-3">
        <Stat n={met.length} label="met" tone="accent" />
        <Stat n={failed.length} label="not met" tone="rose" />
        <Stat n={unknown.length} label="to confirm" tone="amber" />
      </div>

      {/* Blocking + met criteria */}
      {(failed.length > 0 || met.length > 0) && (
        <div className="card mt-5 p-5">
          <p className="mb-3 text-sm font-semibold text-slate-900">Eligibility details</p>
          <ul className="space-y-3">
            {[...failed, ...met].map((c) => (
              <CriterionRow key={c.criterion_id} c={c} />
            ))}
          </ul>
          {unknown.length > 0 && (
            <details className="group mt-3 border-t border-slate-100 pt-3">
              <summary className="cursor-pointer list-none text-sm font-medium text-slate-500 hover:text-slate-700">
                <span className="inline-flex items-center gap-1.5">
                  <svg className="h-4 w-4 transition group-open:rotate-90" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round"><path d="m9 18 6-6-6-6" /></svg>
                  {unknown.length} still to confirm with the trial team
                </span>
              </summary>
              <ul className="mt-3 space-y-3">
                {unknown.map((c) => <CriterionRow key={c.criterion_id} c={c} />)}
              </ul>
            </details>
          )}
        </div>
      )}

      {/* Actions */}
      <div className="mt-7 flex flex-col gap-3 sm:flex-row">
        <a href={trial.url} target="_blank" rel="noreferrer" className="btn-secondary flex-1">
          View trial on ClinicalTrials.gov
          <svg className="h-4 w-4" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round"><path d="M7 17 17 7M7 7h10v10" /></svg>
        </a>
        <button onClick={onClose} className="btn-primary flex-1">
          Back to my matches
        </button>
      </div>
    </div>
  );
}

function Stat({ n, label, tone }: { n: number; label: string; tone: "accent" | "rose" | "amber" }) {
  const toneCls = {
    accent: "text-accent-600",
    rose: "text-rose-600",
    amber: "text-amber-600",
  }[tone];
  return (
    <div className="card flex flex-col items-center py-4">
      <span className={`text-2xl font-bold ${n > 0 ? toneCls : "text-slate-300"}`}>{n}</span>
      <span className="mt-0.5 text-xs font-medium text-slate-500">{label}</span>
    </div>
  );
}

function CriterionRow({ c }: { c: CriterionItem }) {
  return (
    <li className="flex items-start gap-2.5">
      <StatusIcon status={c.status} />
      <div className="min-w-0">
        <p className="text-sm leading-snug text-slate-700">{c.text}</p>
        {c.evidence && c.evidence !== "not stated" && (
          <p className="mt-0.5 text-xs text-slate-400">{c.evidence}</p>
        )}
      </div>
    </li>
  );
}

function isSatisfied(c: CriterionItem): boolean {
  return (c.type === "inclusion" && c.status === "met") || (c.type === "exclusion" && c.status === "not_met");
}
function isBlocking(c: CriterionItem): boolean {
  return (c.type === "inclusion" && c.status === "not_met") || (c.type === "exclusion" && c.status === "met");
}
