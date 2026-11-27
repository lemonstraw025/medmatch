import os
import psycopg
from dotenv import load_dotenv
from pgvector.psycopg import register_vector

load_dotenv()

conn = psycopg.connect(os.getenv("DATABASE_URL"))
register_vector(conn)

cursor = conn.cursor()

cursor.execute("""
    SELECT nct_id, title, embedding
    FROM trials
    WHERE embedding IS NOT NULL
    LIMIT 1
""")

trial = cursor.fetchone()

if trial:
    nct_id, title, embedding = trial

    print("Trial ID:", nct_id)
    print("Title:", title)
    embedding_values = embedding.to_list()

    print("Embedding dimensions:", len(embedding_values))
    print("First 10 values:", embedding_values[:10])
    print("Total values:", len(embedding_values))
else:
    print("No embeddings found!")

cursor.close()
conn.close()