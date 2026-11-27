"""Build the trial_sites table from the trials.locations JSONB.

Each trial already stores a `locations` array; every element is one physical
site: {facility, city, state, country, status, geoPoint, contacts}. We flatten
that into one row per site so the app can ask plain SQL questions like
"does this trial have a RECRUITING site in the patient's country?".

This is a *derived* table: re-running rebuilds it from scratch (TRUNCATE then
reload), so it's always in sync with trials.locations.

Run:
    uv run python -m medmatch.sites
"""

from __future__ import annotations

from .db import connect

# Site-level status matters: a trial can be RECRUITING overall while a given
# site is NOT_YET_RECRUITING, COMPLETED, WITHDRAWN, etc. We keep the raw status
# and let the retrieval layer decide what counts as "open".
COPY_COLUMNS = ("nct_id", "facility", "city", "state", "country", "site_status")


def backfill(read_batch: int = 2000) -> None:
    read_conn = connect()   # streams trials via a server-side cursor
    write_conn = connect()  # receives the flattened rows via COPY

    written = 0
    try:
        with write_conn:  # one transaction: truncate + bulk load
            with write_conn.cursor() as wcur:
                wcur.execute("TRUNCATE trial_sites")

                # Named cursor => server-side: rows stream in `read_batch`
                # chunks instead of loading every location into memory at once.
                with read_conn.cursor(name="sites_read") as rcur:
                    rcur.itersize = read_batch
                    rcur.execute(
                        "SELECT nct_id, locations FROM trials "
                        "WHERE locations IS NOT NULL"
                    )

                    copy_sql = (
                        f"COPY trial_sites ({', '.join(COPY_COLUMNS)}) FROM STDIN"
                    )
                    with wcur.copy(copy_sql) as copy:
                        for nct_id, locations in rcur:
                            for loc in locations or []:
                                if not isinstance(loc, dict):
                                    continue
                                copy.write_row((
                                    nct_id,
                                    loc.get("facility"),
                                    loc.get("city"),
                                    loc.get("state"),
                                    loc.get("country"),
                                    loc.get("status"),
                                ))
                                written += 1
    finally:
        read_conn.close()
        write_conn.close()

    print(f"Loaded {written} sites into trial_sites.")


if __name__ == "__main__":
    backfill()
