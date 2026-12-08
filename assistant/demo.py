"""Demo mode: suggested questions whose answers were computed once, offline, by the real assistant.

The public app serves these from app/demo_answers.json at zero API cost. Regenerate with:
    python scripts/build_demo_answers.py        # ~3 chat calls + 1 embedding call per question
"""
import json

from assistant.config import ROOT

DEMO_FILE = ROOT / "app" / "demo_answers.json"

DEMO_QUESTIONS = [
    "Which store has the worst on-time delivery rate?",
    "What was GMV in each month of 2025?",
    "Which hour of the day has the lowest on-time rate?",
    "What share of GMV comes from Champions?",
    "Which funnel step loses the most sessions?",
    "Did the free-delivery A/B test improve conversion?",
    "Which stores have the highest stock-out rate?",
    "Show monthly delivered orders for Koramangala",
]


def _key(question):
    return " ".join(question.lower().strip().rstrip("?").split())


def load_demo_answers():
    """{normalised question: cached result}; empty if the file has not been generated yet."""
    if not DEMO_FILE.exists():
        return {}
    data = json.loads(DEMO_FILE.read_text(encoding="utf-8"))
    return {_key(r["question"]): {**r, "cached": True} for r in data["answers"]}


def cached_answer(question, answers):
    return answers.get(_key(question))
