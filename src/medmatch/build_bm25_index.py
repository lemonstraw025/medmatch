"""
Build the BM25 index for all clinical trials and save it to disk.

Run once (and again whenever the trials table changes):
    uv run python src/medmatch/build_bm25_index.py
"""


import os
import json
import bm25s
import psycopg

from dotenv import load_dotenv


load_dotenv()

# Connect to PostgreSQL
conn = psycopg.connect(os.getenv("DATABASE_URL"))
cursor = conn.cursor()


# Fetch all clinical trials
cursor.execute("""
    SELECT
        nct_id,
        title,
        conditions,
        interventions,
        brief_summary,
        eligibility_criteria,
        url
    FROM trials
""")

trials = cursor.fetchall()

print(f"Loaded {len(trials)} trials from database")


# Convert each trial into a text document
corpus = []
trial_metadata = []

for trial in trials:

    nct_id, title, conditions, interventions, summary, eligibility, url = trial

    trial_text = f"""
    {title or ""}
    {conditions or ""}
    {interventions or ""}
    {summary or ""}
    {eligibility or ""}
    """

    corpus.append(trial_text)

    # Store metadata in the same order as the corpus
    trial_metadata.append({
        "nct_id": nct_id,
        "title": title,
        "conditions": conditions,
        "interventions": interventions,
        "summary": summary,
        "url": url
    })


# Tokenize all trial documents
print("Tokenizing trials...")

tokenized_corpus = bm25s.tokenize(corpus)


# Build BM25 index
print("Building BM25 index...")

retriever = bm25s.BM25()
retriever.index(tokenized_corpus)


# Save the BM25 index
index_path = "bm25_index"

retriever.save(index_path)

print(f"BM25 index saved to {index_path}")


# Save trial metadata
metadata_path = "bm25_trials.json"

with open(metadata_path, "w") as file:
    json.dump(trial_metadata, file, indent=2)


print(f"Trial metadata saved to {metadata_path}")
print("BM25 index successfully built!")


# Close database connection
cursor.close()
conn.close()
