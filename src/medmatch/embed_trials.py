import os
import torch
import psycopg

from dotenv import load_dotenv
from transformers import AutoTokenizer, AutoModel
from pgvector.psycopg import register_vector

load_dotenv()

MODEL_NAME = "ncbi/MedCPT-Article-Encoder"
BATCH_SIZE = 16

# Load MedCPT Article Encoder
print("Loading MedCPT Article Encoder...")

tokenizer = AutoTokenizer.from_pretrained(MODEL_NAME)
model = AutoModel.from_pretrained(MODEL_NAME)

model.eval()

print("Model loaded successfully!")

# Connect to Neon PostgreSQL
conn = psycopg.connect(os.getenv("DATABASE_URL"))
register_vector(conn)

cursor = conn.cursor()

# Fetch trials which don't have embeddings yet
cursor.execute("""
    SELECT
        nct_id,
        title,
        conditions,
        interventions,
        brief_summary
    FROM trials
    WHERE embedding IS NULL
""")

trials = cursor.fetchall()

print(f"Found {len(trials)} trials to embed")


# Fast bulk writes. Over a high-latency cloud connection, a separate UPDATE per
# trial means tens of thousands of round-trips and takes hours. Instead we
# stream finished embeddings into a staging table with COPY and apply them with
# a single UPDATE ... FROM, flushing every FLUSH_SIZE rows.
#
# The whole thing happens inside ONE transaction per flush. This DB is Neon's
# POOLED endpoint (…-pooler), which uses transaction pooling: a plain session
# TEMP table lives on one backend and a later transaction can be routed to a
# different backend that never saw it ("relation emb_stage does not exist").
# Creating the temp table with ON COMMIT DROP and using it within the same
# transaction keeps it on one backend and cleans it up on commit.
FLUSH_SIZE = 2000
pending = []


def flush():
    if not pending:
        return

    cursor.execute("""
        CREATE TEMP TABLE emb_stage (
            nct_id TEXT,
            embedding VECTOR(768)
        ) ON COMMIT DROP
    """)

    with cursor.copy("COPY emb_stage (nct_id, embedding) FROM STDIN") as copy:
        for nct_id, embedding in pending:
            copy.write_row((nct_id, embedding))

    cursor.execute("""
        UPDATE trials AS t
        SET embedding = s.embedding
        FROM emb_stage AS s
        WHERE t.nct_id = s.nct_id
    """)

    conn.commit()   # also drops emb_stage (ON COMMIT DROP)
    pending.clear()


def build_trial_text(conditions, interventions, summary):

    if isinstance(conditions, list):
        conditions = ", ".join(str(c) for c in conditions)

    if isinstance(interventions, list):
        intervention_names = []

        for intervention in interventions:

            if isinstance(intervention, dict):
                name = (
                    intervention.get("name")
                    or intervention.get("interventionName")
                    or intervention.get("intervention_name")
                )

                if name:
                    intervention_names.append(name)

            else:
                intervention_names.append(str(intervention))

        interventions = ", ".join(intervention_names)

    return f"""
    Conditions: {conditions or ""}
    Interventions: {interventions or ""}
    Summary: {summary or ""}
    """.strip()


# Process trials in batches
for i in range(0, len(trials), BATCH_SIZE):

    batch = trials[i:i + BATCH_SIZE]

    titles = []
    article_texts = []
    nct_ids = []

    for nct_id, title, conditions, interventions, summary in batch:

        titles.append(title or "")

        article_texts.append(
            build_trial_text(
                conditions,
                interventions,
                summary
            )
        )

        nct_ids.append(nct_id)

    # Tokenize title + article text
    inputs = tokenizer(
        titles,
        article_texts,
        truncation=True,
        padding=True,
        max_length=512,
        return_tensors="pt"
    )

    # Generate embeddings
    with torch.no_grad():

        outputs = model(**inputs)
#         Clinical trial text
#         ↓
# Tokenizer
#         ↓
# Tokens: [CLS] breast cancer patients chemotherapy [SEP]
#         ↓
# Token embeddings
#         ↓
# Transformer layers
#    ┌───────────────────────┐
#    │ Self-Attention        │
#    │                       │
#    │ Tokens attend to      │
#    │ other relevant tokens │
#    └───────────────────────┘
#         ↓
# Contextual representations
#         ↓
# Extract [CLS] vector
#         ↓
# 768-dimensional embedding

        # very imp, a transformer has multiple layers, we want the embeddings from the last layer hence
        # use last_hidden_state and model output is of 3 dimensions (batch_size , number_of_token , 
        # embedding_dimension) , we take in account all the trials in the batch and 0 we use cause in
        # a lot of transformers the first token is [CLS] classification token , we just gonna store that
        # in our database for checking cosine similarity with the query vector 
        embeddings = outputs.last_hidden_state[:, 0, :] 

        # Normalize embeddings
        embeddings = torch.nn.functional.normalize(
            embeddings,
            p=2,
            dim=1
        )

    # Buffer the finished embeddings; they are written to the DB in bulk by flush().
    for embedding, nct_id in zip(embeddings, nct_ids):
        pending.append((nct_id, embedding.numpy()))

    completed = min(i + BATCH_SIZE, len(trials))

    if len(pending) >= FLUSH_SIZE:
        flush()
        print(f"Embedded {completed}/{len(trials)} trials (saved)")
    else:
        print(f"Embedded {completed}/{len(trials)} trials")


# Write whatever is left in the buffer.
flush()

cursor.close()
conn.close()

print("All trial embeddings generated successfully!")