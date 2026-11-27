"""Question selection (information-gain style) on a hand-made example."""

import os

os.environ.setdefault("DATABASE_URL", "postgresql://x/y")
os.environ.setdefault("LLM_API_KEY", "test-key")

from medmatch.agent import _choose_attribute  # noqa: E402
from medmatch.profile import PatientProfile  # noqa: E402
from medmatch.session import Session  # noqa: E402


def make_session() -> Session:
    p = PatientProfile(condition="x", age=50, sex="FEMALE", country="US")
    s = Session(id="t", profile=p)
    s.trials = [
        {"nct_id": "A", "title": "A", "conditions": [], "reranker_score": 5.0},
        {"nct_id": "B", "title": "B", "conditions": [], "reranker_score": 4.0},
    ]
    s.criteria_cache = {
        "A": [
            {"criterion_id": 0, "type": "inclusion", "text": "HER2+", "attribute": "biomarker.her2"},
            {"criterion_id": 1, "type": "inclusion", "text": "no brain mets", "attribute": "brain_metastases"},
        ],
        "B": [
            {"criterion_id": 0, "type": "inclusion", "text": "HER2+", "attribute": "biomarker.her2"},
        ],
    }
    s.match_cache = {
        "A": {0: {"status": "unknown", "evidence": ""}, 1: {"status": "unknown", "evidence": ""}},
        "B": {0: {"status": "unknown", "evidence": ""}},
    }
    return s


def test_prefers_attribute_covering_most_highly_ranked_trials():
    s = make_session()
    crit = _choose_attribute(s)
    # her2 touches A (rank0, w=1.0) + B (rank1, w=0.5) = 1.5
    # brain_metastases touches A only = 1.0
    assert crit["attribute"] == "biomarker.her2"


def test_skips_already_asked_attributes():
    s = make_session()
    s.asked_attributes.add("biomarker.her2")
    crit = _choose_attribute(s)
    assert crit["attribute"] == "brain_metastases"


def test_returns_none_when_nothing_left():
    s = make_session()
    s.asked_attributes.update({"biomarker.her2", "brain_metastases"})
    assert _choose_attribute(s) is None
