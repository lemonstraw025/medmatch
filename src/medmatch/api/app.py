"""FastAPI application wiring the whole pipeline together.

Endpoints:
  POST /session               intake form -> session + filtered results
  POST /trials/{nct_id}/check check one trial -> criteria + maybe a question
  POST /answer                record a button answer -> updated results
  POST /narrow-down           next narrowing question, or final results
  POST /chat                  free-text facts -> profile update -> results
  GET  /trials/{nct_id}       full trial details + sites
  GET  /health                liveness

The heavy, blocking work (torch retrieval, sync DB) is pushed to a threadpool
with asyncio.to_thread so it never blocks the event loop.
"""

from __future__ import annotations

import asyncio
import logging

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("medmatch.api")

from .. import agent
from ..agent import check_eligibility, narrow_down
from ..db import connect
from ..profile import PatientProfile, update_profile
from ..retrieval import search_profile
from ..session import store
from .models import (
    AnswerRequest,
    CheckRequest,
    CheckResponse,
    ChatRequest,
    CriterionItem,
    IntakeForm,
    NarrowRequest,
    NarrowResponse,
    ProfileResultsResponse,
    QuestionModel,
    SessionResponse,
    SiteInfo,
    TrialDetail,
    TrialItem,
)

app = FastAPI(title="MedMatch API", version="0.1.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:3000",
        "http://127.0.0.1:3000",
    ],
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.exception_handler(Exception)
async def unhandled_exception_handler(request: Request, exc: Exception):
    """Log the real traceback server-side and return a friendly message instead
    of a raw 500, so a transient blip (DB/LLM) becomes a 'try again', not a crash."""
    log.exception("Unhandled error on %s %s", request.method, request.url.path)
    return JSONResponse(
        status_code=503,
        content={"detail": "The server hit a temporary problem. Please try again."},
    )


# ----------------------------------------------------------------------
# helpers
# ----------------------------------------------------------------------

def _require(session_id: str):
    session = store.get(session_id)
    if session is None:
        raise HTTPException(status_code=404, detail="unknown session_id")
    return session


def _items(dicts: list[dict]) -> list[TrialItem]:
    return [TrialItem.model_validate(d) for d in dicts]


# ----------------------------------------------------------------------
# endpoints
# ----------------------------------------------------------------------

@app.on_event("startup")
async def _warm_models() -> None:
    """Load the MedCPT models BEFORE the server starts accepting requests.

    Model loading can take 1-2 minutes; if that happened lazily inside the first
    request, the frontend's proxy would time out and show a 500. Doing it here
    (awaited, single-threaded) means startup finishes only once models are ready,
    so every request is fast. The server simply takes a bit to come up.
    """
    from ..search_engine import warmup
    log.info("warming up MedCPT models (first start can take 1-2 min)...")
    try:
        await asyncio.to_thread(warmup)
        log.info("models ready; accepting requests")
    except Exception:
        log.warning("model warmup failed; will load lazily on first search", exc_info=True)


@app.get("/health")
async def health():
    return {"status": "ok"}


@app.post("/session", response_model=SessionResponse)
async def create_session(form: IntakeForm):
    profile = PatientProfile(
        condition=form.condition,
        age=form.age,
        sex=form.sex,
        country=form.country,
        willing_to_travel=form.willing_to_travel,
        for_whom=form.for_whom,
    )
    if form.extra:
        await asyncio.to_thread(update_profile, profile, form.extra)

    result = await asyncio.to_thread(search_profile, profile)

    session = store.create(profile)
    session.trials = result["trials"]
    session.other_country = result["other_country_trials"]
    session.queries = result["queries"]
    store.save(session)

    return SessionResponse(
        session_id=session.id,
        profile=profile,
        queries=session.queries,
        trials=_items(session.ranked_items()),
        other_country_trials=_items(session.other_country_items()),
    )


@app.post("/trials/{nct_id}/check", response_model=CheckResponse)
async def check(nct_id: str, req: CheckRequest):
    session = _require(req.session_id)
    out = await check_eligibility(session, nct_id)
    store.save(session)
    question = QuestionModel(**out["question"]) if out["question"] else None
    return CheckResponse(
        nct_id=nct_id,
        criteria=[CriterionItem(**c) for c in out["criteria"]],
        question=question,
        trials=_items(session.ranked_items()),
    )


@app.post("/answer", response_model=ProfileResultsResponse)
async def answer(req: AnswerRequest):
    session = _require(req.session_id)
    await agent.answer(session, req.attribute, req.answer)
    store.save(session)
    return ProfileResultsResponse(
        profile=session.profile,
        trials=_items(session.ranked_items()),
        other_country_trials=_items(session.other_country_items()),
    )


@app.post("/narrow-down", response_model=NarrowResponse)
async def narrow(req: NarrowRequest):
    session = _require(req.session_id)
    if req.done:
        return NarrowResponse(done=True, question=None, trials=_items(session.ranked_items()))
    out = await narrow_down(session)
    store.save(session)
    question = QuestionModel(**out["question"]) if out["question"] else None
    return NarrowResponse(done=out["done"], question=question, trials=_items(session.ranked_items()))


@app.post("/chat", response_model=ProfileResultsResponse)
async def chat(req: ChatRequest):
    session = _require(req.session_id)
    await asyncio.to_thread(update_profile, session.profile, req.message)
    await agent.rematch_checked(session)
    store.save(session)
    return ProfileResultsResponse(
        profile=session.profile,
        trials=_items(session.ranked_items()),
        other_country_trials=_items(session.other_country_items()),
    )


@app.get("/trials/{nct_id}", response_model=TrialDetail)
async def trial_detail(nct_id: str):
    detail = await asyncio.to_thread(_load_detail, nct_id)
    if detail is None:
        raise HTTPException(status_code=404, detail="unknown trial")
    return detail


def _load_detail(nct_id: str) -> TrialDetail | None:
    conn = connect()
    try:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT nct_id, title, official_title, status, conditions, phases, "
                "interventions, brief_summary, detailed_description, "
                "eligibility_criteria, url FROM trials WHERE nct_id = %s",
                (nct_id,),
            )
            row = cur.fetchone()
            if row is None:
                return None
            cur.execute(
                "SELECT facility, city, state, country, site_status FROM trial_sites "
                "WHERE nct_id = %s ORDER BY (site_status = 'RECRUITING') DESC, country",
                (nct_id,),
            )
            sites = [
                SiteInfo(facility=f, city=c, state=s, country=co, site_status=st)
                for f, c, s, co, st in cur.fetchall()
            ]
    finally:
        conn.close()

    (nid, title, official, status, conditions, phases, interventions,
     summary, desc, elig, url) = row
    return TrialDetail(
        nct_id=nid, title=title or "", official_title=official, status=status,
        conditions=conditions or [], phases=phases or [], interventions=interventions or [],
        summary=summary, detailed_description=desc, eligibility_criteria=elig, url=url,
        sites=sites,
    )
