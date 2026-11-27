"""Profile -> filtered, ranked trial candidates.

Steps:
  1. build 2-4 SHORT queries from the profile (the MedCPT query encoder cuts off
     at 64 tokens, so we keep each query compact);
  2. run the hybrid search() for each and pool, keeping each trial's best
     cross-encoder score;
  3. apply HARD SQL filters: recruiting status, patient age within the trial's
     min/max, and sex in (ALL, patient sex);
  4. location: if the patient won't travel, trials with a RECRUITING site in
     their country come first and the rest are returned as "other countries".

`disable_filters=True` turns off steps 3-4 (needed for TREC evaluation later).
"""

from __future__ import annotations

from .db import connect
from .profile import PatientProfile
from .search_engine import search

POOL_LIMIT = 60  # how many candidates survive pooling before matching


def build_queries(profile: PatientProfile) -> list[str]:
    cond = profile.condition.strip()
    candidates = [cond]
    if profile.stage:
        candidates.append(f"{cond} stage {profile.stage}")
    if profile.biomarkers:
        marker, status = next(iter(profile.biomarkers.items()))
        candidates.append(f"{cond} {marker} {status}")
    if profile.prior_treatments:
        candidates.append(f"{cond} after {profile.prior_treatments[0]}")

    seen: set[str] = set()
    out: list[str] = []
    for q in candidates:
        q = " ".join(q.split())
        if q and q.lower() not in seen:
            out.append(q)
            seen.add(q.lower())
    return out[:3]


def _pool_queries(queries: list[str], pool_limit: int) -> list[dict]:
    best: dict[str, dict] = {}
    for q in queries:
        for t in search(q):
            nct = t["nct_id"]
            s = t.get("cross_encoder_score", float("-inf"))
            if nct not in best or s > best[nct].get("cross_encoder_score", float("-inf")):
                best[nct] = t
    pooled = sorted(
        best.values(),
        key=lambda t: t.get("cross_encoder_score", float("-inf")),
        reverse=True,
    )
    return pooled[:pool_limit]


def _phase_label(phases) -> str:
    if not phases:
        return ""
    nice = [p.replace("PHASE", "Phase ").replace("_", " ").title() if p != "NA" else "N/A" for p in phases]
    return ", ".join(nice)


def _apply_sql_filters(pooled: list[dict], profile: PatientProfile,
                       disable_filters: bool) -> list[dict]:
    if not pooled:
        return []
    ids = [t["nct_id"] for t in pooled]
    conn = connect()
    try:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT nct_id, status, min_age_years, max_age_years, sex "
                "FROM trials WHERE nct_id = ANY(%s)",
                (ids,),
            )
            attrs = {r[0]: (r[1], r[2], r[3], r[4]) for r in cur.fetchall()}
    finally:
        conn.close()

    kept = []
    for t in pooled:
        a = attrs.get(t["nct_id"])
        if a is None:
            continue
        status, min_age, max_age, sex_req = a
        t["status"] = status
        t["sex_req"] = sex_req
        t["phase"] = _phase_label(t.get("phases"))
        t["reranker_score"] = t.get("cross_encoder_score", 0.0)
        if not disable_filters:
            if status != "RECRUITING":
                continue
            if min_age is not None and profile.age < min_age:
                continue
            if max_age is not None and profile.age > max_age:
                continue
            if sex_req not in ("ALL", profile.sex):
                continue
        kept.append(t)
    return kept


def _attach_in_country_sites(kept: list[dict], profile: PatientProfile) -> None:
    if not kept:
        return
    ids = [t["nct_id"] for t in kept]
    conn = connect()
    try:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT nct_id, facility, city, state, country FROM trial_sites "
                "WHERE nct_id = ANY(%s) AND site_status = 'RECRUITING' AND country = %s",
                (ids, profile.country),
            )
            found: dict[str, dict] = {}
            for nct, facility, city, state, country in cur.fetchall():
                found.setdefault(nct, {
                    "facility": facility, "city": city,
                    "state": state, "country": country,
                })
    finally:
        conn.close()
    for t in kept:
        t["in_country_site"] = found.get(t["nct_id"])


def search_profile(profile: PatientProfile, disable_filters: bool = False,
                   pool_limit: int = POOL_LIMIT) -> dict:
    """Return {"queries", "trials", "other_country_trials"}.

    When the patient won't travel, "trials" are those with a recruiting site in
    their country and "other_country_trials" are the rest. Otherwise everything
    is in "trials".
    """
    queries = build_queries(profile)
    pooled = _pool_queries(queries, pool_limit)
    kept = _apply_sql_filters(pooled, profile, disable_filters)
    _attach_in_country_sites(kept, profile)

    if profile.willing_to_travel or disable_filters:
        return {"queries": queries, "trials": kept, "other_country_trials": []}

    in_country = [t for t in kept if t.get("in_country_site")]
    other = [t for t in kept if not t.get("in_country_site")]
    return {"queries": queries, "trials": in_country, "other_country_trials": other}
