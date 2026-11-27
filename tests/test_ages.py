"""Unit tests for the age parser (pure function, no DB/network)."""

import os

import pytest

os.environ.setdefault("DATABASE_URL", "postgresql://x/y")
os.environ.setdefault("LLM_API_KEY", "test-key")

from medmatch.ages import parse_age_to_years  # noqa: E402


@pytest.mark.parametrize(
    "text, expected",
    [
        ("40 Years", 40.0),
        ("1 Year", 1.0),
        ("18 years", 18.0),
        ("12 Months", 1.0),
        ("6 Month", 0.5),
        ("52 Weeks", pytest.approx(52 * 7 / 365.25)),
        ("365 Days", pytest.approx(1.0, rel=1e-3)),
        ("  21   Months  ", pytest.approx(21 / 12)),
    ],
)
def test_parses_known_values(text, expected):
    assert parse_age_to_years(text) == expected


@pytest.mark.parametrize("text", [None, "", "N/A", "unknown", "abc", "Years"])
def test_unparseable_returns_none(text):
    assert parse_age_to_years(text) is None


def test_hours_and_minutes_are_tiny_positive():
    assert 0 < parse_age_to_years("4 Hours") < 0.001
    assert 0 < parse_age_to_years("30 Minutes") < parse_age_to_years("4 Hours")
