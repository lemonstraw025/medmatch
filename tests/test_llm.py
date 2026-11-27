"""Tests for llm.py that never touch the network.

We swap the OpenAI client for a fake whose responses we script. The fake also
counts how many network calls happened, so we can prove:
  1. valid JSON is parsed into the Pydantic schema,
  2. invalid JSON triggers exactly one retry (with the error fed back),
  3. an identical later call is served from the SQLite cache (0 new calls).
"""

from __future__ import annotations

import os
from types import SimpleNamespace

import pytest
from pydantic import BaseModel


# Make sure Settings can construct even if the real .env is absent/incomplete.
os.environ.setdefault("DATABASE_URL", "postgresql://x/y")
os.environ.setdefault("LLM_API_KEY", "test-key")

from medmatch import llm  # noqa: E402


class City(BaseModel):
    city: str
    country: str


class FakeCompletions:
    """Returns pre-scripted response strings, one per call, and counts calls."""

    def __init__(self, responses: list[str]):
        self._responses = list(responses)
        self.calls = 0

    def create(self, **kwargs):
        self.calls += 1
        content = self._responses.pop(0)
        return SimpleNamespace(
            choices=[SimpleNamespace(message=SimpleNamespace(content=content))],
            usage=SimpleNamespace(prompt_tokens=11, completion_tokens=7, total_tokens=18),
        )


class FakeClient:
    def __init__(self, responses: list[str]):
        self.chat = SimpleNamespace(completions=FakeCompletions(responses))


@pytest.fixture(autouse=True)
def temp_cache(tmp_path, monkeypatch):
    """Point the SQLite cache at a throwaway file for each test."""
    monkeypatch.setattr(llm.settings, "llm_cache_path", str(tmp_path / "cache.sqlite"))
    llm._reset_cache_connection()
    yield
    llm._reset_cache_connection()


def _install_client(responses: list[str]) -> FakeClient:
    client = FakeClient(responses)
    llm._sync_client = client  # bypass the lazy real-client builder
    return client


def test_valid_json_is_parsed():
    client = _install_client(['{"city": "Barretos", "country": "Brazil"}'])
    out = llm.call_llm_json("sys", "user", City, task="default")
    assert isinstance(out, City)
    assert out.city == "Barretos" and out.country == "Brazil"
    assert client.chat.completions.calls == 1


def test_retry_on_invalid_then_valid():
    # First reply is malformed JSON; second (the retry) is correct.
    client = _install_client([
        "not json at all",
        '{"city": "Paris", "country": "France"}',
    ])
    out = llm.call_llm_json("sys", "user", City, task="default")
    assert out.country == "France"
    assert client.chat.completions.calls == 2  # one retry happened


def test_code_fences_are_stripped():
    client = _install_client(['```json\n{"city": "Tokyo", "country": "Japan"}\n```'])
    out = llm.call_llm_json("sys", "user", City, task="default")
    assert out.city == "Tokyo"
    assert client.chat.completions.calls == 1


def test_gives_up_after_retries():
    # Both the first attempt and the retry are invalid -> raise.
    client = _install_client(["bad", "still bad"])
    with pytest.raises(llm.LLMValidationError):
        llm.call_llm_json("sys", "user", City, task="default")
    assert client.chat.completions.calls == 2


def test_identical_call_is_cached():
    client = _install_client(['{"city": "Rome", "country": "Italy"}'])
    first = llm.call_llm_json("sys", "user", City, task="default")
    # A brand-new client that would explode if called...
    exploding = _install_client([])  # empty: popping would IndexError
    second = llm.call_llm_json("sys", "user", City, task="default")
    assert second == first
    assert exploding.chat.completions.calls == 0  # served from cache


def test_per_task_model_override(monkeypatch):
    monkeypatch.setattr(llm.settings, "llm_model", "base-model")
    monkeypatch.setattr(llm.settings, "llm_model_matching", "matching-model")
    assert llm.settings.model_for_task("matching") == "matching-model"
    assert llm.settings.model_for_task("default") == "base-model"
