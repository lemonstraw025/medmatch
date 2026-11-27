// Mirrors the FastAPI Pydantic models (see openapi.json / src/medmatch/api/models.py).

export type Label = "unchecked" | "likely_match" | "possible_match" | "not_eligible";
export type Status = "met" | "not_met" | "unknown";

export interface SiteInfo {
  facility?: string | null;
  city?: string | null;
  state?: string | null;
  country?: string | null;
  site_status?: string | null;
}

export interface CriterionItem {
  criterion_id: number;
  type: string; // inclusion | exclusion
  text: string;
  attribute?: string | null;
  status: Status;
  evidence: string;
}

export interface TrialItem {
  nct_id: string;
  title: string;
  phase: string;
  conditions: string[];
  url: string;
  in_country_site?: SiteInfo | null;
  checked: boolean;
  label: Label;
  score: number;
  n_unknown: number | null;
  criteria?: CriterionItem[] | null;
}

export interface QuestionModel {
  attribute: string;
  question: string;
  options: string[];
}

export interface Profile {
  condition: string;
  age: number;
  sex: "MALE" | "FEMALE";
  country: string;
  willing_to_travel: boolean;
  for_whom: "me" | "someone_else";
  stage?: string | null;
  biomarkers: Record<string, string>;
  prior_treatments: string[];
  other_facts: Record<string, string>;
  answered: Record<string, string>;
}

export interface IntakeForm {
  condition: string;
  age: number;
  sex: "MALE" | "FEMALE";
  country: string;
  willing_to_travel: boolean;
  for_whom: "me" | "someone_else";
  extra?: string | null;
}

export interface SessionResponse {
  session_id: string;
  profile: Profile;
  queries: string[];
  trials: TrialItem[];
  other_country_trials: TrialItem[];
  disclaimer: string;
}

export interface CheckResponse {
  nct_id: string;
  criteria: CriterionItem[];
  question: QuestionModel | null;
  trials: TrialItem[];
}

export interface ProfileResults {
  profile: Profile;
  trials: TrialItem[];
  other_country_trials: TrialItem[];
}

export interface NarrowResponse {
  done: boolean;
  question: QuestionModel | null;
  trials: TrialItem[];
}
