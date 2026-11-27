"""Parse ClinicalTrials.gov age strings into a number of years.

The raw ages are free text with mixed, sometimes singular units:
"40 Years", "21 Months", "60 Days", "4 Hours", "1 Year", "28 Day", ...
This turns them into a float number of years so age filtering becomes plain SQL
(patient_age BETWEEN min_age_years AND max_age_years).

`parse_age_to_years` is a pure function (no DB, no network) so it's trivial to
unit-test. `backfill` writes the results into the trials.min/max_age_years
columns that migrations.py added.
"""

from __future__ import annotations

import re

from .db import connect

# Days per year and the rest follow from it. Boundary precision below a year
# barely matters for "is a 40-year-old eligible", but we keep it sensible.
_DAYS_PER_YEAR = 365.25

_UNIT_TO_YEARS: dict[str, float] = {
    "year": 1.0,
    "month": 1.0 / 12.0,
    "week": 7.0 / _DAYS_PER_YEAR,
    "day": 1.0 / _DAYS_PER_YEAR,
    "hour": 1.0 / (_DAYS_PER_YEAR * 24.0),
    "minute": 1.0 / (_DAYS_PER_YEAR * 24.0 * 60.0),
}

# e.g. "21 Months", "1 Year", "  40   years  "
_AGE_RE = re.compile(r"^\s*(\d+(?:\.\d+)?)\s*([A-Za-z]+)\s*$")


def parse_age_to_years(text: str | None) -> float | None:
    """Return the age in years, or None if the value is missing/unparseable.

    None is meaningful downstream: a missing minimum means "no lower bound",
    a missing maximum means "no upper bound".
    """
    if not text:
        return None
    match = _AGE_RE.match(text)
    if not match:
        return None
    amount = float(match.group(1))
    unit = match.group(2).lower().rstrip("s")  # "Months" -> "month"
    factor = _UNIT_TO_YEARS.get(unit)
    if factor is None:
        return None
    return amount * factor


def backfill() -> None:
    """Compute min/max_age_years for every trial and write them in one pass.

    Pattern (same as the embedding writer): stream all rows into a TEMP table
    with COPY, then one UPDATE ... FROM. On Neon's pooled endpoint the TEMP
    table must live and die inside a single transaction, hence ON COMMIT DROP
    within the `with conn` block.
    """
    conn = connect()
    with conn:
        with conn.cursor() as cur:
            cur.execute("SELECT nct_id, minimum_age, maximum_age FROM trials")
            rows = cur.fetchall()  # 65k small rows -> fine in memory

            data = [
                (nct_id, parse_age_to_years(min_a), parse_age_to_years(max_a))
                for nct_id, min_a, max_a in rows
            ]

            cur.execute(
                "CREATE TEMP TABLE age_stage ("
                "  nct_id TEXT, min_y DOUBLE PRECISION, max_y DOUBLE PRECISION"
                ") ON COMMIT DROP"
            )
            with cur.copy("COPY age_stage (nct_id, min_y, max_y) FROM STDIN") as copy:
                for row in data:
                    copy.write_row(row)

            cur.execute(
                "UPDATE trials AS t "
                "SET min_age_years = s.min_y, max_age_years = s.max_y "
                "FROM age_stage AS s WHERE t.nct_id = s.nct_id"
            )
            updated = cur.rowcount
    conn.close()

    parsed_min = sum(1 for _, mn, _ in data if mn is not None)
    parsed_max = sum(1 for _, _, mx in data if mx is not None)
    print(
        f"Backfilled ages for {updated} trials "
        f"({parsed_min} have a min, {parsed_max} have a max)."
    )


if __name__ == "__main__":
    backfill()
