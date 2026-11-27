import os
import torch
import psycopg

from dotenv import load_dotenv
from transformers import AutoTokenizer, AutoModel
from pgvector.psycopg import register_vector


# Load environment variables
load_dotenv()

MODEL_NAME = "ncbi/MedCPT-Query-Encoder"


# Load MedCPT Query Encoder
tokenizer = AutoTokenizer.from_pretrained(MODEL_NAME)
model = AutoModel.from_pretrained(MODEL_NAME)
model.eval()


# Connect to PostgreSQL
conn = psycopg.connect(os.getenv("DATABASE_URL"))
register_vector(conn)

cursor = conn.cursor()


# Get patient query
query = input("Enter patient profile: ")


# Tokenize query
inputs = tokenizer(
    query,
    truncation=True,
    padding=True,
    max_length=64,
    return_tensors="pt"
)


# Generate query embedding
with torch.no_grad():
    outputs = model(**inputs)

    embeddings = outputs.last_hidden_state[:, 0, :]

    embeddings = torch.nn.functional.normalize(
        embeddings,
        p=2,
        dim=1
    )


# Convert embedding to database-compatible vector
query_embedding = embeddings[0].numpy()


# Search for similar clinical trials
cursor.execute("""
    SELECT
        nct_id,
        title,
        conditions,
        brief_summary,
        url,
        1 - (embedding <=> %s) AS similarity
    FROM trials
    WHERE embedding IS NOT NULL
    ORDER BY embedding <=> %s
    LIMIT 10
""", (query_embedding, query_embedding))


results = cursor.fetchall()


# Display results
print("\nTop matching clinical trials:\n")

for result in results:
    nct_id, title, conditions, summary, url, similarity = result

    print("=" * 80)
    print(f"Trial ID: {nct_id}")
    print(f"Title: {title}")
    print(f"Conditions: {conditions}")
    print(f"Similarity: {similarity:.4f}")
    print(f"Summary: {summary}")
    print(f"URL: {url}")


# Close database connection
cursor.close()
conn.close()