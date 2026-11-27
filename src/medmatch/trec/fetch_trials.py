"""Fetch the text of every TREC-judged trial from ClinicalTrials.gov.

The TREC Clinical Trials track judged a frozen 2021 snapshot of
ClinicalTrials.gov. Our own corpus only holds *currently recruiting* trials,
so ~97% of the judged trials are not in it. To evaluate the ranker on the
official pools we fetch the judged trials' text directly from the live v2 API
(by NCT id) and cache them to disk once.

Output: eval/data/trec_trials.jsonl, one JSON object per line with the same
fields the retrieval engine's cross-encoder consumes
(title / conditions / interventions / eligibility / summary).

Run:  uv run python -m medmatch.trec.fetch_trials
"""

from __future__ import annotations

import json
import time
from pathlib import Path

import httpx

from ..config import REPO_ROOT

API = "https://clinicaltrials.gov/api/v2/studies"
FIELDS = "NCTId,BriefTitle,Condition,InterventionName,EligibilityCriteria,BriefSummary"
BATCH = 150            # NCT ids per request (keeps the URL well under length limits)
DATA_DIR = REPO_ROOT / "eval" / "data"
IDS_FILE = DATA_DIR / "judged_ids.txt"
OUT_FILE = DATA_DIR / "trec_trials.jsonl"


def _parse_study(study: dict) -> dict:
    ps = study.get("protocolSection", {})
    ident = ps.get("identificationModule", {})
    desc = ps.get("descriptionModule", {})
    cond = ps.get("conditionsModule", {})
    arms = ps.get("armsInterventionsModule", {})
    elig = ps.get("eligibilityModule", {})
    interventions = [i.get("name", "") for i in arms.get("interventions", [])]
    return {
        "nct_id": ident.get("nctId", ""),
        "title": ident.get("briefTitle", "") or "",
        "conditions": ", ".join(cond.get("conditions", []) or []),
        "interventions": ", ".join(x for x in interventions if x),
        "eligibility": elig.get("eligibilityCriteria", "") or "",
        "summary": desc.get("briefSummary", "") or "",
    }


def _fetch_batch(client: httpx.Client, ids: list[str]) -> list[dict]:
    params = {"filter.ids": ",".join(ids), "fields": FIELDS, "pageSize": len(ids)}
    for attempt in range(1, 6):
        try:
            r = client.get(API, params=params, timeout=60)
            r.raise_for_status()
            return [_parse_study(s) for s in r.json().get("studies", [])]
        except (httpx.HTTPError, httpx.TransportError) as e:
            if attempt == 5:
                print(f"  giving up on a batch: {e!r}")
                return []
            time.sleep(2 ** attempt)
    return []


def fetch_all() -> None:
    ids = [x.strip() for x in IDS_FILE.read_text().splitlines() if x.strip()]
    done: set[str] = set()
    if OUT_FILE.exists():
        for line in OUT_FILE.open():
            try:
                done.add(json.loads(line)["nct_id"])
            except Exception:
                pass
        print(f"resuming: {len(done)} already cached")
    todo = [i for i in ids if i not in done]
    print(f"fetching {len(todo)} / {len(ids)} judged trials in batches of {BATCH}")

    written = 0
    with httpx.Client() as client, OUT_FILE.open("a") as out:
        for start in range(0, len(todo), BATCH):
            batch = todo[start:start + BATCH]
            for rec in _fetch_batch(client, batch):
                if rec["nct_id"]:
                    out.write(json.dumps(rec) + "\n")
                    written += 1
            out.flush()
            if (start // BATCH) % 10 == 0:
                print(f"  {start + len(batch)}/{len(todo)} requested, {written} written")
    print(f"done. {written} new trials written to {OUT_FILE}")


if __name__ == "__main__":
    fetch_all()
