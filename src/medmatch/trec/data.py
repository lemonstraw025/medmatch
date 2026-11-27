"""Load TREC Clinical Trials topics, qrels, and the cached judged trials.

Topics are short patient case narratives (the "query"); qrels are the official
relevance judgments (topic_id 0 nct_id grade), with grades 0=not relevant,
1=excluded, 2=eligible.
"""

from __future__ import annotations

import json
import re
import xml.etree.ElementTree as ET
from pathlib import Path

from ..config import REPO_ROOT

DATA_DIR = REPO_ROOT / "eval" / "data"
TRIALS_FILE = DATA_DIR / "trec_trials.jsonl"


def load_topics(year: str) -> dict[str, str]:
    """Return {topic_id: narrative text} for a track year ('2021' or '2022')."""
    path = DATA_DIR / f"topics{year}.xml"
    text = path.read_text(encoding="utf-8")
    topics: dict[str, str] = {}
    try:
        root = ET.fromstring(text)
        for t in root.findall("topic"):
            num = t.get("number")
            body = (t.text or "").strip()
            if num and body:
                topics[num] = " ".join(body.split())
    except ET.ParseError:
        # Fallback for any stray unescaped entity: pull topics with a regex.
        for m in re.finditer(r'<topic number="(\d+)"[^>]*>(.*?)</topic>', text, re.S):
            body = re.sub(r"&[a-zA-Z]+;", " ", m.group(2)).strip()
            topics[m.group(1)] = " ".join(body.split())
    return topics


def load_qrels(year: str) -> dict[str, dict[str, int]]:
    """Return {topic_id: {nct_id: grade}} from the official qrels."""
    path = DATA_DIR / f"qrels{year}.txt"
    qrels: dict[str, dict[str, int]] = {}
    for line in path.read_text().splitlines():
        parts = line.split()
        if len(parts) < 4:
            continue
        topic, _, nct, grade = parts[0], parts[1], parts[2], parts[3]
        qrels.setdefault(topic, {})[nct] = int(grade)
    return qrels


def load_trials() -> dict[str, dict]:
    """Return {nct_id: trial dict} for every cached judged trial."""
    if not TRIALS_FILE.exists():
        raise FileNotFoundError(
            f"{TRIALS_FILE} is missing. Run: uv run python -m medmatch.trec.fetch_trials"
        )
    trials: dict[str, dict] = {}
    for line in TRIALS_FILE.open():
        rec = json.loads(line)
        trials[rec["nct_id"]] = rec
    return trials
