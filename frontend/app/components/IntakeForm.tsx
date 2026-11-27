"use client";

import { useState } from "react";
import type { IntakeForm as IntakeData } from "@/lib/types";
import { LogoMark } from "./Logo";
import { Spinner } from "./ui";

const COUNTRIES = [
  "United States", "United Kingdom", "Canada", "Australia", "Germany", "France",
  "Spain", "Italy", "Netherlands", "India", "China", "Japan", "South Korea", "Brazil",
];

type FormState = {
  condition: string;
  age: string;
  sex: "" | "MALE" | "FEMALE";
  country: string;
  willing_to_travel: boolean;
  for_whom: "me" | "someone_else";
  extra: string;
};

export function IntakeForm({
  loading,
  onSubmit,
}: {
  loading: boolean;
  onSubmit: (form: IntakeData) => void;
}) {
  const [form, setForm] = useState<FormState>({
    condition: "",
    age: "",
    sex: "",
    country: "",
    willing_to_travel: false,
    for_whom: "me",
    extra: "",
  });

  const set = <K extends keyof FormState>(k: K, v: FormState[K]) =>
    setForm((f) => ({ ...f, [k]: v }));

  const ageNum = Number(form.age);
  const valid =
    form.condition.trim() !== "" &&
    form.age.trim() !== "" &&
    Number.isFinite(ageNum) &&
    ageNum > 0 &&
    form.sex !== "" &&
    form.country !== "";

  const submit = () => {
    if (!valid) return;
    onSubmit({
      condition: form.condition.trim(),
      age: ageNum,
      sex: form.sex as "MALE" | "FEMALE",
      country: form.country,
      willing_to_travel: form.willing_to_travel,
      for_whom: form.for_whom,
      extra: form.extra,
    });
  };

  return (
    <div className="mx-auto max-w-xl animate-fade-up">
      {/* Hero */}
      <div className="mb-7 text-center">
        <div className="mx-auto mb-5 inline-flex h-14 w-14 items-center justify-center rounded-2xl bg-white shadow-card ring-1 ring-slate-200/60">
          <LogoMark className="h-9 w-9" />
        </div>
        <h1 className="text-balance text-[32px] font-bold leading-tight tracking-tight text-slate-900 sm:text-[36px]">
          Find a clinical trial that fits you
        </h1>
        <p className="mx-auto mt-3 max-w-md text-[15px] leading-relaxed text-slate-500">
          Tell us a little about your situation. We&apos;ll match you against recruiting
          studies and help you check your eligibility — step by step.
        </p>
      </div>

      <form
        className="card space-y-5 p-6 sm:p-7"
        onSubmit={(e) => {
          e.preventDefault();
          submit();
        }}
      >
        <Field label="Condition or diagnosis">
          <input
            required
            value={form.condition}
            onChange={(e) => set("condition", e.target.value)}
            placeholder="e.g. HER2-positive breast cancer"
            className="input"
          />
        </Field>

        <div className="grid grid-cols-2 gap-4">
          <Field label="Age">
            <input
              type="number" min={0} max={120} required
              value={form.age}
              onChange={(e) => set("age", e.target.value)}
              placeholder="54"
              className="input"
            />
          </Field>
          <Field label="Sex">
            <Segmented
              value={form.sex}
              onChange={(v) => set("sex", v as FormState["sex"])}
              options={[
                { value: "FEMALE", label: "Female" },
                { value: "MALE", label: "Male" },
              ]}
            />
          </Field>
        </div>

        <Field label="Country">
          <select value={form.country} onChange={(e) => set("country", e.target.value)} required className="input">
            <option value="" disabled>Select your country…</option>
            {COUNTRIES.map((c) => <option key={c} value={c}>{c}</option>)}
          </select>
        </Field>

        <Field label="Who is this for?">
          <Segmented
            value={form.for_whom}
            onChange={(v) => set("for_whom", v as FormState["for_whom"])}
            options={[
              { value: "me", label: "Myself" },
              { value: "someone_else", label: "Someone else" },
            ]}
          />
        </Field>

        <label className="flex cursor-pointer items-center gap-3 rounded-xl border border-slate-200 bg-slate-50/60 px-3.5 py-3 transition hover:bg-slate-50">
          <input
            type="checkbox"
            checked={form.willing_to_travel}
            onChange={(e) => set("willing_to_travel", e.target.checked)}
            className="h-4.5 w-4.5 rounded border-slate-300 text-brand-600 focus:ring-brand-200"
          />
          <span className="text-sm text-slate-700">
            <span className="font-medium text-slate-900">Willing to travel abroad</span>
            <span className="block text-xs text-slate-500">Include matching trials in other countries</span>
          </span>
        </label>

        <Field label="Anything else?" optional>
          <textarea
            value={form.extra ?? ""}
            onChange={(e) => set("extra", e.target.value)}
            placeholder="e.g. stage IIB, HER2 positive, had chemotherapy, no brain metastases"
            rows={3}
            className="input resize-none"
          />
        </Field>

        <button type="submit" disabled={loading || !valid} className="btn-primary w-full py-3">
          {loading ? <Spinner light label="Searching trials…" /> : "Find my trials"}
        </button>

        <p className="text-center text-xs text-slate-400">
          Your details stay in this session and are used only to match trials.
        </p>
      </form>
    </div>
  );
}

function Field({
  label,
  optional,
  children,
}: {
  label: string;
  optional?: boolean;
  children: React.ReactNode;
}) {
  return (
    <label className="block">
      <span className="mb-1.5 flex items-center gap-1.5 text-sm font-medium text-slate-700">
        {label}
        {optional && <span className="text-xs font-normal text-slate-400">· optional</span>}
      </span>
      {children}
    </label>
  );
}

function Segmented<T extends string>({
  value,
  onChange,
  options,
}: {
  value: T | "";
  onChange: (v: T) => void;
  options: { value: T; label: string }[];
}) {
  return (
    <div className="grid grid-cols-2 gap-1.5 rounded-xl border border-slate-200 bg-slate-50 p-1">
      {options.map((o) => {
        const active = value === o.value;
        return (
          <button
            key={o.value}
            type="button"
            onClick={() => onChange(o.value)}
            className={`rounded-lg py-2 text-sm font-medium transition-all ${
              active
                ? "bg-white text-brand-700 shadow-soft ring-1 ring-slate-200"
                : "text-slate-500 hover:text-slate-700"
            }`}
          >
            {o.label}
          </button>
        );
      })}
    </div>
  );
}
