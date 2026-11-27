"""API smoke tests with the heavy pieces (search + agent) mocked."""

import os

os.environ.setdefault("DATABASE_URL", "postgresql://x/y")
os.environ.setdefault("LLM_API_KEY", "test-key")

from fastapi.testclient import TestClient  # noqa: E402

from medmatch.api import app as appmod  # noqa: E402

client = TestClient(appmod.app)


FAKE_TRIAL = {
    "nct_id": "NCT0001",
    "title": "A trial",
    "conditions": ["breast cancer"],
    "url": "https://clinicaltrials.gov/study/NCT0001",
    "phase": "Phase 2",
    "reranker_score": 3.2,
    "in_country_site": {"facility": "Clinic", "city": "NYC", "state": "NY", "country": "United States"},
}


def _fake_search(profile, **kwargs):
    return {"queries": ["breast cancer"], "trials": [dict(FAKE_TRIAL)], "other_country_trials": []}


def test_health():
    assert client.get("/health").json() == {"status": "ok"}


def test_create_session_returns_filtered_results(monkeypatch):
    monkeypatch.setattr(appmod, "search_profile", _fake_search)
    resp = client.post("/session", json={
        "condition": "breast cancer", "age": 50, "sex": "FEMALE",
        "country": "United States", "willing_to_travel": False, "for_whom": "me",
    })
    assert resp.status_code == 200
    body = resp.json()
    assert body["session_id"]
    assert body["disclaimer"].startswith("This is not medical advice")
    assert len(body["trials"]) == 1
    assert body["trials"][0]["nct_id"] == "NCT0001"
    assert body["trials"][0]["label"] == "unchecked"


def test_check_trial_returns_criteria_and_question(monkeypatch):
    monkeypatch.setattr(appmod, "search_profile", _fake_search)
    sid = client.post("/session", json={
        "condition": "breast cancer", "age": 50, "sex": "FEMALE", "country": "United States",
    }).json()["session_id"]

    async def fake_check(session, nct_id):
        return {
            "nct_id": nct_id,
            "criteria": [{
                "criterion_id": 0, "type": "inclusion", "text": "HER2+",
                "attribute": "biomarker.her2", "status": "unknown", "evidence": "not stated",
            }],
            "question": {"attribute": "biomarker.her2", "question": "Is your tumor HER2 positive?",
                         "options": ["Yes", "No", "Not sure"]},
        }

    monkeypatch.setattr(appmod, "check_eligibility", fake_check)
    resp = client.post("/trials/NCT0001/check", json={"session_id": sid})
    assert resp.status_code == 200
    body = resp.json()
    assert body["criteria"][0]["attribute"] == "biomarker.her2"
    assert body["question"]["options"][-1] == "Not sure"


def test_unknown_session_is_404():
    assert client.post("/narrow-down", json={"session_id": "nope"}).status_code == 404
