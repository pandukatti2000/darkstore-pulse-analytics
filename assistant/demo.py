"""Demo mode: suggested questions whose answers were computed once, offline, by the real assistant.

The public app serves these from app/demo_answers.json at zero API cost. Regenerate with:
    python scripts/build_demo_answers.py        # ~3 chat calls + 1 embedding call per question
"""
import json

from assistant.config import ROOT

DEMO_FILE = ROOT / "app" / "demo_answers.json"

# (question, reference SQL, check). The builder only saves an answer whose result matches the reference:
# "match" = same rows (relaxed), "contain" = the reference values appear in the result (list questions).
DEMO_CHECKS = [
    ("Which store has the worst on-time delivery rate?",
     "SELECT store_name FROM mart.sla_by_store WHERE worst_rank = 1", "match"),
    ("What was GMV in each month of 2025?",
     "SELECT order_month, gmv FROM mart.kpi_monthly", "match"),
    ("Which hour of the day has the lowest on-time rate?",
     "SELECT order_hour FROM mart.sla_by_hour ORDER BY on_time_pct LIMIT 1", "match"),
    ("What share of GMV comes from Champions?",
     "SELECT pct_gmv FROM mart.rfm_segment_summary WHERE segment = 'Champions'", "match"),
    ("Which funnel step loses the most sessions?",
     "SELECT stage FROM mart.funnel_overall ORDER BY step_drop_off_pct DESC NULLS LAST LIMIT 1", "match"),
    ("Did the free-delivery A/B test improve conversion?",
     "SELECT ci95_low, ci95_high FROM mart.ab_results WHERE metric = 'conversion_rate'", "match"),
    ("Which stores have the highest stock-out rate?",
     "SELECT store_name FROM mart.inv_by_store ORDER BY stockout_rate_pct DESC LIMIT 2", "contain"),
    ("Show monthly delivered orders for Koramangala",
     "SELECT order_month, delivered_orders FROM mart.kpi_store_month WHERE store_name ILIKE '%Koramangala%'", "match"),
]
DEMO_QUESTIONS = [q for q, _, _ in DEMO_CHECKS]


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
