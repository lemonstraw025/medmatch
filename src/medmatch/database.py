import psycopg
import os
from dotenv import load_dotenv

load_dotenv()

DATABASE_URL = os.getenv("DATABASE_URL")

conn = psycopg.connect(DATABASE_URL)

cursor = conn.cursor()

# cursor helps us to interact with the DB inside python script 
cursor.execute("""
    CREATE TABLE IF NOT EXISTS trials (
        nct_id TEXT PRIMARY KEY,
        title TEXT,
        official_title TEXT,
        status TEXT,
        conditions JSONB,
        brief_summary TEXT,
        detailed_description TEXT,
        eligibility_criteria TEXT,
        minimum_age TEXT,
        maximum_age TEXT,
        sex TEXT,
        healthy_volunteers TEXT,
        study_type TEXT,
        phases JSONB,
        interventions JSONB,
        locations JSONB,
        sponsor TEXT,
        start_date TEXT,
        primary_completion_date TEXT,
        last_updated TEXT,
        url TEXT
    )
""")

conn.commit()

print("Trials table created successfully!")

cursor.close()
conn.close()