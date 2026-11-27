# Postgress database normally doesnt store vectors , using this script we are making it ready to make a table embeddings which will store vectors of 
# 768 dimensions , before it was 384, then we changed the model to medcpt so that it embeds medical terms better 

import psycopg
import os

from dotenv import load_dotenv

load_dotenv()

conn = psycopg.connect(os.getenv("DATABASE_URL"))
cursor = conn.cursor()

# cursor.execute("""
#     CREATE EXTENSION IF NOT EXISTS vector;
# """)

# cursor.execute("""
#     ALTER TABLE trials
#     ADD COLUMN IF NOT EXISTS embedding VECTOR(384);
# """)

cursor.execute("""ALTER TABLE trials
DROP COLUMN embedding;

ALTER TABLE trials
ADD COLUMN embedding VECTOR(768);""")

conn.commit()

print("done")

cursor.close()
conn.close()