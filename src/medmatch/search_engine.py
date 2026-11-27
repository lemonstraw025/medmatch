"""Hybrid retrieval: MedCPT semantic + BM25 -> pooled -> cross-encoder rerank.

This is the same algorithm as hybrid_search.py, refactored so it is safe to
IMPORT: nothing heavy happens at import time. The MedCPT models, the BM25 index
and a database connection are loaded once, lazily, the first time `search()` is
called (or via `warmup()`). That keeps the FastAPI app and the test suite fast
to import, and lets us load the models once at server startup on purpose.

Public entry point:
    search(query) -> list[trial dicts], best first (unchanged behaviour).
"""

from __future__ import annotations

import json
import os
import threading

import bm25s
import torch
from transformers import (
    AutoModel,
    AutoModelForSequenceClassification,
    AutoTokenizer,
)

from .config import REPO_ROOT
from .db import connect as _connect

# --- tuning (same as hybrid_search.py) ---
SEMANTIC_K = 60
BM25_K = 60
CANDIDATE_K = 80
FINAL_K = 20

QUERY_MODEL = "ncbi/MedCPT-Query-Encoder"
CROSS_ENCODER_MODEL = "ncbi/MedCPT-Cross-Encoder"
QUERY_MAX_LENGTH = 64
CROSS_MAX_LENGTH = 512
BATCH_SIZE = 16

BM25_INDEX_DIR = str(REPO_ROOT / "bm25_index")
BM25_IDS_FILE = str(REPO_ROOT / "bm25_ids.json")
BM25_TRIALS_FILE = str(REPO_ROOT / "bm25_trials.json")
BM25_STOPWORDS = None


# ======================================================================
# Lazy one-time state
# ======================================================================

class _Engine:
    device: str
    bm25 = None
    bm25_ids: list[str]
    query_tokenizer = None
    query_model = None
    cross_tokenizer = None
    cross_model = None


_engine: _Engine | None = None
_lock = threading.Lock()


def _pick_device() -> str:
    if torch.cuda.is_available():
        return "cuda"
    if torch.backends.mps.is_available():
        return "mps"
    return "cpu"


def _load_bm25_ids() -> list[str]:
    if os.path.exists(BM25_IDS_FILE):
        with open(BM25_IDS_FILE) as f:
            return json.load(f)
    # fallback: old 128MB file (kept only so it still works if ids are missing)
    with open(BM25_TRIALS_FILE) as f:
        return [t["nct_id"] for t in json.load(f)]


def warmup() -> _Engine:
    """Load models/index/DB once. Safe to call repeatedly (idempotent)."""
    global _engine
    if _engine is not None:
        return _engine
    with _lock:
        if _engine is not None:
            return _engine
        e = _Engine()
        e.device = _pick_device()
        print(f"[search] device: {e.device}")
        print("[search] loading BM25 index...")
        e.bm25 = bm25s.BM25.load(BM25_INDEX_DIR, mmap=True)
        e.bm25_ids = _load_bm25_ids()
        print("[search] loading MedCPT query encoder...")
        e.query_tokenizer = AutoTokenizer.from_pretrained(QUERY_MODEL)
        e.query_model = AutoModel.from_pretrained(QUERY_MODEL).to(e.device).eval()
        print("[search] loading MedCPT cross-encoder...")
        e.cross_tokenizer = AutoTokenizer.from_pretrained(CROSS_ENCODER_MODEL)
        e.cross_model = (
            AutoModelForSequenceClassification.from_pretrained(CROSS_ENCODER_MODEL)
            .to(e.device)
            .eval()
        )
        _engine = e
        print("[search] ready.")
        return _engine


# ======================================================================
# Retrievers
# ======================================================================

def _semantic_search(e: _Engine, conn, query: str, k: int = SEMANTIC_K) -> list[dict]:
    inputs = e.query_tokenizer(
        query, truncation=True, padding=True,
        max_length=QUERY_MAX_LENGTH, return_tensors="pt",
    )
    inputs = {key: val.to(e.device) for key, val in inputs.items()}
    with torch.no_grad():
        emb = e.query_model(**inputs).last_hidden_state[:, 0, :]
        emb = torch.nn.functional.normalize(emb, p=2, dim=1)
    emb = emb[0].cpu().numpy()

    with conn.cursor() as cur:
        cur.execute(
            "SELECT nct_id, 1 - (embedding <=> %s) AS similarity "
            "FROM trials WHERE embedding IS NOT NULL "
            "ORDER BY embedding <=> %s LIMIT %s",
            (emb, emb, k),
        )
        rows = cur.fetchall()
    return [
        {"nct_id": nct_id, "semantic_rank": rank, "semantic_score": float(sim)}
        for rank, (nct_id, sim) in enumerate(rows, start=1)
    ]


def _bm25_search(e: _Engine, query: str, k: int = BM25_K) -> list[dict]:
    tokens = bm25s.tokenize([query], stopwords=BM25_STOPWORDS, show_progress=False)
    k = min(k, len(e.bm25_ids))
    results, scores = e.bm25.retrieve(tokens, k=k, show_progress=False)
    out = []
    for rank in range(k):
        doc_index = int(results[0][rank])
        out.append({
            "nct_id": e.bm25_ids[doc_index],
            "bm25_rank": rank + 1,
            "bm25_score": float(scores[0][rank]),
        })
    return out


def _pool(semantic: list[dict], bm25: list[dict], limit: int = CANDIDATE_K):
    info: dict[str, dict] = {}
    for c in semantic:
        info[c["nct_id"]] = {**c, "bm25_rank": None, "bm25_score": None}
    for c in bm25:
        if c["nct_id"] in info:
            info[c["nct_id"]].update(bm25_rank=c["bm25_rank"], bm25_score=c["bm25_score"])
        else:
            info[c["nct_id"]] = {**c, "semantic_rank": None, "semantic_score": None}

    order, seen = [], set()
    for i in range(max(len(semantic), len(bm25))):
        for lst in (semantic, bm25):
            if i < len(lst) and lst[i]["nct_id"] not in seen:
                order.append(lst[i]["nct_id"])
                seen.add(lst[i]["nct_id"])
    return order[:limit], info


def _fetch_trials(conn, nct_ids: list[str]) -> dict[str, dict]:
    with conn.cursor() as cur:
        cur.execute(
            "SELECT nct_id, title, conditions, interventions, brief_summary, "
            "detailed_description, eligibility_criteria, url, phases "
            "FROM trials WHERE nct_id = ANY(%s)",
            (nct_ids,),
        )
        rows = cur.fetchall()
    trials = {}
    for nct_id, title, cond, interv, summary, desc, elig, url, phases in rows:
        trials[nct_id] = {
            "nct_id": nct_id,
            "title": title or "",
            "conditions": cond or "",
            "interventions": interv or "",
            "summary": summary or "",
            "detailed_description": desc or "",
            "eligibility": elig or "",
            "url": url or "",
            "phases": phases or [],
        }
    return trials


def _trial_text(t: dict) -> str:
    return (
        f"Title: {t['title']}\n"
        f"Conditions: {t['conditions']}\n"
        f"Interventions: {t['interventions']}\n"
        f"Eligibility criteria: {t['eligibility']}\n"
        f"Summary: {t['summary']}"
    )


def _rerank(e: _Engine, query: str, candidates: list[dict]) -> list[dict]:
    for start in range(0, len(candidates), BATCH_SIZE):
        batch = candidates[start:start + BATCH_SIZE]
        inputs = e.cross_tokenizer(
            [query] * len(batch), [_trial_text(t) for t in batch],
            truncation="only_second", padding=True,
            max_length=CROSS_MAX_LENGTH, return_tensors="pt",
        )
        inputs = {key: val.to(e.device) for key, val in inputs.items()}
        with torch.no_grad():
            scores = e.cross_model(**inputs).logits.squeeze(-1).cpu().tolist()
        if isinstance(scores, float):
            scores = [scores]
        for trial, score in zip(batch, scores):
            trial["cross_encoder_score"] = float(score)
    return sorted(candidates, key=lambda t: t["cross_encoder_score"], reverse=True)


# ======================================================================
# Public entry point
# ======================================================================

def search(query: str, use_cross_encoder: bool = True) -> list[dict]:
    """Return all pooled candidates for `query`, best first (unchanged behaviour)."""
    e = warmup()
    # A short-lived connection per search: Neon closes idle connections, so a
    # module-level one goes stale ("the connection is closed"). The models stay
    # cached on the engine; only the cheap DB connection is per-call.
    conn = _connect()
    try:
        semantic = _semantic_search(e, conn, query)
        bm25 = _bm25_search(e, query)
        order, info = _pool(semantic, bm25)
        trials = _fetch_trials(conn, order)
    finally:
        conn.close()

    candidates = [{**trials[n], **info[n]} for n in order if n in trials]
    if use_cross_encoder:
        return _rerank(e, query, candidates)
    return candidates
