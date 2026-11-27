"""Pydantic request/response models for the API.

These are the contract the frontend codes against. They're deliberately explicit
so the exported OpenAPI schema (see export_openapi.py) fully documents the app.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel

from ..profile import PatientProfile

DISCLAIMER = "This is not medical advice. Discuss these trials with your doctor."


# --- shared ---

class SiteInfo(BaseModel):
    facility: str | None = None
    city: str | None = None
    state: str | None = None
    country: str | None = None
    site_status: str | None = None


class CriterionItem(BaseModel):
    criterion_id: int
    type: str
    text: str
    attribute: str | None = None
    status: str
    evidence: str = ""


class TrialItem(BaseModel):
    nct_id: str
    title: str
    phase: str = ""
    conditions: list[str] = []
    url: str = ""
    in_country_site: SiteInfo | None = None
    checked: bool = False
    label: str = "unchecked"          # unchecked | likely_match | possible_match | not_eligible
    score: float = 0.0
    n_unknown: int | None = None
    criteria: list[CriterionItem] | None = None


class QuestionModel(BaseModel):
    attribute: str
    question: str
    options: list[str]


# --- POST /session ---

class IntakeForm(BaseModel):
    condition: str
    age: int
    sex: Literal["MALE", "FEMALE"]
    country: str
    willing_to_travel: bool = False
    for_whom: Literal["me", "someone_else"] = "me"
    extra: str | None = None          # "anything else?" free text


class SessionResponse(BaseModel):
    session_id: str
    profile: PatientProfile
    queries: list[str]
    trials: list[TrialItem]
    other_country_trials: list[TrialItem]
    disclaimer: str = DISCLAIMER


# --- POST /trials/{nct_id}/check ---

class CheckRequest(BaseModel):
    session_id: str


class CheckResponse(BaseModel):
    nct_id: str
    criteria: list[CriterionItem]
    question: QuestionModel | None = None
    trials: list[TrialItem]


# --- POST /answer ---

class AnswerRequest(BaseModel):
    session_id: str
    attribute: str
    answer: str


class ProfileResultsResponse(BaseModel):
    profile: PatientProfile
    trials: list[TrialItem]
    other_country_trials: list[TrialItem]


# --- POST /narrow-down ---

class NarrowRequest(BaseModel):
    session_id: str
    done: bool = False                # client sets true to stop and get results


class NarrowResponse(BaseModel):
    done: bool
    question: QuestionModel | None = None
    trials: list[TrialItem]


# --- POST /chat ---

class ChatRequest(BaseModel):
    session_id: str
    message: str


# --- GET /trials/{nct_id} ---

class TrialDetail(BaseModel):
    nct_id: str
    title: str
    official_title: str | None = None
    status: str | None = None
    conditions: list[str] = []
    phases: list[str] = []
    interventions: list = []
    summary: str | None = None
    detailed_description: str | None = None
    eligibility_criteria: str | None = None
    url: str | None = None
    sites: list[SiteInfo] = []
