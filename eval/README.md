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

See [`results/metrics.md`](results/metrics.md) (and `results/metrics.json`).
