"""Profile update rules (LLM mocked)."""

import os

os.environ.setdefault("DATABASE_URL", "postgresql://x/y")
os.environ.setdefault("LLM_API_KEY", "test-key")

from medmatch import profile as profmod  # noqa: E402
from medmatch.profile import (  # noqa: E402
    PatientProfile,
    ProfileUpdate,
    apply_answer,
    update_profile,
)


def make() -> PatientProfile:
    return PatientProfile(condition="breast cancer", age=50, sex="FEMALE", country="United States")


def test_update_adds_facts_and_never_touches_form(monkeypatch):
    monkeypatch.setattr(profmod, "call_llm_json", lambda *a, **k: ProfileUpdate(
        stage="IIB", biomarkers={"HER2": "positive"},
        prior_treatments=["Chemotherapy"], other_facts={"brain_metastases": "no"},
    ))
    p = make()
    update_profile(p, "stage IIB, HER2 positive, had chemo, no brain mets")
    assert p.stage == "IIB"
    assert p.biomarkers["her2"] == "positive"       # key lowercased
    assert "Chemotherapy" in p.prior_treatments
    assert p.other_facts["brain_metastases"] == "no"
    # form fields are untouched by the LLM
    assert (p.condition, p.age, p.sex, p.country) == ("breast cancer", 50, "FEMALE", "United States")


def test_correction_overwrites(monkeypatch):
    p = make()
    p.stage = "IIA"
    monkeypatch.setattr(profmod, "call_llm_json", lambda *a, **k: ProfileUpdate(stage="IIIB"))
    update_profile(p, "actually it's stage IIIB")
    assert p.stage == "IIIB"


def test_not_sure_is_recorded(monkeypatch):
    p = make()
    monkeypatch.setattr(profmod, "call_llm_json", lambda *a, **k: ProfileUpdate(other_facts={"ecog": "unknown"}))
    update_profile(p, "I'm not sure about my ECOG")
    assert p.other_facts["ecog"] == "unknown"


def test_empty_message_does_not_call_llm(monkeypatch):
    def boom(*a, **k):
        raise AssertionError("LLM should not be called for empty input")
    monkeypatch.setattr(profmod, "call_llm_json", boom)
    update_profile(make(), "   ")


def test_apply_answer_normalizes_not_sure():
    p = make()
    apply_answer(p, "biomarker.her2", "Not sure")
    assert p.answered["biomarker.her2"] == "unknown"
    apply_answer(p, "brain_metastases", "No")
    assert p.answered["brain_metastases"] == "No"
