"""Turn a trial's free-text eligibility criteria into structured rows.

The eligibility text looks like:

    Inclusion Criteria:
    * Histologically confirmed invasive breast carcinoma
    * ECOG performance status 0-2
    Exclusion Criteria:
    * Previous radiotherapy to the chest
    * Pregnant or breastfeeding

An LLM splits that into atomic criteria stored in the `trial_criteria` table:
(nct_id, criterion_id, type, text, attribute, required_value).

Two important project rules live here:
  * Parsing is LAZY: a trial is parsed the first time something needs it, and
    the result is cached PERMANENTLY in Postgres (the criteria_parsed_at marker
    on `trials`). A batch script can warm the whole table up front.
  * Age and sex criteria are deliberately SKIPPED — those are handled by SQL
    (min_age_years / max_age_years / sex), not by the LLM.
"""

from __future__ import annotations

import asyncio
import logging
from typing import Literal

from pydantic import BaseModel

from .db import connect
from .llm import acall_llm_json, call_llm_json

log = logging.getLogger("medmatch.criteria")


# ======================================================================
# Schema the LLM must return
# ======================================================================

class Criterion(BaseModel):
    type: Literal["inclusion", "exclusion"]
    text: str
    attribute: str | None = None
    required_value: str | None = None


class CriteriaList(BaseModel):
    criteria: list[Criterion]


_SYSTEM = """\
You convert a clinical trial's eligibility criteria (free text) into a
structured list of atomic criteria.

Rules:
- Split compound or multi-part bullet points into separate atomic criteria.
- "type": "inclusion" if the patient MUST satisfy it to join, "exclusion" if
  having/being it keeps them OUT.
- "text": the single criterion restated in short, plain language.
- "attribute": a short machine-readable key for WHAT is checked, lowercase and
  dot-namespaced when natural. Examples: "biomarker.her2", "biomarker.egfr",
  "prior_treatment.chemotherapy", "prior_treatment.immunotherapy",
  "condition.brain_metastases", "performance_status.ecog", "pregnancy",
  "lab.anc". Reuse the SAME key for the same concept. Use null only when it
  truly maps to no discrete attribute.
- "required_value": the value the patient needs for the criterion to be MET,
  as a short string ("positive", "negative", "yes", "no", "<=2", ">=1000",
  "measurable"), or null if not applicable.
- SKIP criteria that are purely about age or sex/gender; the system handles
  those separately. Do not emit them.
- Do NOT invent criteria. Only structure what the text says. If there are no
  real criteria, return an empty list.
"""


def parse_eligibility(text: str | None) -> list[Criterion]:
    """Call the LLM to structure one trial's eligibility text (no DB)."""
    if not text or not text.strip():
        return []
    result = call_llm_json(_SYSTEM, text, CriteriaList, task="criteria")
    return result.criteria


async def aparse_eligibility(text: str | None) -> list[Criterion]:
    if not text or not text.strip():
        return []
    result = await acall_llm_json(_SYSTEM, text, CriteriaList, task="criteria")
    return result.criteria


# ======================================================================
# DB helpers
# ======================================================================

def _read_trial(nct_id: str, conn) -> tuple[bool, str | None]:
    """Return (already_parsed, eligibility_text). Raises KeyError if unknown."""
    with conn.cursor() as cur:
        cur.execute(
            "SELECT criteria_parsed_at, eligibility_criteria "
            "FROM trials WHERE nct_id = %s",
            (nct_id,),
        )
        row = cur.fetchone()
    if row is None:
        raise KeyError(f"unknown trial {nct_id}")
    return row[0] is not None, row[1]


def _load_stored(nct_id: str, conn) -> list[dict]:
    with conn.cursor() as cur:
        cur.execute(
            "SELECT criterion_id, type, text, attribute, required_value "
            "FROM trial_criteria WHERE nct_id = %s ORDER BY criterion_id",
            (nct_id,),
        )
        rows = cur.fetchall()
    return [
        {
            "criterion_id": cid,
            "type": ctype,
            "text": text,
            "attribute": attribute,
            "required_value": required_value,
        }
        for cid, ctype, text, attribute, required_value in rows
    ]


def _store(nct_id: str, criteria: list[Criterion], conn) -> None:
    """Replace this trial's criteria and stamp it as parsed (one transaction)."""
    with conn.cursor() as cur:
        cur.execute("DELETE FROM trial_criteria WHERE nct_id = %s", (nct_id,))
        for cid, c in enumerate(criteria):
            cur.execute(
                "INSERT INTO trial_criteria "
                "(nct_id, criterion_id, type, text, attribute, required_value) "
                "VALUES (%s, %s, %s, %s, %s, %s)",
                (nct_id, cid, c.type, c.text, c.attribute, c.required_value),
            )
        cur.execute(
            "UPDATE trials SET criteria_parsed_at = now() WHERE nct_id = %s",
            (nct_id,),
        )
    conn.commit()


# ======================================================================
# Public: lazy get (sync + async)
# ======================================================================

def get_criteria(nct_id: str, force: bool = False) -> list[dict]:
    """Return this trial's structured criteria, parsing + caching on first use."""
    conn = connect()
    try:
        parsed, text = _read_trial(nct_id, conn)
        if parsed and not force:
            return _load_stored(nct_id, conn)
        try:
            criteria = parse_eligibility(text)   # LLM call (not holding a txn open)
        except Exception:
            # Don't crash a check if parsing hiccups; leave it unparsed to retry.
            log.warning("criteria parse failed for %s", nct_id, exc_info=True)
            return []
        _store(nct_id, criteria, conn)
        return _load_stored(nct_id, conn)
    finally:
        conn.close()


async def aget_criteria(nct_id: str, force: bool = False) -> list[dict]:
    """Async twin, for parsing many trials concurrently."""
    conn = connect()
    try:
        parsed, text = _read_trial(nct_id, conn)
        if parsed and not force:
            return _load_stored(nct_id, conn)
        try:
            criteria = await aparse_eligibility(text)
        except Exception:
            log.warning("criteria parse failed for %s", nct_id, exc_info=True)
            return []
        _store(nct_id, criteria, conn)
        return _load_stored(nct_id, conn)
    finally:
        conn.close()


# ======================================================================
# Batch warm-up
# ======================================================================

async def parse_batch(limit: int | None = None, concurrency: int = 4,
                      force: bool = False) -> None:
    """Parse many trials concurrently. By default only unparsed trials."""
    conn = connect()
    try:
        where = "eligibility_criteria IS NOT NULL"
        if not force:
            where += " AND criteria_parsed_at IS NULL"
        sql = f"SELECT nct_id FROM trials WHERE {where} ORDER BY nct_id"
        if limit:
            sql += f" LIMIT {int(limit)}"
        with conn.cursor() as cur:
            cur.execute(sql)
            nct_ids = [r[0] for r in cur.fetchall()]
    finally:
        conn.close()

    print(f"Parsing {len(nct_ids)} trials (concurrency={concurrency})...")
    sem = asyncio.Semaphore(concurrency)
    done = 0

    async def worker(nct_id: str) -> None:
        nonlocal done
        async with sem:
            try:
                await aget_criteria(nct_id, force=force)
            except Exception as exc:  # keep going; report at the end
                print(f"  ! {nct_id}: {exc}")
            finally:
                done += 1
                if done % 50 == 0:
                    print(f"  {done}/{len(nct_ids)}")

    await asyncio.gather(*(worker(n) for n in nct_ids))
    print(f"Done. Parsed {len(nct_ids)} trials.")


if __name__ == "__main__":
    import argparse

    ap = argparse.ArgumentParser(description="Batch-parse trial eligibility criteria.")
    ap.add_argument("--limit", type=int, default=None, help="max trials to parse")
    ap.add_argument("--concurrency", type=int, default=4)
    ap.add_argument("--force", action="store_true", help="re-parse already-parsed trials")
    args = ap.parse_args()

    asyncio.run(parse_batch(limit=args.limit, concurrency=args.concurrency, force=args.force))
