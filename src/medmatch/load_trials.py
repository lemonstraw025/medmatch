# this file is used to push the data from the downloaded json to the database 

import json
import psycopg
import os

from dotenv import load_dotenv
from psycopg.types.json import Jsonb

load_dotenv()

DATABASE_URL = os.getenv("DATABASE_URL")

# Read trials from our JSON file
with open("trials.json", "r") as file:
    trials = json.load(file)

print(f"Loaded {len(trials)} trials from JSON")

conn = psycopg.connect(DATABASE_URL)
cursor = conn.cursor()


# The columns we load, in order. Reused for the staging table and the COPY.
COLUMNS = [
    "nct_id",
    "title",
    "official_title",
    "status",
    "conditions",
    "brief_summary",
    "detailed_description",
    "eligibility_criteria",
    "minimum_age",
    "maximum_age",
    "sex",
    "healthy_volunteers",
    "study_type",
    "phases",
    "interventions",
    "locations",
    "sponsor",
    "start_date",
    "primary_completion_date",
    "last_updated",
    "url",
]


# Build the rows. JSONB columns are wrapped in Jsonb() so psycopg encodes them
# correctly during COPY.
rows = []

for trial in trials:
    rows.append((
        trial["nct_id"],
        trial["title"],
        trial["official_title"],
        trial["status"],
        Jsonb(trial["conditions"]),
        trial["brief_summary"],
        trial["detailed_description"],
        trial["eligibility_criteria"],
        trial["minimum_age"],
        trial["maximum_age"],
        trial["sex"],
        trial["healthy_volunteers"],
        trial["study_type"],
        Jsonb(trial["phases"]),
        Jsonb(trial["interventions"]),
        Jsonb(trial["locations"]),
        trial["sponsor"],
        trial["start_date"],
        trial["primary_completion_date"],
        trial["last_updated"],
        trial["url"],
    ))


# Load with COPY instead of row-by-row INSERTs. Over a high-latency cloud
# connection, executemany does a round-trip per row and 65k rows never finish.
# COPY streams every row in a single pass, so we:
#   1. stream all rows into a staging table, then
#   2. move them into `trials` with one INSERT ... ON CONFLICT DO NOTHING,
#      which keeps existing rows (and their embeddings) untouched.
col_list = ", ".join(COLUMNS)

cursor.execute(
    f"CREATE TEMP TABLE trials_stage (LIKE trials INCLUDING DEFAULTS) ON COMMIT DROP"
)

print("Streaming rows into staging table via COPY...")

copy_sql = f"COPY trials_stage ({col_list}) FROM STDIN"

with cursor.copy(copy_sql) as copy:
    for row in rows:
        copy.write_row(row)

print("Merging staging table into trials...")

cursor.execute(
    f"""
    INSERT INTO trials ({col_list})
    SELECT {col_list} FROM trials_stage
    ON CONFLICT (nct_id) DO NOTHING
    """
)

inserted = cursor.rowcount

conn.commit()

print(f"Inserted {inserted} new trials ({len(rows)} in file, rest already present)")

cursor.close()
conn.close()