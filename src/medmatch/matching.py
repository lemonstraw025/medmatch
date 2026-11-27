"""Judge a trial's eligibility criteria against the patient profile.

One LLM call per trial (over its criteria), run concurrently across trials by
the agent. For each criterion we get {status: met|not_met|unknown, evidence}.

Two project rules are enforced in the prompt:
  * Exclusion criteria are phrased as "does the patient HAVE this?" so "met"
    means the excluding thing is present.
  * If the profile doesn't mention something, the status is UNKNOWN — never
    assume. No general medical guessing, only stated facts.

`match_trial_incremental` adds the "only re-check what changed" optimisation: a
criterion is re-sent to the LLM only if the patient's value for its attribute
changed since the last match (or it was never matched). Unchanged criteria are
served from the per-trial cache, so answering one question doesn't re-run the
whole matrix.
"""

from __future__ import annotations

import logging
from typing import Literal

from pydantic import BaseModel

from .llm import acall_llm_json
from .profile import PatientProfile

log = logging.getLogger("medmatch.matching")

Status = Literal["met", "not_met", "unknown"]


class CriterionResult(BaseModel):
    criterion_id: int
    status: Status
    evidence: str = ""


class MatchResults(BaseModel):
    results: list[CriterionResult]


_SYSTEM = """\
You decide, for each eligibility criterion, whether the patient MEETS it, does
NOT meet it, or it is UNKNOWN from the stated facts.

For an INCLUSION criterion:
  - "met": the patient clearly satisfies it.
  - "not_met": the patient clearly does not.
  - "unknown": the facts don't say.

For an EXCLUSION criterion, ask "does the patient HAVE this / is this true of
them?":
  - "met": the patient HAS the excluding thing (this would exclude them).
  - "not_met": the patient clearly does NOT have it.
  - "unknown": the facts don't say.

CRITICAL: Use ONLY the patient facts provided. If a fact is not mentioned, the
status is "unknown" — never assume presence or absence, and never reason from
general medical likelihood.

"evidence": a short phrase citing the patient fact used, or "not stated" when
unknown. Return exactly one result per criterion id given.
"""


def _render_criteria(criteria: list[dict]) -> str:
    lines = []
    for c in criteria:
        extra = f" (required: {c['required_value']})" if c.get("required_value") else ""
        lines.append(f"[{c['criterion_id']}] ({c['type']}) {c['text']}{extra}")
    return "\n".join(lines)


async def _call_match(profile: PatientProfile, criteria: list[dict]) -> dict[int, dict]:
    user = (
        "PATIENT FACTS:\n" + profile.to_prompt()
        + "\n\nCRITERIA:\n" + _render_criteria(criteria)
    )
    try:
        out = await acall_llm_json(_SYSTEM, user, MatchResults, task="matching")
    except Exception:
        # If the judge call fails (rate limit, bad JSON), treat these criteria as
        # unknown rather than failing the whole request. They'll be re-judged
        # next time the profile changes.
        log.warning("match call failed; marking %d criteria unknown", len(criteria), exc_info=True)
        return {c["criterion_id"]: {"status": "unknown", "evidence": "not assessed"} for c in criteria}
    return {r.criterion_id: {"status": r.status, "evidence": r.evidence} for r in out.results}


def _assemble(criteria: list[dict], cache: dict[int, dict]) -> list[dict]:
    results = []
    for c in criteria:
        cid = c["criterion_id"]
        entry = cache.get(cid, {"status": "unknown", "evidence": ""})
        results.append({
            "criterion_id": cid,
            "type": c["type"],
            "text": c["text"],
            "attribute": c.get("attribute"),
            "status": entry["status"],
            "evidence": entry.get("evidence", ""),
        })
    return results


async def match_trial(profile: PatientProfile, criteria: list[dict]) -> list[dict]:
    """Full match of every criterion (no cache)."""
    if not criteria:
        return []
    fresh = await _call_match(profile, criteria)
    cache = {
        cid: {"status": r["status"], "evidence": r["evidence"]}
        for cid, r in fresh.items()
    }
    return _assemble(criteria, cache)


async def match_trial_incremental(profile: PatientProfile, criteria: list[dict],
                                  cache: dict[int, dict]) -> list[dict]:
    """Match using a per-trial cache, only re-asking for changed criteria.

    `cache` maps criterion_id -> {status, evidence, basis}. It is mutated in
    place so the caller can persist it on the session.
    """
    if not criteria:
        return []

    subset = []
    for c in criteria:
        cid = c["criterion_id"]
        basis = profile.value_for(c.get("attribute"))
        cached = cache.get(cid)
        if cached is None or cached.get("basis") != basis:
            subset.append(c)

    if subset:
        fresh = await _call_match(profile, subset)
        for c in subset:
            cid = c["criterion_id"]
            r = fresh.get(cid, {"status": "unknown", "evidence": "not stated"})
            cache[cid] = {
                "status": r["status"],
                "evidence": r["evidence"],
                "basis": profile.value_for(c.get("attribute")),
            }

    return _assemble(criteria, cache)
