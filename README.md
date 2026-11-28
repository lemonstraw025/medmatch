# MedMatch

MedMatch helps a patient find clinical trials that may match their situation. An
intake form drives a hybrid search, hard eligibility filters, and a per-trial
eligibility check with follow-up questions — plus an optional agent that asks the
single most useful question to narrow the list.

> **This is not medical advice. Discuss these trials with your doctor.**
> MedMatch stores no personal data beyond the current session (no name/email/phone).

## How it works

The **code drives the workflow; the LLM only does language tasks** (reading
messages, judging criteria, phrasing questions). Structured facts from the form
(age, sex, condition, country, travel, who-it's-for) are never inferred by the LLM.

```mermaid
flowchart TD
    A[Intake form] -->|POST /session| B[Retrieval]
    subgraph Retrieval
        B --> B1[Build 2-4 short queries]
        B1 --> B2["Hybrid search()<br/>MedCPT semantic + BM25<br/>→ pool → cross-encoder rerank"]
        B2 --> B3[Hard SQL filters:<br/>recruiting, age, sex]
        B3 --> B4[Location split:<br/>in-country vs other]
    end
    B4 --> R[(Ranked trials)]
    R --> C{User action}
    C -->|Check eligibility| D[matching.py<br/>1 LLM call/trial, per-criterion]
    C -->|Narrow down| E[agent.py<br/>pick highest info-gain attribute]
    C -->|Add details / chat| F[profile.py<br/>LLM extracts free-text facts]
    D --> G[scoring.py<br/>likely / possible / not eligible]
    E --> G
    F --> G
    G --> R

    subgraph Data["Postgres (Neon)"]
        T[(trials + embedding)]
        S[(trial_sites)]
        CR[(trial_criteria)]
    end
    B2 -.-> T
    B3 -.-> T
    B4 -.-> S
    D -.-> CR
```

- **llm.py** — one entry point `call_llm_json(system, user, schema, task)`:
  OpenAI SDK → any OpenAI-compatible endpoint (Gemini by default), `temperature=0`,
  Pydantic-validated with one retry, cached on disk (SQLite) by `(model, prompt hash)`,
  tokens + latency logged, per-task model override.
- **Data prep** (`migrations`, `ages`, `sites`, `criteria`) — numeric age columns,
  a `trial_sites` table, and a lazily-parsed `trial_criteria` table.
- **search_engine.py** — the hybrid retrieval, refactored to load models lazily.
- **retrieval / matching / scoring / agent** — the pipeline above.
- **api/** — FastAPI; **frontend/** — Next.js (App Router + TypeScript + Tailwind).

## Prerequisites

- [uv](https://docs.astral.sh/uv/) (Python 3.12), Node 20+, and a Neon (or other
  Postgres+pgvector) database already loaded with trials + embeddings.
- A Gemini API key (free tier works) or any OpenAI-compatible endpoint.

## Setup

```bash
cp .env.example .env            # fill in DATABASE_URL and LLM_API_KEY
cp frontend/.env.local.example frontend/.env.local
```

`.env` must set `DATABASE_URL`, `LLM_API_KEY`, and `LLM_MODEL` (default
`gemini-flash-lite-latest` — the lite models are fast; full flash/pro models are
slow reasoning models on the free tier).

## Data prep (one-time)

```bash
uv run python -m medmatch.migrations     # add tables/columns (additive, safe)
uv run python -m medmatch.ages           # fill numeric age columns
uv run python -m medmatch.sites          # build trial_sites from locations
uv run python -m medmatch.criteria --limit 200   # optional: warm criteria cache
```

Criteria are also parsed **lazily** the first time a trial is checked, so the
batch step is optional.

## Run everything

**One command (Docker):**

```bash
docker compose up --build
```

Then open <http://localhost:3000>. (First backend start downloads the MedCPT
models into `./.hf_cache`; CPU inference in the container is slower than native.)

**Or run the two processes directly (faster on a Mac with MPS):**

```bash
HF_HUB_OFFLINE=1 uv run uvicorn medmatch.api.app:app --port 8000
```
```bash
cd frontend && npm run dev
```

`HF_HUB_OFFLINE=1` is recommended once the MedCPT models are cached: without it,
`transformers` makes rate-limited network calls to the Hugging Face Hub on every
startup to re-validate the cache, which can hang model loading for minutes. Drop
it the very first time so the models can download.

The first `/session` request loads the three MedCPT models (~30–50s); after that,
searches take a handful of seconds.

## Tests

```bash
uv run pytest -q
```

Covers the age parser, profile update rules (corrections, "not sure", form
fields never changed by the LLM), scoring rules, question selection, and API
smoke tests with the LLM/search mocked.

## Evaluation (TREC Clinical Trials)

The retrieval models are benchmarked on the **TREC Clinical Trials track** (2021
+ 2022). Because MedMatch's corpus is recruiting-only and overlaps the official
judgment pools by just ~2–3%, this is a **pooled re-ranking** evaluation (the
standard way rerankers are measured): for each topic we rank its officially-judged
trials and score the ranking with `trec_eval`. Pool coverage is ~100% of judged
pairs. Metrics are averaged over topics.

**NDCG@10 (↑ better):**

| Method | TREC 2021 (75 topics) | TREC 2022 (50 topics) |
|---|---|---|
| BM25 (lexical baseline) | 0.283 | 0.226 |
| MedCPT bi-encoder | 0.420 | 0.280 |
| **MedCPT cross-encoder** (the app's reranker) | **0.579** | **0.592** |

The cross-encoder roughly **doubles** BM25's NDCG@10 and lifts mean reciprocal
rank to 0.92 / 0.86 — i.e. the first eligible trial is usually ranked first or
second. Full tables (NDCG@5, P@10, MRR) and the reproduce steps are in
[`eval/README.md`](eval/README.md).

```bash
uv run python -m medmatch.trec.fetch_trials   # one-time: fetch judged trials
uv run python -m medmatch.trec.evaluate       # run the benchmark
```

## API

- `POST /session` — intake form → session + filtered results
- `POST /trials/{nct_id}/check` — criteria statuses + optional question
- `POST /answer` — record a button answer → updated results
- `POST /narrow-down` — next narrowing question, or final results
- `POST /chat` — free-text facts → profile update → results
- `GET /trials/{nct_id}` — full details + sites

Export the OpenAPI schema with `uv run python -m medmatch.api.export_openapi`.
