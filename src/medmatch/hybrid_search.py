# MedMatch hybrid search
# BM25 + MedCPT semantic search -> candidate pooling -> MedCPT cross-encoder reranking.
# On our data, pooling both candidate lists and letting the cross-encoder rerank them
# works better than adding RRF as an extra step.

import os
import sys

# When this file is run directly (`python src/medmatch/hybrid_search.py`),
# Python puts its own folder first on sys.path. That folder contains profile.py,
# which SHADOWS the standard-library `profile` module that torch imports
# internally (torch._dynamo -> cProfile -> profile) -> ImportError. Drop our own
# folder from the path before importing torch so the stdlib module wins.
# (Running as `python -m medmatch.hybrid_search` avoids this too.)
_here = os.path.dirname(os.path.abspath(__file__))
sys.path[:] = [p for p in sys.path if os.path.abspath(p or os.getcwd()) != _here]

import json

import bm25s
import psycopg
import torch
from dotenv import load_dotenv
from pgvector.psycopg import register_vector
from transformers import (
    AutoModel,
    AutoModelForSequenceClassification,
    AutoTokenizer,
)


# =========================
# CONFIGURATION
# =========================

SEMANTIC_K = 100       # candidates from MedCPT
BM25_K = 100           # candidates from BM25
CANDIDATE_K = 150      # max pairs sent to the cross-encoder
FINAL_K = 20           # results shown / sent to LLM eligibility

USE_CROSS_ENCODER = True

QUERY_MODEL = "ncbi/MedCPT-Query-Encoder"
CROSS_ENCODER_MODEL = "ncbi/MedCPT-Cross-Encoder"

QUERY_MAX_LENGTH = 64      # MedCPT query encoder is trained on short queries
CROSS_MAX_LENGTH = 512
BATCH_SIZE = 16

BM25_INDEX_DIR = "bm25_index"
BM25_IDS_FILE = "bm25_ids.json"        # preferred: plain list of nct_ids
BM25_TRIALS_FILE = "bm25_trials.json"  # fallback: old file with full trial dicts

# Must match the settings used when the BM25 index was BUILT.
# If you built it with bm25s.tokenize(corpus, stopwords="en"), set this to "en".
BM25_STOPWORDS = None


# =========================
# ONE-TIME SETUP (runs once on import)
# =========================

if torch.cuda.is_available():
    device = "cuda"
elif torch.backends.mps.is_available():
    device = "mps"
else:
    device = "cpu"
print(f"Using device: {device}")

load_dotenv()
conn = psycopg.connect(os.getenv("DATABASE_URL"))
register_vector(conn)


def load_bm25_ids():
    """Return the list mapping BM25 document positions -> nct_id."""
    if os.path.exists(BM25_IDS_FILE):
        with open(BM25_IDS_FILE) as f:
            return json.load(f)
    # Fallback for the old format. Rebuild the index and save bm25_ids.json
    # in the same script so the two files can never get out of sync.
    with open(BM25_TRIALS_FILE) as f:
        return [trial["nct_id"] for trial in json.load(f)]


print("Loading BM25 index...")
bm25_retriever = bm25s.BM25.load(BM25_INDEX_DIR, mmap=True)
bm25_ids = load_bm25_ids()

print("Loading MedCPT query encoder...")
query_tokenizer = AutoTokenizer.from_pretrained(QUERY_MODEL)
query_model = AutoModel.from_pretrained(QUERY_MODEL).to(device).eval()

if USE_CROSS_ENCODER:
    print("Loading MedCPT cross-encoder...")
    cross_tokenizer = AutoTokenizer.from_pretrained(CROSS_ENCODER_MODEL)
    # Classification head -> outputs.logits (plain AutoModel has no logits)
    cross_model = (
        AutoModelForSequenceClassification.from_pretrained(CROSS_ENCODER_MODEL)
        .to(device)
        .eval()
    )


# =========================
# RETRIEVERS
# =========================

def semantic_search(query: str, k: int = SEMANTIC_K) -> list[dict]:
    inputs = query_tokenizer(
        query,
        truncation=True,
        padding=True,
        max_length=QUERY_MAX_LENGTH,
        return_tensors="pt",
    )
    inputs = {key: value.to(device) for key, value in inputs.items()}

    with torch.no_grad():
        embedding = query_model(**inputs).last_hidden_state[:, 0, :]
        embedding = torch.nn.functional.normalize(embedding, p=2, dim=1)
    embedding = embedding[0].cpu().numpy()

    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT nct_id, 1 - (embedding <=> %s) AS similarity
            FROM trials
            WHERE embedding IS NOT NULL
            ORDER BY embedding <=> %s
            LIMIT %s
            """,
            (embedding, embedding, k),
        )
        rows = cur.fetchall()

    return [
        {"nct_id": nct_id, "semantic_rank": rank, "semantic_score": float(sim)}
        for rank, (nct_id, sim) in enumerate(rows, start=1)
    ]


def bm25_search(query: str, k: int = BM25_K) -> list[dict]:
    query_tokens = bm25s.tokenize([query], stopwords=BM25_STOPWORDS, show_progress=False)
    k = min(k, len(bm25_ids))
    results, scores = bm25_retriever.retrieve(query_tokens, k=k, show_progress=False)

    candidates = []
    for rank in range(k):
        doc_index = int(results[0][rank])
        if doc_index >= len(bm25_ids):
            raise ValueError(
                "BM25 index and ID file are out of sync. Rebuild both together."
            )
        candidates.append({
            "nct_id": bm25_ids[doc_index],
            "bm25_rank": rank + 1,
            "bm25_score": float(scores[0][rank]),
        })
    return candidates


# =========================
# CANDIDATE POOLING
# =========================

def pool_candidates(semantic: list[dict], bm25: list[dict], limit: int = CANDIDATE_K):
    """Interleave both lists (semantic, bm25, semantic, ...), dedupe, cap at `limit`."""
    info = {}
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

    order = order[:limit]
    return order, info


def fetch_trials(nct_ids: list[str]) -> dict[str, dict]:
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT nct_id, title, conditions, interventions, brief_summary,
                   detailed_description, eligibility_criteria, url
            FROM trials
            WHERE nct_id = ANY(%s)
            """,
            (nct_ids,),
        )
        rows = cur.fetchall()

    trials = {}
    for nct_id, title, conditions, interventions, summary, description, eligibility, url in rows:
        trials[nct_id] = {
            "nct_id": nct_id,
            "title": title or "",
            "conditions": conditions or "",
            "interventions": interventions or "",
            "summary": summary or "",
            "detailed_description": description or "",
            "eligibility": eligibility or "",
            "url": url or "",
        }
    return trials


# =========================
# CROSS-ENCODER RERANKING
# =========================

def trial_text(trial: dict) -> str:
    # Only 512 tokens fit, so the most useful fields go first.
    # The detailed description is left out on purpose (it usually crowds out
    # the eligibility criteria). Test adding it back on TREC.
    return (
        f"Title: {trial['title']}\n"
        f"Conditions: {trial['conditions']}\n"
        f"Interventions: {trial['interventions']}\n"
        f"Eligibility criteria: {trial['eligibility']}\n"
        f"Summary: {trial['summary']}"
    )


def rerank(query: str, candidates: list[dict]) -> list[dict]:
    for start in range(0, len(candidates), BATCH_SIZE):
        batch = candidates[start:start + BATCH_SIZE]
        inputs = cross_tokenizer(
            [query] * len(batch),
            [trial_text(t) for t in batch],
            truncation="only_second",   # never cut the patient text
            padding=True,
            max_length=CROSS_MAX_LENGTH,
            return_tensors="pt",
        )
        inputs = {key: value.to(device) for key, value in inputs.items()}

        with torch.no_grad():
            scores = cross_model(**inputs).logits.squeeze(-1).cpu().tolist()
        if isinstance(scores, float):   # batch of size 1
            scores = [scores]

        for trial, score in zip(batch, scores):
            trial["cross_encoder_score"] = float(score)

    return sorted(candidates, key=lambda t: t["cross_encoder_score"], reverse=True)


# =========================
# PUBLIC ENTRY POINT
# =========================

def search(query: str, use_cross_encoder: bool = USE_CROSS_ENCODER) -> list[dict]:
    """Return ALL pooled candidates, best first.
    The app shows the top FINAL_K; the eval harness scores the full list."""
    semantic = semantic_search(query)
    bm25 = bm25_search(query)
    order, info = pool_candidates(semantic, bm25)

    trials = fetch_trials(order)
    candidates = []
    for nct_id in order:
        if nct_id in trials:
            candidates.append({**trials[nct_id], **info[nct_id]})

    if use_cross_encoder:
        return rerank(query, candidates)
    return candidates


def print_results(results: list[dict], k: int = FINAL_K) -> None:
    print("\n" + "=" * 80 + "\nFINAL RESULTS\n" + "=" * 80)
    for rank, t in enumerate(results[:k], start=1):
        print(f"\nRANK {rank}\n" + "-" * 80)
        print(f"NCT ID:        {t['nct_id']}")
        print(f"Title:         {t['title']}")
        print(f"Conditions:    {t['conditions']}")
        print(f"Interventions: {t['interventions']}")
        print(f"Semantic rank: {t['semantic_rank']}   BM25 rank: {t['bm25_rank']}")
        if "cross_encoder_score" in t:
            print(f"Cross-encoder: {t['cross_encoder_score']:.4f}")
        print(f"URL:           {t['url']}")


if __name__ == "__main__":
    try:
        query = input("\nEnter patient profile: ")
        results = search(query)
        print(f"\nCandidate pool size: {len(results)}")
        print_results(results)
    finally:
        conn.close()