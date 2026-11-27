"""Scoring rules (pure Python)."""

from medmatch.scoring import (
    LIKELY_MATCH,
    NOT_ELIGIBLE,
    POSSIBLE_MATCH,
    score_trial,
)


def test_exclusion_met_is_ineligible():
    r = score_trial(1.0, [{"type": "exclusion", "status": "met"}])
    assert r.label == NOT_ELIGIBLE and not r.eligible


def test_inclusion_not_met_is_ineligible():
    r = score_trial(1.0, [{"type": "inclusion", "status": "not_met"}])
    assert r.label == NOT_ELIGIBLE and not r.eligible


def test_unknown_makes_possible_match():
    r = score_trial(1.0, [
        {"type": "inclusion", "status": "met"},
        {"type": "inclusion", "status": "unknown"},
    ])
    assert r.label == POSSIBLE_MATCH and r.n_unknown == 1 and r.eligible


def test_all_satisfied_is_likely_match():
    r = score_trial(2.0, [
        {"type": "inclusion", "status": "met"},
        {"type": "exclusion", "status": "not_met"},
    ])
    assert r.label == LIKELY_MATCH
    assert r.score == 3.0  # 2.0 reranker + 1.0 fraction_met - 0 unknown


def test_no_criteria_is_likely_match():
    r = score_trial(0.5, [])
    assert r.label == LIKELY_MATCH


def test_unknown_penalty_applied():
    r = score_trial(0.0, [
        {"type": "inclusion", "status": "met"},
        {"type": "inclusion", "status": "unknown"},
        {"type": "inclusion", "status": "unknown"},
    ])
    # 1/3 satisfied - 0.1*2 unknowns
    assert round(r.score, 6) == round(1 / 3 - 0.2, 6)
