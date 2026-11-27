"use client";

import { useEffect, useState } from "react";
import type { IntakeForm, Profile } from "@/lib/types";
import { Spinner } from "./ui";

export function ProfilePanel({
  profile,
  busy,
  onUpdateSearch,
  onChat,
  onNarrow,
}: {
  profile: Profile;
  busy: { chat: boolean; narrow: boolean; search: boolean };
  onUpdateSearch: (form: IntakeForm) => void;
  onChat: (message: string) => void;
  onNarrow: () => void;
}) {
  const [condition, setCondition] = useState(profile.condition);
  const [age, setAge] = useState(profile.age);
  const [country, setCountry] = useState(profile.country);
  const [sex, setSex] = useState(profile.sex);
  const [travel, setTravel] = useState(profile.willing_to_travel);
  const [message, setMessage] = useState("");

  useEffect(() => {
    setCondition(profile.condition);
    setAge(profile.age);
    setCountry(profile.country);
    setSex(profile.sex);
    setTravel(profile.willing_to_travel);
  }, [profile]);

  const facts = learnedFacts(profile);

  return (
    <aside className="space-y-4 lg:sticky lg:top-20">
      <button
        onClick={onNarrow}
        disabled={busy.narrow}
        className="btn-primary w-full py-3"
      >
        {busy.narrow ? <Spinner light label="Thinking…" /> : (
          <>
            <svg className="h-4.5 w-4.5" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round"><path d="M22 3H2l8 9.46V19l4 2v-8.54L22 3z" /></svg>
            Narrow down my matches
          </>
        )}
      </button>

      <section className="card p-4">
        <h3 className="text-sm font-semibold text-slate-900">What we know</h3>

        <div className="mt-3 space-y-3">
          <label className="block">
            <span className="text-xs font-medium text-slate-500">Condition</span>
            <input value={condition} onChange={(e) => setCondition(e.target.value)} className="input mt-1 py-2 text-sm" />
          </label>
          <div className="grid grid-cols-2 gap-2">
            <label className="block">
              <span className="text-xs font-medium text-slate-500">Age</span>
              <input type="number" value={age} onChange={(e) => setAge(Number(e.target.value))} className="input mt-1 py-2 text-sm" />
            </label>
            <label className="block">
              <span className="text-xs font-medium text-slate-500">Sex</span>
              <select value={sex} onChange={(e) => setSex(e.target.value as Profile["sex"])} className="input mt-1 py-2 text-sm">
                <option value="FEMALE">Female</option>
                <option value="MALE">Male</option>
              </select>
            </label>
          </div>
          <label className="block">
            <span className="text-xs font-medium text-slate-500">Country</span>
            <input value={country} onChange={(e) => setCountry(e.target.value)} className="input mt-1 py-2 text-sm" />
          </label>
          <label className="flex cursor-pointer items-center gap-2.5 rounded-lg border border-slate-200 bg-slate-50/60 px-3 py-2.5 text-sm text-slate-700">
            <input type="checkbox" checked={travel} onChange={(e) => setTravel(e.target.checked)} className="h-4 w-4 rounded border-slate-300 text-brand-600 focus:ring-brand-200" />
            Willing to travel abroad
          </label>

          <button
            onClick={() => onUpdateSearch({ condition, age, sex, country, willing_to_travel: travel, for_whom: profile.for_whom })}
            disabled={busy.search}
            className="btn-secondary w-full py-2 text-sm"
          >
            {busy.search ? <Spinner label="Updating…" /> : "Update & re-search"}
          </button>
        </div>

        {facts.length > 0 && (
          <div className="mt-4 border-t border-slate-100 pt-3">
            <span className="text-xs font-medium text-slate-500">Details you&apos;ve added</span>
            <div className="mt-2 flex flex-wrap gap-1.5">
              {facts.map(([k, v]) => (
                <span key={k} className="inline-flex items-center gap-1 rounded-full border border-slate-200 bg-slate-50 px-2.5 py-1 text-xs text-slate-600">
                  <span className="text-slate-400">{k}:</span>
                  <span className="font-medium text-slate-700">{v}</span>
                </span>
              ))}
            </div>
          </div>
        )}
      </section>

      <section className="card p-4">
        <h3 className="text-sm font-semibold text-slate-900">Add more details</h3>
        <p className="mt-0.5 text-xs text-slate-500">Mention stage, biomarkers, prior treatments, etc. — it sharpens your matches.</p>
        <textarea
          value={message}
          onChange={(e) => setMessage(e.target.value)}
          rows={3}
          placeholder="e.g. I'm HER2 positive and had chemotherapy"
          className="input mt-2.5 resize-none py-2 text-sm"
        />
        <button
          onClick={() => { if (message.trim()) { onChat(message); setMessage(""); } }}
          disabled={busy.chat || !message.trim()}
          className="btn mt-2.5 w-full bg-slate-900 py-2 text-sm text-white hover:bg-slate-800 disabled:opacity-50"
        >
          {busy.chat ? <Spinner light label="Adding…" /> : "Add to profile"}
        </button>
      </section>
    </aside>
  );
}

function learnedFacts(p: Profile): [string, string][] {
  const out: [string, string][] = [];
  if (p.stage) out.push(["stage", p.stage]);
  for (const [k, v] of Object.entries(p.biomarkers)) out.push([k, v]);
  for (const t of p.prior_treatments) out.push(["prior treatment", t]);
  for (const [k, v] of Object.entries(p.other_facts)) out.push([k, v]);
  for (const [k, v] of Object.entries(p.answered)) out.push([k, v]);
  return out;
}
