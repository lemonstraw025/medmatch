
import bm25s
import json


# Load the saved BM25 index
retriever = bm25s.BM25.load("bm25_index", mmap=True)


# Load trial metadata
with open("bm25_trials.json", "r") as file:
    trials = json.load(file)


# Get patient profile
query = input("Enter patient profile: ")


# Tokenize the query
query_tokens = bm25s.tokenize([query])


# Search the index
k = min(10, len(trials))

results, scores = retriever.retrieve(query_tokens, k=k)


print("\nTop matching clinical trials using BM25:\n")


for i in range(k):

    # Get the index of the matching trial
    trial_index = results[0][i]

    # Get its BM25 score
    score = scores[0][i]

    # Retrieve the corresponding trial metadata
    trial = trials[trial_index]


    print("=" * 80)

    print(f"Trial ID: {trial['nct_id']}")
    print(f"Title: {trial['title']}")
    print(f"Conditions: {trial['conditions']}")
    print(f"Interventions: {trial['interventions']}")
    print(f"BM25 Score: {score:.4f}")
    print(f"Summary: {trial['summary']}")
    print(f"URL: {trial['url']}")
