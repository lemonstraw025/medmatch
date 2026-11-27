"""The one place the app talks to a language model.

Everything else in MedMatch calls `call_llm_json(...)` (or the async
`acall_llm_json(...)`) and gets back a *validated Pydantic object* — never a
raw string it has to clean up. This module enforces the project's LLM rules in
a single spot:

  * OpenAI SDK pointed at a configurable endpoint (Gemini by default).
  * temperature = 0 (deterministic).
  * The output must be JSON that validates against a Pydantic schema; if it
    doesn't, we retry once, feeding the validation error back to the model.
  * Every call is cached on disk (SQLite) keyed by (model, prompt hash), so an
    identical prompt never costs a second network round-trip.
  * Tokens and latency are logged for every call.

Design note: all network access goes through `_complete_sync` / `_complete_async`.
That single choke point is what makes the rest of the app easy to test — the
unit tests swap out the client there and never touch the network.
"""

from __future__ import annotations

import hashlib
import json
import logging
import re
import sqlite3
import threading
import time
from datetime import datetime, timezone
from typing import Type, TypeVar

from openai import AsyncOpenAI, OpenAI
from pydantic import BaseModel, ValidationError

from .config import settings

log = logging.getLogger("medmatch.llm")

T = TypeVar("T", bound=BaseModel)


# ======================================================================
# Errors
# ======================================================================

class LLMError(RuntimeError):
    """Base class for LLM problems."""


class LLMValidationError(LLMError):
    """The model never produced JSON that satisfies the schema, even on retry."""

    def __init__(self, task: str, last_error: Exception | None, last_response: str | None):
        self.task = task
        self.last_error = last_error
        self.last_response = last_response
        super().__init__(
            f"LLM task '{task}' did not return valid JSON after "
            f"{settings.llm_max_retries + 1} attempt(s): {last_error}"
        )


# ======================================================================
# Clients (created lazily, reused)
# ======================================================================
# Lazy so that simply importing this module (e.g. during tests, or to use the
# cache) never requires a real API key or network. The client is built the
# first time we actually make a call.

_sync_client: OpenAI | None = None
_async_client: AsyncOpenAI | None = None


def _get_sync_client() -> OpenAI:
    global _sync_client
    if _sync_client is None:
        _sync_client = OpenAI(
            base_url=settings.llm_base_url,
            api_key=settings.llm_api_key,
            timeout=settings.llm_timeout,
        )
    return _sync_client


def _get_async_client() -> AsyncOpenAI:
    global _async_client
    if _async_client is None:
        _async_client = AsyncOpenAI(
            base_url=settings.llm_base_url,
            api_key=settings.llm_api_key,
            timeout=settings.llm_timeout,
        )
    return _async_client


# ======================================================================
# Disk cache (local SQLite) keyed by (model, prompt hash)
# ======================================================================

_cache_lock = threading.Lock()
_cache_conn: sqlite3.Connection | None = None


def _cache() -> sqlite3.Connection:
    global _cache_conn
    if _cache_conn is None:
        # check_same_thread=False: FastAPI serves requests on a threadpool and
        # asyncio may hop threads; we guard every access with _cache_lock.
        _cache_conn = sqlite3.connect(settings.llm_cache_path, check_same_thread=False)
        _cache_conn.execute(
            """
            CREATE TABLE IF NOT EXISTS llm_cache (
                key               TEXT PRIMARY KEY,
                model             TEXT,
                prompt_hash       TEXT,
                response          TEXT,
                prompt_tokens     INTEGER,
                completion_tokens INTEGER,
                total_tokens      INTEGER,
                created_at        TEXT
            )
            """
        )
        _cache_conn.commit()
    return _cache_conn


def _prompt_hash(messages: list[dict], temperature: float, json_mode: bool) -> str:
    """A stable fingerprint of everything that affects the model's output
    EXCEPT the model name (the model is the other half of the cache key)."""
    blob = json.dumps(
        {"messages": messages, "temperature": temperature, "json_mode": json_mode},
        sort_keys=True,
        ensure_ascii=False,
    )
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


def _cache_key(model: str, prompt_hash: str) -> str:
    return f"{model}:{prompt_hash}"


def _cache_get(key: str) -> dict | None:
    with _cache_lock:
        row = _cache().execute(
            "SELECT response, prompt_tokens, completion_tokens, total_tokens "
            "FROM llm_cache WHERE key = ?",
            (key,),
        ).fetchone()
    if row is None:
        return None
    return {
        "response": row[0],
        "prompt_tokens": row[1] or 0,
        "completion_tokens": row[2] or 0,
        "total_tokens": row[3] or 0,
    }


def _cache_put(key: str, model: str, prompt_hash: str, content: str, usage: dict) -> None:
    with _cache_lock:
        conn = _cache()
        conn.execute(
            "INSERT OR REPLACE INTO llm_cache VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (
                key,
                model,
                prompt_hash,
                content,
                usage["prompt_tokens"],
                usage["completion_tokens"],
                usage["total_tokens"],
                datetime.now(timezone.utc).isoformat(),
            ),
        )
        conn.commit()


def _reset_cache_connection() -> None:
    """Drop the cached SQLite handle (used by tests that point at a temp file)."""
    global _cache_conn
    with _cache_lock:
        if _cache_conn is not None:
            _cache_conn.close()
        _cache_conn = None


# ======================================================================
# Prompt building and response cleanup
# ======================================================================

def _build_messages(system: str, user: str, schema: Type[BaseModel]) -> list[dict]:
    """Attach the schema to the system prompt so the model knows the exact shape
    we expect. Even with JSON mode on, naming the fields sharply improves
    reliability on smaller models."""
    schema_json = json.dumps(schema.model_json_schema(), ensure_ascii=False)
    system_full = (
        system.rstrip()
        + "\n\nRespond with ONLY a single JSON object (no prose, no code fences) "
        + "that conforms to this JSON schema:\n"
        + schema_json
    )
    return [
        {"role": "system", "content": system_full},
        {"role": "user", "content": user},
    ]


_FENCE_RE = re.compile(r"^```[a-zA-Z0-9]*\n?|\n?```$")


def _strip_fences(text: str) -> str:
    """Some models wrap JSON in ```json ... ``` even when told not to."""
    text = text.strip()
    if text.startswith("```"):
        text = _FENCE_RE.sub("", text).strip()
    return text


def _usage(response) -> dict:
    """Pull token counts out of a completion, tolerating providers that omit them."""
    u = getattr(response, "usage", None)
    return {
        "prompt_tokens": getattr(u, "prompt_tokens", 0) or 0,
        "completion_tokens": getattr(u, "completion_tokens", 0) or 0,
        "total_tokens": getattr(u, "total_tokens", 0) or 0,
    }


def _create_kwargs(model: str, messages: list[dict]) -> dict:
    kwargs = dict(model=model, messages=messages, temperature=settings.llm_temperature)
    if settings.llm_json_mode:
        kwargs["response_format"] = {"type": "json_object"}
    return kwargs


# ======================================================================
# The single network choke point (sync + async)
# ======================================================================
# Returns: (content, cached, latency_ms, usage_dict)

def _complete_sync(model: str, messages: list[dict]) -> tuple[str, bool, float, dict]:
    ph = _prompt_hash(messages, settings.llm_temperature, settings.llm_json_mode)
    key = _cache_key(model, ph)

    hit = _cache_get(key)
    if hit is not None:
        return hit["response"], True, 0.0, hit

    start = time.perf_counter()
    resp = _get_sync_client().chat.completions.create(**_create_kwargs(model, messages))
    latency_ms = (time.perf_counter() - start) * 1000.0

    content = resp.choices[0].message.content or ""
    usage = _usage(resp)
    _cache_put(key, model, ph, content, usage)
    return content, False, latency_ms, usage


async def _complete_async(model: str, messages: list[dict]) -> tuple[str, bool, float, dict]:
    ph = _prompt_hash(messages, settings.llm_temperature, settings.llm_json_mode)
    key = _cache_key(model, ph)

    hit = _cache_get(key)  # local SQLite; fast enough to call inline
    if hit is not None:
        return hit["response"], True, 0.0, hit

    start = time.perf_counter()
    resp = await _get_async_client().chat.completions.create(**_create_kwargs(model, messages))
    latency_ms = (time.perf_counter() - start) * 1000.0

    content = resp.choices[0].message.content or ""
    usage = _usage(resp)
    _cache_put(key, model, ph, content, usage)
    return content, False, latency_ms, usage


def _log_call(task: str, model: str, attempt: int, cached: bool, latency_ms: float, usage: dict) -> None:
    log.info(
        "llm task=%s model=%s attempt=%d cached=%s latency_ms=%.0f "
        "tokens(prompt/completion/total)=%d/%d/%d",
        task, model, attempt, cached, latency_ms,
        usage["prompt_tokens"], usage["completion_tokens"], usage["total_tokens"],
    )


def _retry_messages(messages: list[dict], content: str, error: Exception) -> list[dict]:
    """Build the next attempt's messages: original + the bad answer + the error.
    (The changed messages produce a different prompt hash, so the retry is cached
    independently from the first try.)"""
    return messages + [
        {"role": "assistant", "content": content},
        {
            "role": "user",
            "content": (
                "Your previous reply was not valid:\n"
                f"{error}\n\n"
                "Return ONLY a corrected JSON object that matches the schema."
            ),
        },
    ]


def _parse(content: str, schema: Type[T]) -> T:
    data = json.loads(_strip_fences(content))
    return schema.model_validate(data)


# ======================================================================
# Public API
# ======================================================================

def call_llm_json(system: str, user: str, schema: Type[T], task: str = "default") -> T:
    """Call the LLM and return a validated instance of `schema`.

    system/user : the two halves of the prompt.
    schema      : a Pydantic BaseModel subclass describing the expected JSON.
    task        : picks the model (see Settings.model_for_task) and labels logs.

    Raises LLMValidationError if the model can't produce valid JSON within the
    configured retries.
    """
    model = settings.model_for_task(task)
    messages = _build_messages(system, user, schema)

    last_error: Exception | None = None
    last_content: str | None = None
    attempts = settings.llm_max_retries + 1

    for attempt in range(attempts):
        content, cached, latency_ms, usage = _complete_sync(model, messages)
        _log_call(task, model, attempt, cached, latency_ms, usage)
        last_content = content
        try:
            return _parse(content, schema)
        except (json.JSONDecodeError, ValidationError) as error:
            last_error = error
            if attempt < attempts - 1:
                messages = _retry_messages(messages, content, error)

    raise LLMValidationError(task, last_error, last_content)


async def acall_llm_json(system: str, user: str, schema: Type[T], task: str = "default") -> T:
    """Async twin of call_llm_json, for running many trials concurrently."""
    model = settings.model_for_task(task)
    messages = _build_messages(system, user, schema)

    last_error: Exception | None = None
    last_content: str | None = None
    attempts = settings.llm_max_retries + 1

    for attempt in range(attempts):
        content, cached, latency_ms, usage = await _complete_async(model, messages)
        _log_call(task, model, attempt, cached, latency_ms, usage)
        last_content = content
        try:
            return _parse(content, schema)
        except (json.JSONDecodeError, ValidationError) as error:
            last_error = error
            if attempt < attempts - 1:
                messages = _retry_messages(messages, content, error)

    raise LLMValidationError(task, last_error, last_content)


# ======================================================================
# Manual smoke test:  uv run python -m medmatch.llm
# ======================================================================

if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(message)s")

    class City(BaseModel):
        city: str
        country: str

    result = call_llm_json(
        system="You extract the city and country mentioned by the user.",
        user="I live in Barretos, Brazil and I'm looking for a trial.",
        schema=City,
        task="default",
    )
    print("Parsed object:", result)

    # Second identical call -> served from the SQLite cache (latency ~0, cached=True).
    result2 = call_llm_json(
        system="You extract the city and country mentioned by the user.",
        user="I live in Barretos, Brazil and I'm looking for a trial.",
        schema=City,
        task="default",
    )
    print("Second call (should be cached):", result2)
