"""Additive schema migrations for MedMatch.

Everything here is additive and idempotent (IF NOT EXISTS): it NEVER drops or
rewrites the existing `trials` table or its data. Safe to run as many times as
you like.

Run:
    uv run python -m medmatch.migrations

What it adds:
  * trials.min_age_years / max_age_years  -> numeric ages for pure-SQL filtering
    (the raw minimum_age/maximum_age text columns are left untouched).
  * trials.criteria_parsed_at             -> marks whether a trial's eligibility
    text has been split into trial_criteria yet (lets us tell "parsed, 0 rows"
    apart from "never parsed").
  * trial_sites                           -> one row per recruiting location,
    derived from the trials.locations JSONB.
  * trial_criteria                        -> one row per parsed inclusion/
    exclusion criterion (filled lazily / by the batch script).
"""

from __future__ import annotations

from .db import connect

MIGRATIONS: list[str] = [
    # --- numeric age columns (filled by ages.backfill) ---
    "ALTER TABLE trials ADD COLUMN IF NOT EXISTS min_age_years DOUBLE PRECISION",
    "ALTER TABLE trials ADD COLUMN IF NOT EXISTS max_age_years DOUBLE PRECISION",

    # --- marker: has this trial's eligibility text been parsed into criteria? ---
    "ALTER TABLE trials ADD COLUMN IF NOT EXISTS criteria_parsed_at TIMESTAMPTZ",

    # --- recruiting sites, one row per location ---
    """
    CREATE TABLE IF NOT EXISTS trial_sites (
        id          BIGSERIAL PRIMARY KEY,
        nct_id      TEXT NOT NULL REFERENCES trials(nct_id) ON DELETE CASCADE,
        facility    TEXT,
        city        TEXT,
        state       TEXT,
        country     TEXT,
        site_status TEXT
    )
    """,
    "CREATE INDEX IF NOT EXISTS trial_sites_nct_idx ON trial_sites (nct_id)",
    "CREATE INDEX IF NOT EXISTS trial_sites_country_idx ON trial_sites (country)",

    # --- parsed eligibility criteria ---
    """
    CREATE TABLE IF NOT EXISTS trial_criteria (
        nct_id         TEXT NOT NULL REFERENCES trials(nct_id) ON DELETE CASCADE,
        criterion_id   INTEGER NOT NULL,
        type           TEXT NOT NULL CHECK (type IN ('inclusion', 'exclusion')),
        text           TEXT NOT NULL,
        attribute      TEXT,
        required_value TEXT,
        PRIMARY KEY (nct_id, criterion_id)
    )
    """,
    "CREATE INDEX IF NOT EXISTS trial_criteria_attr_idx ON trial_criteria (attribute)",
]


def run() -> None:
    conn = connect()
    with conn:  # one transaction: all-or-nothing
        with conn.cursor() as cur:
            for sql in MIGRATIONS:
                cur.execute(sql)
                print("  ok:", " ".join(sql.split())[:70])
    conn.close()
    print("Migrations applied.")


if __name__ == "__main__":
    run()
