"""Per-session state: the one shared PatientProfile plus all the caches.

Everything a conversation accumulates lives on the Session: the profile, the
retrieved candidate trials, the per-trial match caches, which attributes we've
already asked about, and the narrow-down bookkeeping. Answers given anywhere
(eligibility check or narrow-down) update this same object, so nothing is asked
twice.

The store is behind a tiny interface (SessionStore) so the in-memory version
here can be swapped for Redis later without touching the rest of the app.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field

from .profile import PatientProfile
from .scoring import score_trial


@dataclass
class Session:
    id: str
    profile: PatientProfile

    # retrieval output
    trials: list[dict] = field(default_factory=list)            # in-country working set
    other_country: list[dict] = field(default_factory=list)
    queries: list[str] = field(default_factory=list)

    # caches
    criteria_cache: dict[str, list[dict]] = field(default_factory=dict)        # nct_id -> criteria defs
    match_cache: dict[str, dict[int, dict]] = field(default_factory=dict)      # nct_id -> {crit_id -> {status,evidence,basis}}

    # agent bookkeeping
    asked_attributes: set[str] = field(default_factory=set)
    narrow_questions_asked: int = 0
    last_top5: list[str] = field(default_factory=list)

    # ------------------------------------------------------------------
    def is_checked(self, nct_id: str) -> bool:
        return nct_id in self.match_cache and nct_id in self.criteria_cache

    def score_for(self, trial: dict):
        """ScoreResult for a checked trial, else None."""
        nct = trial["nct_id"]
        if not self.is_checked(nct):
            return None
        criteria = self.criteria_cache[nct]
        cache = self.match_cache[nct]
        statuses = [
            {"type": c["type"], "status": cache.get(c["criterion_id"], {}).get("status", "unknown")}
            for c in criteria
        ]
        return score_trial(trial.get("reranker_score", 0.0), statuses)

    def item(self, trial: dict) -> dict:
        """Build the API/UI representation of a trial (checked or not)."""
        nct = trial["nct_id"]
        conditions = trial.get("conditions")
        if not isinstance(conditions, list):
            conditions = [conditions] if conditions else []

        out = {
            "nct_id": nct,
            "title": trial.get("title", ""),
            "phase": trial.get("phase", ""),
            "conditions": conditions,
            "url": trial.get("url", ""),
            "in_country_site": trial.get("in_country_site"),
            "checked": False,
            "label": "unchecked",
            "score": trial.get("reranker_score", 0.0),
            "n_unknown": None,
            "criteria": None,
        }

        if self.is_checked(nct):
            criteria = self.criteria_cache[nct]
            cache = self.match_cache[nct]
            results = []
            for c in criteria:
                entry = cache.get(c["criterion_id"], {"status": "unknown", "evidence": ""})
                results.append({
                    "criterion_id": c["criterion_id"],
                    "type": c["type"],
                    "text": c["text"],
                    "attribute": c.get("attribute"),
                    "status": entry["status"],
                    "evidence": entry.get("evidence", ""),
                })
            sr = self.score_for(trial)
            out.update(
                checked=True,
                label=sr.label,
                score=sr.score,
                n_unknown=sr.n_unknown,
                criteria=results,
            )
        return out

    def ranked_items(self) -> list[dict]:
        """In-country trials for the UI: drop not_eligible, best score first."""
        items = []
        for t in self.trials:
            it = self.item(t)
            if it["label"] == "not_eligible":
                continue
            items.append(it)
        items.sort(key=lambda it: it["score"], reverse=True)
        return items

    def other_country_items(self) -> list[dict]:
        return [self.item(t) for t in self.other_country]

    def top_eligible(self, n: int) -> list[dict]:
        """Top n in-country trials that aren't ruled out (for narrow-down)."""
        return self.ranked_items()[:n]


# ======================================================================
# Store interface + in-memory implementation
# ======================================================================

class SessionStore:
    def create(self, profile: PatientProfile) -> Session:
        raise NotImplementedError

    def get(self, session_id: str) -> Session | None:
        raise NotImplementedError

    def save(self, session: Session) -> None:
        raise NotImplementedError


class InMemorySessionStore(SessionStore):
    def __init__(self) -> None:
        self._sessions: dict[str, Session] = {}

    def create(self, profile: PatientProfile) -> Session:
        sid = uuid.uuid4().hex
        session = Session(id=sid, profile=profile)
        self._sessions[sid] = session
        return session

    def get(self, session_id: str) -> Session | None:
        return self._sessions.get(session_id)

    def save(self, session: Session) -> None:
        self._sessions[session.id] = session


# Default store used by the API. Swap for a Redis-backed one later.
store: SessionStore = InMemorySessionStore()
