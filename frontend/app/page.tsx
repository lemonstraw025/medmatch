"use client";

import { useState } from "react";
import { api } from "@/lib/api";
import type { IntakeForm, Profile, QuestionModel, TrialItem } from "@/lib/types";
import { IntakeForm as IntakeFormView } from "./components/IntakeForm";
import { ProfilePanel } from "./components/ProfilePanel";
import { TrialCard } from "./components/TrialCard";
import { QuestionBox } from "./components/QuestionBox";
import { SearchOverlay } from "./components/SearchOverlay";
import { EligibilityWizard } from "./components/EligibilityWizard";
import { Skeleton } from "./components/ui";

export default function Home() {
  const [step, setStep] = useState<"intake" | "results">("intake");
  const [error, setError] = useState<string | null>(null);

  const [loading, setLoading] = useState(false); // initial search
  const [searchBusy, setSearchBusy] = useState(false); // re-search
  const [chatBusy, setChatBusy] = useState(false);
  const [narrowBusy, setNarrowBusy] = useState(false);
  const [answering, setAnswering] = useState(false);

  const [sessionId, setSessionId] = useState("");
  const [profile, setProfile] = useState<Profile | null>(null);
  const [trials, setTrials] = useState<TrialItem[]>([]);
  const [otherCountry, setOtherCountry] = useState<TrialItem[]>([]);

  const [narrowQuestion, setNarrowQuestion] = useState<QuestionModel | null>(null);
  const [narrowDone, setNarrowDone] = useState(false);

  // The trial whose eligibility wizard is open (by nct_id), or null.
  const [wizardNct, setWizardNct] = useState<string | null>(null);
  const wizardTrial =
    wizardNct != null
      ? [...trials, ...otherCountry].find((t) => t.nct_id === wizardNct) ?? null
      : null;

  const run = async (fn: () => Promise<void>) => {
    setError(null);
    try {
      await fn();
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    }
  };

  const startSearch = (form: IntakeForm, initial: boolean) =>
    run(async () => {
      initial ? setLoading(true) : setSearchBusy(true);
      try {
        const r = await api.createSession(form);
        setSessionId(r.session_id);
        setProfile(r.profile);
        setTrials(r.trials);
        setOtherCountry(r.other_country_trials);
        setNarrowQuestion(null);
        setNarrowDone(false);
        setStep("results");
      } finally {
        initial ? setLoading(false) : setSearchBusy(false);
      }
    });

  // The wizard pushes refreshed trial lists up; merge them in.
  const applyTrials = (updated: TrialItem[]) => {
    const byId = new Map(updated.map((t) => [t.nct_id, t]));
    setTrials((prev) => prev.map((t) => byId.get(t.nct_id) ?? t));
    setOtherCountry((prev) => prev.map((t) => byId.get(t.nct_id) ?? t));
  };

  const answerNarrow = (attribute: string, answer: string) =>
    run(async () => {
      setAnswering(true);
      try {
        const r = await api.answer(sessionId, attribute, answer);
        setTrials(r.trials);
        setProfile(r.profile);
        if (narrowQuestion?.attribute === attribute) setNarrowQuestion(null);
        await narrow();
      } finally {
        setAnswering(false);
      }
    });

  const narrow = () =>
    run(async () => {
      setNarrowBusy(true);
      try {
        const r = await api.narrowDown(sessionId);
        setTrials(r.trials);
        if (r.question) {
          setNarrowQuestion(r.question);
          setNarrowDone(false);
        } else {
          setNarrowQuestion(null);
          setNarrowDone(true);
        }
      } finally {
        setNarrowBusy(false);
      }
    });

  const chat = (message: string) =>
    run(async () => {
      setChatBusy(true);
      try {
        const r = await api.chat(sessionId, message);
        setTrials(r.trials);
        setProfile(r.profile);
      } finally {
        setChatBusy(false);
      }
    });

  if (step === "intake") {
    return (
      <>
        <SearchOverlay show={loading} />
        {error && <ErrorBanner msg={error} />}
        <IntakeFormView loading={loading} onSubmit={(f) => startSearch(f, true)} />
      </>
    );
  }

  return (
    <div className="animate-fade-in">
      <SearchOverlay show={searchBusy} />

      {wizardTrial && sessionId && (
        <EligibilityWizard
          trial={wizardTrial}
          sessionId={sessionId}
          onTrials={applyTrials}
          onClose={() => setWizardNct(null)}
        />
      )}

      {error && <ErrorBanner msg={error} />}

      <div className="grid gap-6 lg:grid-cols-3">
        <div className="order-2 lg:order-1 lg:col-span-1">
          {profile && (
            <ProfilePanel
              profile={profile}
              busy={{ chat: chatBusy, narrow: narrowBusy, search: searchBusy }}
              onUpdateSearch={(f) => startSearch(f, false)}
              onChat={chat}
              onNarrow={narrow}
            />
          )}
        </div>

        <div className="order-1 space-y-4 lg:order-2 lg:col-span-2">
          {narrowQuestion && (
            <div className="card animate-scale-in border-brand-200 bg-gradient-to-br from-brand-50/60 to-white p-5">
              <p className="mb-1 text-xs font-semibold uppercase tracking-wide text-brand-600">
                Narrowing things down
              </p>
              <p className="mb-3 text-[15px] font-semibold text-slate-900">{narrowQuestion.question}</p>
              <QuestionBox question={narrowQuestion} disabled={answering || narrowBusy} onAnswer={answerNarrow} />
            </div>
          )}
          {narrowDone && (
            <div className="animate-fade-in rounded-2xl border border-accent-200 bg-accent-50 px-4 py-3 text-sm font-medium text-accent-700">
              ✓ Your top matches are ready below.
            </div>
          )}

          <div className="flex items-baseline justify-between">
            <h2 className="text-lg font-bold tracking-tight text-slate-900">
              {trials.length} {trials.length === 1 ? "match" : "matches"}
              {!profile?.willing_to_travel && trials.length > 0 && " near you"}
            </h2>
          </div>

          {searchBusy && <ResultsSkeleton />}

          {!searchBusy && trials.length === 0 && (
            <div className="card p-8 text-center">
              <p className="text-sm text-slate-500">
                No recruiting trials matched near you. Try turning on{" "}
                <span className="font-medium text-slate-700">&ldquo;willing to travel&rdquo;</span>, or add
                more detail on the left.
              </p>
            </div>
          )}

          {!searchBusy &&
            trials.map((t, i) => (
              <div key={t.nct_id} className="animate-fade-up" style={{ animationDelay: `${Math.min(i, 8) * 40}ms`, animationFillMode: "backwards" }}>
                <TrialCard trial={t} onOpenWizard={setWizardNct} />
              </div>
            ))}

          {!searchBusy && otherCountry.length > 0 && (
            <section className="pt-4">
              <h2 className="text-lg font-bold tracking-tight text-slate-900">Other countries</h2>
              <p className="mt-0.5 text-sm text-slate-500">Matching trials that would require travel.</p>
              <div className="mt-3 space-y-4">
                {otherCountry.map((t) => (
                  <TrialCard key={t.nct_id} trial={t} onOpenWizard={setWizardNct} />
                ))}
              </div>
            </section>
          )}
        </div>
      </div>
    </div>
  );
}

function ResultsSkeleton() {
  return (
    <div className="space-y-4">
      {[0, 1, 2].map((i) => (
        <div key={i} className="card p-5">
          <div className="flex items-start justify-between gap-3">
            <Skeleton className="h-5 w-2/3" />
            <Skeleton className="h-6 w-24 rounded-full" />
          </div>
          <Skeleton className="mt-3 h-3 w-1/2" />
          <Skeleton className="mt-4 h-3 w-1/3" />
          <div className="mt-5 flex items-center justify-between">
            <Skeleton className="h-4 w-20" />
            <Skeleton className="h-9 w-32 rounded-xl" />
          </div>
        </div>
      ))}
    </div>
  );
}

function ErrorBanner({ msg }: { msg: string }) {
  return (
    <div className="mb-4 rounded-xl border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-700">
      {msg}
    </div>
  );
}
