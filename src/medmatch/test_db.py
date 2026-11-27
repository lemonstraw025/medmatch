# test whether the data got uploaded in the db correctly or not

import psycopg
import os
from dotenv import load_dotenv

load_dotenv()

conn = psycopg.connect(os.getenv("DATABASE_URL"))
cursor = conn.cursor()

# Check total records
cursor.execute("SELECT COUNT(*) FROM trials")
count = cursor.fetchone()[0]

print(f"Total trials in database: {count}")

# Fetch one actual trial
cursor.execute("""
    SELECT nct_id, title, status, conditions, sponsor
    FROM trials
    LIMIT 1
""")

trial = cursor.fetchone()

print("\nSample trial:")
print(f"NCT ID: {trial[0]}")
print(f"Title: {trial[1]}")
print(f"Status: {trial[2]}")
print(f"Conditions: {trial[3]}")
print(f"Sponsor: {trial[4]}")

cursor.close()
conn.close()