# TREC Clinical Trials evaluation

This directory holds a reproducible evaluation of MedMatch's retrieval models
against the **TREC Clinical Trials track** (2021 and 2022), the standard IR
benchmark for patient-to-trial matching.

## Why this is a *pooled re-ranking* evaluation (and not full-corpus)

The TREC Clinical Trials track judged a **frozen April-2021 snapshot** of
ClinicalTrials.gov (all statuses). MedMatch's own corpus is downloaded live and
intentionally holds **only currently-recruiting** trials. The two barely
overlap:

| | TREC 2021 | TREC 2022 |
|---|---|---|
| Judged trials present in MedMatch's live corpus | 721 / 26,162 (2.8%) | 582 / 26,585 (2.2%) |

Running end-to-end retrieval over MedMatch's corpus against these qrels would be
meaningless — ~97% of the judged trials simply aren't in it.

So we use the evaluation that *is* valid for this setup and is standard for
rerankers: **pool re-ranking**. For each topic we fetch its officially-judged
trials from ClinicalTrials.gov, rank that pool with each method, and score the
ranking against the official qrels with `trec_eval` (via `pytrec_eval`). This
measures ranking quality on human-judged relevance, which is exactly what the
cross-encoder in the live app does.

## Methods compared

All three use the exact models the app ships with (`src/medmatch/search_engine.py`):

- **BM25 (lexical)** — `bm25s` over the topic's pool. Baseline.
- **MedCPT bi-encoder** — MedCPT Query-Encoder (topic, truncated to 64 tokens as
  in the live system) vs MedCPT Article-Encoder (trial), cosine similarity.
- **MedCPT cross-encoder** — the app's re-ranker: joint encoding of (topic, trial).

## Metrics

Reported per track year, averaged over topics, computed by `pytrec_eval`:

- **NDCG@10 / NDCG@5** — graded (grades 0=not relevant, 1=excluded, 2=eligible).
- **P@10** and **MRR** — binary (relevant = grade ≥ 1), as the TREC CT track reported.

Topics are long patient narratives; the cross-encoder sees the full topic
(`truncation="longest_first"`), while the bi-encoder truncates the query to 64
tokens to match the deployed query encoder.

## Reproduce

```bash
# 1. fetch the judged trials' text (~49k trials, ~78 MB, one-time, cached)
uv run python -m medmatch.trec.fetch_trials

# 2. run the evaluation (loads the three MedCPT models; writes runs + results)
uv run python -m medmatch.trec.evaluate
```

Data (`topics*.xml`, `qrels*.txt`) is from NIST
(<https://trec.nist.gov/data/trials.html>). The fetched trial text and the TREC
run files are git-ignored (regenerable); the results tables below are committed.

## Results

Averaged over topics; pool coverage ~100% of judged pairs.

### TREC 2021 — 75 topics

| Method | NDCG@10 | NDCG@5 | P@10 | MRR |
|---|---|---|---|---|
| BM25 (lexical) | 0.2829 | 0.2814 | 0.4013 | 0.5787 |
| MedCPT bi-encoder | 0.4199 | 0.4361 | 0.5813 | 0.7088 |
| **MedCPT cross-encoder** | **0.5794** | **0.5850** | **0.7853** | **0.9156** |

### TREC 2022 — 50 topics

| Method | NDCG@10 | NDCG@5 | P@10 | MRR |
|---|---|---|---|---|
| BM25 (lexical) | 0.2263 | 0.2219 | 0.2780 | 0.4628 |
| MedCPT bi-encoder | 0.2802 | 0.2794 | 0.3660 | 0.5055 |
| **MedCPT cross-encoder** | **0.5924** | **0.6245** | **0.6840** | **0.8554** |

**Takeaway:** the cross-encoder reranker roughly doubles BM25's NDCG@10 and the
bi-encoder's P@10, with MRR ~0.86–0.92 — the first eligible trial is typically
ranked first or second. This quantifies what the cross-encoder buys over the
cheaper BM25/bi-encoder stages (useful when deciding what to run on a
resource-constrained deployment).

Regenerate these tables from the committed inputs with
`uv run python -m medmatch.trec.evaluate`; raw numbers are in
[`results/metrics.md`](results/metrics.md) and `results/metrics.json`.
