"""Pooled re-ranking evaluation on the TREC Clinical Trials track.

Our live corpus is recruiting-only, so it overlaps the official TREC 2021/2022
judgment pools by just ~2-3%. Evaluating end-to-end retrieval against those
qrels would therefore be meaningless. Instead we run the standard
*pool re-ranking* evaluation used for rerankers: for each topic we take its
officially-judged trials, rank them with each method, and score the ranking
against the qrels with trec_eval (via pytrec_eval).

Three methods are compared, all using the exact models the app ships with:
  - bm25        : lexical baseline (BM25 over the topic's pool)
  - biencoder   : MedCPT Query-Encoder (topic) vs Article-Encoder (trial)
  - crossencoder: MedCPT Cross-Encoder (the app's re-ranker)

Metrics: NDCG@10 / NDCG@5 (graded), P@10 and reciprocal rank (binary, rel>=1),
matching how the TREC CT track reported results.

Run:  uv run python -m medmatch.trec.evaluate
Output: eval/runs/*.run (TREC run files) and eval/results/metrics.json/.md
"""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path

import bm25s
import numpy as np
import pytrec_eval
import torch
from transformers import AutoModel, AutoModelForSequenceClassification, AutoTokenizer

from ..config import REPO_ROOT
from .data import load_qrels, load_topics, load_trials

YEARS = ["2021", "2022"]
METHODS = ["bm25", "biencoder", "crossencoder"]
MEASURES = {"ndcg_cut.5,10", "P.10", "recip_rank"}

QUERY_MODEL = "ncbi/MedCPT-Query-Encoder"
ARTICLE_MODEL = "ncbi/MedCPT-Article-Encoder"
CROSS_MODEL = "ncbi/MedCPT-Cross-Encoder"
QUERY_MAX = 64          # matches the deployed query encoder
ARTICLE_MAX = 512
CROSS_MAX = 512
BATCH = 32

RUNS_DIR = REPO_ROOT / "eval" / "runs"
RESULTS_DIR = REPO_ROOT / "eval" / "results"


def _device() -> str:
    if torch.cuda.is_available():
        return "cuda"
    if torch.backends.mps.is_available():
        return "mps"
    return "cpu"


def _log(msg: str) -> None:
    print(f"[{time.strftime('%H:%M:%S')}] {msg}", flush=True)


def _trial_text(t: dict) -> str:
    return (
        f"Title: {t['title']}\n"
        f"Conditions: {t['conditions']}\n"
        f"Interventions: {t['interventions']}\n"
        f"Eligibility criteria: {t['eligibility']}\n"
        f"Summary: {t['summary']}"
    )


class Models:
    def __init__(self) -> None:
        self.device = _device()
        _log(f"device: {self.device}")
        _log("loading MedCPT Query-Encoder...")
        self.q_tok = AutoTokenizer.from_pretrained(QUERY_MODEL)
        self.q_model = AutoModel.from_pretrained(QUERY_MODEL).to(self.device).eval()
        _log("loading MedCPT Article-Encoder...")
        self.a_tok = AutoTokenizer.from_pretrained(ARTICLE_MODEL)
        self.a_model = AutoModel.from_pretrained(ARTICLE_MODEL).to(self.device).eval()
        _log("loading MedCPT Cross-Encoder...")
        self.c_tok = AutoTokenizer.from_pretrained(CROSS_MODEL)
        self.c_model = (
            AutoModelForSequenceClassification.from_pretrained(CROSS_MODEL)
            .to(self.device).eval()
        )
        _log("models ready.")

    @torch.no_grad()
    def embed_query(self, text: str) -> np.ndarray:
        inp = self.q_tok(text, truncation=True, padding=True,
                         max_length=QUERY_MAX, return_tensors="pt").to(self.device)
        emb = self.q_model(**inp).last_hidden_state[:, 0, :]
        emb = torch.nn.functional.normalize(emb, p=2, dim=1)
        return emb[0].cpu().numpy()

    @torch.no_grad()
    def embed_articles(self, texts: list[str]) -> np.ndarray:
        out = []
        for i in range(0, len(texts), BATCH):
            batch = texts[i:i + BATCH]
            inp = self.a_tok(batch, truncation=True, padding=True,
                             max_length=ARTICLE_MAX, return_tensors="pt").to(self.device)
            emb = self.a_model(**inp).last_hidden_state[:, 0, :]
            emb = torch.nn.functional.normalize(emb, p=2, dim=1)
            out.append(emb.cpu().numpy())
        return np.vstack(out) if out else np.zeros((0, 768))

    @torch.no_grad()
    def cross_scores(self, query: str, docs: list[str]) -> list[float]:
        scores: list[float] = []
        for i in range(0, len(docs), BATCH):
            batch = docs[i:i + BATCH]
            inp = self.c_tok([query] * len(batch), batch, truncation="longest_first",
                             padding=True, max_length=CROSS_MAX, return_tensors="pt").to(self.device)
            logits = self.c_model(**inp).logits.squeeze(-1).cpu().tolist()
            if isinstance(logits, float):
                logits = [logits]
            scores.extend(float(x) for x in logits)
        return scores


def _bm25_scores(query: str, docs: list[str]) -> list[float]:
    corpus_tokens = bm25s.tokenize(docs, show_progress=False)
    retriever = bm25s.BM25()
    retriever.index(corpus_tokens, show_progress=False)
    q_tokens = bm25s.tokenize([query], show_progress=False)
    # retrieve all docs so every pool member gets a score
    idx, scores = retriever.retrieve(q_tokens, k=len(docs), show_progress=False)
    out = [0.0] * len(docs)
    for rank in range(idx.shape[1]):
        out[int(idx[0][rank])] = float(scores[0][rank])
    return out


def _write_run(path: Path, run: dict[str, dict[str, float]], tag: str) -> None:
    with path.open("w") as f:
        for topic, scores in run.items():
            ranked = sorted(scores.items(), key=lambda kv: kv[1], reverse=True)
            for rank, (nct, score) in enumerate(ranked, start=1):
                f.write(f"{topic} Q0 {nct} {rank} {score:.6f} {tag}\n")


def evaluate_year(models: Models, year: str, trials: dict[str, dict]) -> dict:
    topics = load_topics(year)
    qrels = load_qrels(year)
    _log(f"=== TREC {year}: {len(topics)} topics ===")

    runs: dict[str, dict[str, dict[str, float]]] = {m: {} for m in METHODS}
    covered_pairs = 0
    total_pairs = 0

    for ti, (topic_id, topic_text) in enumerate(sorted(topics.items(), key=lambda kv: int(kv[0])), 1):
        judged = qrels.get(topic_id, {})
        total_pairs += len(judged)
        pool = [n for n in judged if n in trials]
        covered_pairs += len(pool)
        if not pool:
            continue
        docs = [_trial_text(trials[n]) for n in pool]

        # bm25
        bm = _bm25_scores(topic_text, docs)
        runs["bm25"][topic_id] = {n: s for n, s in zip(pool, bm)}

        # biencoder (cosine of normalized embeddings)
        q = models.embed_query(topic_text)
        a = models.embed_articles(docs)
        sims = (a @ q).tolist()
        runs["biencoder"][topic_id] = {n: s for n, s in zip(pool, sims)}

        # crossencoder
        cs = models.cross_scores(topic_text, docs)
        runs["crossencoder"][topic_id] = {n: s for n, s in zip(pool, cs)}

        if ti % 10 == 0 or ti == len(topics):
            _log(f"  {year}: topic {ti}/{len(topics)} (pool {len(pool)})")

    RUNS_DIR.mkdir(parents=True, exist_ok=True)
    for m in METHODS:
        _write_run(RUNS_DIR / f"{year}_{m}.run", runs[m], m)

    # score every run with trec_eval. NOTE: a RelevanceEvaluator with a
    # multi-cutoff measure (ndcg_cut.5,10) is single-use — reusing it across
    # methods drops the extra cutoffs on later calls — so build a fresh one
    # per method.
    results = {"year": year, "topics": len(topics),
               "pool_coverage": round(covered_pairs / max(total_pairs, 1), 4),
               "judged_pairs": total_pairs, "scored_pairs": covered_pairs,
               "methods": {}}
    for m in METHODS:
        evaluator = pytrec_eval.RelevanceEvaluator(qrels, MEASURES)
        per_topic = evaluator.evaluate(runs[m])
        agg: dict[str, float] = {}
        for metrics in per_topic.values():
            for k, v in metrics.items():
                agg[k] = agg.get(k, 0.0) + v
        n = max(len(per_topic), 1)
        results["methods"][m] = {k: round(v / n, 4) for k, v in agg.items()}
    return results


def main() -> None:
    _log("loading cached judged trials...")
    trials = load_trials()
    _log(f"{len(trials)} judged trials cached")
    models = Models()

    all_results = [evaluate_year(models, y, trials) for y in YEARS]

    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    (RESULTS_DIR / "metrics.json").write_text(json.dumps(all_results, indent=2))
    _write_markdown(all_results)
    _log(f"wrote {RESULTS_DIR/'metrics.json'} and metrics.md")
    _print_table(all_results)


METRIC_LABELS = [("ndcg_cut_10", "NDCG@10"), ("ndcg_cut_5", "NDCG@5"),
                 ("P_10", "P@10"), ("recip_rank", "MRR")]


def _table_lines(results: list[dict]) -> list[str]:
    lines = []
    for r in results:
        lines.append("")
        lines.append(f"### TREC {r['year']} — {r['topics']} topics "
                     f"(pool coverage {r['pool_coverage']*100:.1f}% of judged pairs)")
        header = "| Method | " + " | ".join(lbl for _, lbl in METRIC_LABELS) + " |"
        sep = "|" + "---|" * (len(METRIC_LABELS) + 1)
        lines.append(header)
        lines.append(sep)
        names = {"bm25": "BM25 (lexical)", "biencoder": "MedCPT bi-encoder",
                 "crossencoder": "MedCPT cross-encoder"}
        for m in METHODS:
            vals = results and r["methods"][m]
            row = f"| {names[m]} | " + " | ".join(
                f"{vals.get(key,0):.4f}" for key, _ in METRIC_LABELS) + " |"
            lines.append(row)
    return lines


def _write_markdown(results: list[dict]) -> None:
    lines = ["# TREC Clinical Trials — pooled re-ranking results", ""]
    lines += _table_lines(results)
    (RESULTS_DIR / "metrics.md").write_text("\n".join(lines) + "\n")


def _print_table(results: list[dict]) -> None:
    print("\n".join(_table_lines(results)))


if __name__ == "__main__":
    main()
