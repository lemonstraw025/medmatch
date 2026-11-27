"use client";

import type { QuestionModel } from "@/lib/types";

export function QuestionBox({
  question,
  disabled,
  onAnswer,
}: {
  question: QuestionModel;
  disabled?: boolean;
  onAnswer: (attribute: string, answer: string) => void;
}) {
  return (
    <div className="flex flex-wrap gap-2">
      {question.options.map((opt) => (
        <button
          key={opt}
          disabled={disabled}
          onClick={() => onAnswer(question.attribute, opt)}
          className="rounded-xl border border-brand-200 bg-white px-4 py-2 text-sm font-medium text-slate-700 shadow-soft transition hover:-translate-y-px hover:border-brand-300 hover:bg-brand-50 disabled:cursor-not-allowed disabled:opacity-50"
        >
          {opt}
        </button>
      ))}
    </div>
  );
}
