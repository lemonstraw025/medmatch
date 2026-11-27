"""Turn per-criterion match results into a score and a label. Pure Python, no LLM.

Rules (from the spec):
  * an EXCLUSION criterion that is MET      -> not_eligible
  * an INCLUSION criterion that is NOT_MET  -> not_eligible
  * otherwise:
        score = reranker_score + fraction_met - penalty * (number of unknowns)
  * labels:
        not_eligible   - a hard rule above fired
        possible_match - survives, but has unknown criteria
        likely_match   - survives with no unknowns

We never say "eligible": the strongest label is "likely_match".
"""

from __future__ import annotations

from dataclasses import dataclass

LIKELY_MATCH = "likely_match"
POSSIBLE_MATCH = "possible_match"
NOT_ELIGIBLE = "not_eligible"

UNKNOWN_PENALTY = 0.1


@dataclass
class ScoreResult:
    label: str
    score: float
    n_total: int
    n_satisfied: int
    n_unknown: int
    eligible: bool  # False only for not_eligible


def _satisfied(ctype: str, status: str) -> bool:
    # An inclusion is satisfied when met; an exclusion when the patient does NOT
    # have the excluding thing (not_met).
    return (ctype == "inclusion" and status == "met") or (
        ctype == "exclusion" and status == "not_met"
    )


def _hard_fail(ctype: str, status: str) -> bool:
    return (ctype == "exclusion" and status == "met") or (
        ctype == "inclusion" and status == "not_met"
    )


def score_trial(reranker_score: float, criteria_results: list[dict]) -> ScoreResult:
    """criteria_results: list of {"type": inclusion|exclusion, "status": met|not_met|unknown}."""
    n_total = len(criteria_results)

    for c in criteria_results:
        if _hard_fail(c["type"], c["status"]):
            return ScoreResult(
                label=NOT_ELIGIBLE,
                score=float("-inf"),
                n_total=n_total,
                n_satisfied=sum(1 for x in criteria_results if _satisfied(x["type"], x["status"])),
                n_unknown=sum(1 for x in criteria_results if x["status"] == "unknown"),
                eligible=False,
            )

    n_satisfied = sum(1 for c in criteria_results if _satisfied(c["type"], c["status"]))
    n_unknown = sum(1 for c in criteria_results if c["status"] == "unknown")
    fraction_met = (n_satisfied / n_total) if n_total else 0.0

    score = reranker_score + fraction_met - UNKNOWN_PENALTY * n_unknown
    label = POSSIBLE_MATCH if n_unknown > 0 else LIKELY_MATCH

    return ScoreResult(
        label=label,
        score=score,
        n_total=n_total,
        n_satisfied=n_satisfied,
        n_unknown=n_unknown,
        eligible=True,
    )
