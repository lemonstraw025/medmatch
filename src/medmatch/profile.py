"""The one shared PatientProfile per session.

Two kinds of data live here and they are treated very differently:

  * FORM FIELDS (condition, age, sex, country, willing_to_travel, for_whom)
    come straight from the intake form and are NEVER changed or guessed by the
    LLM. They are written once and only the user can edit them (via the form).

  * LEARNED FACTS (stage, biomarkers, prior_treatments, other_facts) and
    ANSWERED attributes come from free text ("anything else?" / chat) or from
    the user clicking answer buttons. The LLM is used ONLY to pull facts out of
    free text; it never invents them, and "not sure" answers are recorded so we
    never ask again.

`update_profile` (LLM, free text only) and `apply_answer` (pure code, button
clicks) are the two ways the learned side changes.
"""

from __future__ import annotations

import logging
from typing import Literal

from pydantic import BaseModel, Field

from .llm import call_llm_json

Sex = Literal["MALE", "FEMALE"]
ForWhom = Literal["me", "someone_else"]


class PatientProfile(BaseModel):
    # --- form fields: never touched by the LLM ---
    condition: str
    age: int
    sex: Sex
    country: str
    willing_to_travel: bool = False
    for_whom: ForWhom = "me"

    # --- learned facts ---
    stage: str | None = None
    biomarkers: dict[str, str] = Field(default_factory=dict)      # {"her2": "positive"}
    prior_treatments: list[str] = Field(default_factory=list)      # ["chemotherapy"]
    other_facts: dict[str, str] = Field(default_factory=dict)      # {"brain_metastases": "no"}

    # --- answers to specific criterion attributes (incl. "unknown") ---
    answered: dict[str, str] = Field(default_factory=dict)         # {"biomarker.her2": "positive"}

    # ------------------------------------------------------------------
    def value_for(self, attribute: str | None) -> str | None:
        """Best known value for a criterion attribute, or None if unknown.

        Used both by matching (what does the patient say about this?) and by the
        incremental re-check (did this attribute's value change since we last
        matched the trial?).
        """
        if not attribute:
            return None
        if attribute in self.answered:
            return self.answered[attribute]
        if attribute in self.other_facts:
            return self.other_facts[attribute]
        # "biomarker.her2" -> biomarkers["her2"]
        if "." in attribute:
            head, tail = attribute.split(".", 1)
            if head == "biomarker" and tail in self.biomarkers:
                return self.biomarkers[tail]
        return None

    def known_attributes(self) -> set[str]:
        """Attributes we already have an answer for (so the agent won't re-ask)."""
        known = set(self.answered) | set(self.other_facts)
        known |= {f"biomarker.{k}" for k in self.biomarkers}
        return known

    def to_prompt(self) -> str:
        """Render everything we know about the patient for the matching LLM."""
        lines = [
            f"Condition: {self.condition}",
            f"Age: {self.age}",
            f"Sex: {self.sex}",
            f"Country: {self.country}",
        ]
        if self.stage:
            lines.append(f"Disease stage: {self.stage}")
        if self.biomarkers:
            lines.append("Biomarkers: " + ", ".join(f"{k}={v}" for k, v in self.biomarkers.items()))
        if self.prior_treatments:
            lines.append("Prior treatments: " + ", ".join(self.prior_treatments))
        for k, v in self.other_facts.items():
            lines.append(f"{k}: {v}")
        for k, v in self.answered.items():
            lines.append(f"{k}: {v}")
        return "\n".join(lines)


# ======================================================================
# Free-text fact extraction (LLM — the ONLY thing the LLM does to the profile)
# ======================================================================

class ProfileUpdate(BaseModel):
    """What the LLM is allowed to pull out of a free-text message."""
    stage: str | None = None
    biomarkers: dict[str, str] = Field(default_factory=dict)
    prior_treatments: list[str] = Field(default_factory=list)
    other_facts: dict[str, str] = Field(default_factory=dict)


_UPDATE_SYSTEM = """\
You extract medical facts a patient states about themselves, to fill a matching
profile. You ONLY structure what is explicitly said — never guess or infer.

Return:
- "stage": disease stage if stated (e.g. "IIB", "metastatic"), else null.
- "biomarkers": map of marker -> status the patient states, e.g.
  {"her2": "positive", "egfr": "negative"}. Lowercase keys.
- "prior_treatments": treatments the patient says they have had, e.g.
  ["chemotherapy", "radiotherapy"]. Lowercase.
- "other_facts": any other clearly-stated, matching-relevant fact as key->value,
  e.g. {"brain_metastases": "no", "pregnant": "no"}. If the patient says they do
  NOT know / are not sure about something, record it with the value "unknown"
  so we don't ask again, e.g. {"ecog": "unknown"}.

Do NOT include age, sex, condition, or country (those come from the form).
Leave a field empty/null if the message doesn't mention it. Never invent values.
"""


def update_profile(profile: PatientProfile, message: str) -> PatientProfile:
    """Merge free-text facts from `message` into `profile` (in place) and return it.

    Rules enforced here (not by the LLM):
      * form fields are never in ProfileUpdate, so they can't change;
      * existing facts are kept; provided facts overwrite (corrections win);
      * "not sure" answers are recorded as "unknown".
    """
    if not message or not message.strip():
        return profile

    try:
        update = call_llm_json(_UPDATE_SYSTEM, message, ProfileUpdate, task="profile")
    except Exception:
        # A free-text extraction failing must never break the request; the user
        # can just try again. Keep the profile as-is.
        logging.getLogger("medmatch.profile").warning("profile extraction failed", exc_info=True)
        return profile

    if update.stage:
        profile.stage = update.stage
    for marker, status in update.biomarkers.items():
        profile.biomarkers[marker.lower()] = status
    for treatment in update.prior_treatments:
        t = treatment.strip()
        if t and t.lower() not in {x.lower() for x in profile.prior_treatments}:
            profile.prior_treatments.append(t)
    for key, value in update.other_facts.items():
        profile.other_facts[key] = value

    return profile


def apply_answer(profile: PatientProfile, attribute: str, answer: str) -> PatientProfile:
    """Record a structured answer to a criterion attribute (pure code, no LLM).

    Called when the user clicks an answer button. "Not sure" is stored as
    "unknown" so the attribute is considered answered and never re-asked.
    """
    normalized = "unknown" if answer.strip().lower() in {"not sure", "unsure", "unknown", "don't know"} else answer.strip()
    profile.answered[attribute] = normalized
    return profile
