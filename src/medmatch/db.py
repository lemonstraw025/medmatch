"""Database access helpers.

One small place to open a connection to the Postgres (your Neon cloud DB) that
is already set up for pgvector. Every script and app module imports `connect()`
from here instead of repeating the psycopg + register_vector dance.

Neon is serverless: it drops idle connections and can "cold start", so a fresh
connection occasionally fails on the first try. `connect()` therefore retries a
few times with a short backoff, which turns those transient blips into a tiny
delay instead of a 500. Connections are short-lived (opened per request/search
and closed), so they never go stale between uses.
"""

from __future__ import annotations

import logging
import time

import psycopg
from pgvector.psycopg import register_vector

from .config import settings

log = logging.getLogger("medmatch.db")

CONNECT_RETRIES = 3
CONNECT_BACKOFF = 0.5  # seconds, multiplied by attempt number


def connect() -> psycopg.Connection:
    """Open a new connection with pgvector registered, retrying transient errors."""
    last_error: Exception | None = None
    for attempt in range(1, CONNECT_RETRIES + 1):
        try:
            conn = psycopg.connect(settings.database_url, connect_timeout=10)
            register_vector(conn)
            return conn
        except psycopg.OperationalError as error:
            last_error = error
            if attempt < CONNECT_RETRIES:
                wait = CONNECT_BACKOFF * attempt
                log.warning("DB connect failed (attempt %d/%d): %s; retrying in %.1fs",
                            attempt, CONNECT_RETRIES, error, wait)
                time.sleep(wait)
    assert last_error is not None
    raise last_error
