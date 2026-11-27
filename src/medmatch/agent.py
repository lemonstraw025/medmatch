"""Agent logic: code drives the workflow, the LLM only does language tasks.

Three entry points, all async:
  * check_eligibility(session, nct_id): match one trial; if it has unknowns,
    return the most useful follow-up question.
  * answer(session, attribute, value): record a button answer and re-match only
    the trials that attribute touches.
  * narrow_down(session): match the top trials, pick the ONE attribute whose
    answer is expected to rule out the most (highly-ranked) trials, and ask it —
    until a stop condition is hit.

There are NO LLM tool loops: the LLM is used only to (a) parse criteria, (b)
judge criteria, and (c) phrase a question. All control flow is plain Python.
"""

from __future__ import annotations

import asyncio

from pydantic import BaseModel

from .criteria import get_criteria
from .llm import acall_llm_json
from .matching import match_trial_incremental
from .profile import apply_answer
from .session import Session

NARROW_TOP_N = 20
MAX_QUESTIONS = 6


# ======================================================================
# Matching helpers
# ======================================================================

async def _ensure_criteria(session: Session, nct_id: str) -> list[dict]:
    if nct_id in session.criteria_cache:
        return session.criteria_cache[nct_id]
    # get_criteria is sync (and may call the LLM to parse) -> off the event loop
    criteria = await asyncio.to_thread(get_criteria, nct_id)
    session.criteria_cache[nct_id] = criteria
    return criteria


async def _match(session: Session, nct_id: str) -> list[dict]:
    criteria = await _ensure_criteria(session, nct_id)
    cache = session.match_cache.setdefault(nct_id, {})
    return await match_trial_incremental(session.profile, criteria, cache)


def _find_trial(session: Session, nct_id: str) -> dict | None:
    for t in session.trials:
        if t["nct_id"] == nct_id:
            return t
    for t in session.other_country:
        if t["nct_id"] == nct_id:
            return t
    return None


# ======================================================================
# Question phrasing (LLM + template fallback)
# ======================================================================

class Question(BaseModel):
    question: str
    options: list[str]


_PHRASE_SYSTEM = """\
Turn one clinical-trial eligibility criterion into a short, plain-language
question a patient can answer about themselves. Keep it to one sentence, no
jargon. Provide 2-4 short answer options. ALWAYS include "Not sure" as the last
option. Do not ask about age or sex.
"""


async def _phrase(session: Session, criterion: dict) -> dict:
    attribute = criterion.get("attribute")
    text = criterion.get("text", "")
    try:
        q = await acall_llm_json(
            _PHRASE_SYSTEM,
            f"Attribute: {attribute}\nCriterion: {text}",
            Question,
            task="question",
        )
        options = list(q.options)
        if not any(o.strip().lower() in {"not sure", "unsure"} for o in options):
            options.append("Not sure")
        question_text = q.question
    except Exception:
        # Template fallback if the LLM misbehaves.
        question_text = f"Does this apply to you: {text}?"
        options = ["Yes", "No", "Not sure"]

    return {"attribute": attribute, "question": question_text, "options": options}


# ======================================================================
# check_eligibility
# ======================================================================

def _first_askable_unknown(session: Session, results: list[dict]) -> dict | None:
    # inclusion unknowns first, then exclusion; skip already-asked / attribute-less
    for want in ("inclusion", "exclusion"):
        for r in results:
            if r["status"] != "unknown" or r["type"] != want:
                continue
            attr = r.get("attribute")
            if attr and attr not in session.asked_attributes:
                return r
    return None


async def check_eligibility(session: Session, nct_id: str) -> dict:
    results = await _match(session, nct_id)
    question = None
    crit = _first_askable_unknown(session, results)
    if crit is not None:
        session.asked_attributes.add(crit["attribute"])
        question = await _phrase(session, crit)
    return {"nct_id": nct_id, "criteria": results, "question": question}


# ======================================================================
# answer
# ======================================================================

async def rematch_checked(session: Session) -> None:
    """Re-match every already-checked trial (e.g. after free-text facts change).
    The incremental matcher only re-calls the LLM for criteria that changed."""
    checked = list(session.match_cache.keys())
    await asyncio.gather(*(_match(session, nct) for nct in checked))


async def answer(session: Session, attribute: str, value: str) -> None:
    apply_answer(session.profile, attribute, value)
    session.asked_attributes.add(attribute)
    # Re-match only trials whose criteria mention this attribute; the incremental
    # matcher re-calls the LLM only for the criteria that actually changed.
    affected = [
        nct for nct, crits in session.criteria_cache.items()
        if any(c.get("attribute") == attribute for c in crits)
    ]
    await asyncio.gather(*(_match(session, nct) for nct in affected))


# ======================================================================
# narrow_down
# ======================================================================

def _choose_attribute(session: Session) -> dict | None:
    """Pick the unknown-criterion attribute expected to eliminate the most
    highly-ranked trials. Weight by rank (top trials count more)."""
    ranked = session.top_eligible(NARROW_TOP_N)
    attr_weight: dict[str, float] = {}
    attr_crit: dict[str, dict] = {}
    for pos, item in enumerate(ranked):
        weight = 1.0 / (pos + 1)
        for c in (item.get("criteria") or []):
            if c["status"] != "unknown":
                continue
            attr = c.get("attribute")
            if not attr or attr in session.asked_attributes:
                continue
            attr_weight[attr] = attr_weight.get(attr, 0.0) + weight
            attr_crit.setdefault(attr, c)
    if not attr_weight:
        return None
    best = max(attr_weight, key=attr_weight.get)
    return attr_crit[best]


async def narrow_down(session: Session) -> dict:
    """Match the top trials and return the next question, or signal done."""
    targets = session.trials[:NARROW_TOP_N]
    await asyncio.gather(*(_match(session, t["nct_id"]) for t in targets))

    top5 = session.top_eligible(5)
    top5_ids = [it["nct_id"] for it in top5]

    all_known = bool(top5) and all((it["n_unknown"] or 0) == 0 for it in top5)
    unchanged = session.narrow_questions_asked > 0 and top5_ids == session.last_top5
    enough = session.narrow_questions_asked >= MAX_QUESTIONS
    session.last_top5 = top5_ids

    if all_known or unchanged or enough:
        return {"done": True, "question": None}

    criterion = _choose_attribute(session)
    if criterion is None:
        return {"done": True, "question": None}

    session.asked_attributes.add(criterion["attribute"])
    session.narrow_questions_asked += 1
    question = await _phrase(session, criterion)
    return {"done": False, "question": question}
