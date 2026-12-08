"""Evaluate the Ask DarkStore assistant on docs/eval/golden_questions.json.

    python scripts/eval_assistant.py --dry-run          # no API calls: shows how many calls a run makes
    python scripts/eval_assistant.py --ids q01,q07      # a few questions
    python scripts/eval_assistant.py                    # full run -> docs/eval/EVAL_RESULTS.md (+ .json)

Metrics
- Execution accuracy (answerable questions): the assistant's result matches the gold SQL's result.
  "Relaxed" match: same number of rows, and every gold column's values (order-insensitive) appear as
  some column of the assistant's result. Extra columns are allowed. Numbers match within 0.05 or 0.1%.
- Refusal correctness: questions marked expected='refuse' must be refused; answerable questions that
  get refused are counted as false refusals (and as execution failures).
- Average latency, LLM/embedding calls, tokens and an estimated cost (prices in assistant/config.py).
- If LangSmith tracing is on (.env LANGCHAIN_TRACING_V2/LANGCHAIN_API_KEY), every question is a trace
  tagged with this eval run, and a "correct" feedback score is attached to each trace.
"""
import argparse
import datetime as dt
import json
import os
import re
import statistics
import sys
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from assistant.config import MAX_REPAIRS, OPENAI_MODEL, PRICE_PER_M, EMBEDDING_MODEL  # noqa: E402

GOLDEN = ROOT / "docs" / "eval" / "golden_questions.json"
OUT_MD = ROOT / "docs" / "eval" / "EVAL_RESULTS.md"
OUT_JSON = ROOT / "docs" / "eval" / "eval_results.json"


# --------------------------------------------------------------------------- result comparison
def _norm(v):
    if v is None:
        return None
    if isinstance(v, (dt.date, dt.datetime)):
        return v.isoformat()[:10]
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        return float(v)
    s = str(v).strip().lower()
    s = re.sub(r"^darkstore pulse ", "", s)          # 'DarkStore Pulse Hebbal' == 'Hebbal'
    if re.fullmatch(r"\d{4}-\d{2}", s):
        s += "-01"
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}[ t].*", s):
        s = s[:10]
    try:
        return float(s)
    except ValueError:
        return s


def _same(a, b):
    if isinstance(a, float) and isinstance(b, float):
        return abs(a - b) <= max(0.05, 0.001 * abs(a))
    return a == b


def _column_matches(gold_col, pred_col):
    key = lambda x: (isinstance(x, str), x if x is not None else "")  # noqa: E731
    g, p = sorted(gold_col, key=key), sorted(pred_col, key=key)
    return len(g) == len(p) and all(_same(x, y) for x, y in zip(g, p))


def results_match(gold_rows, pred_rows):
    if len(gold_rows) != len(pred_rows):
        return False
    if not gold_rows:
        return True
    gold_cols = [[_norm(r[i]) for r in gold_rows] for i in range(len(gold_rows[0]))]
    pred_cols = [[_norm(r[i]) for r in pred_rows] for i in range(len(pred_rows[0]))]
    return all(any(_column_matches(g, p) for p in pred_cols) for g in gold_cols)


# --------------------------------------------------------------------------- planning / cost
def plan(questions):
    answerable = sum(q["expected"] == "answer" for q in questions)
    refuse = len(questions) - answerable
    base_chat = answerable * 3 + refuse * 1          # understand + generate + answer | understand only
    worst_chat = base_chat + answerable * MAX_REPAIRS
    embeds = answerable + 1                          # one per question + one-time document embedding
    return answerable, refuse, base_chat, worst_chat, embeds


def cost_usd(input_tokens, output_tokens, embed_tokens):
    chat = PRICE_PER_M.get(OPENAI_MODEL, PRICE_PER_M["gpt-4o-mini"])
    emb = PRICE_PER_M[EMBEDDING_MODEL]
    return (input_tokens * chat["input"] + output_tokens * chat["output"] + embed_tokens * emb["input"]) / 1e6


# --------------------------------------------------------------------------- run
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--ids", help="comma-separated question ids, e.g. q01,q07")
    args = ap.parse_args()

    questions = json.loads(GOLDEN.read_text(encoding="utf-8"))["questions"]
    if args.ids:
        wanted = set(args.ids.split(","))
        questions = [q for q in questions if q["id"] in wanted]

    answerable, refuse, base_chat, worst_chat, embeds = plan(questions)
    print(f"{len(questions)} questions ({answerable} answerable, {refuse} to refuse), model {OPENAI_MODEL}")
    print(f"Planned API calls: {base_chat} chat calls (up to {worst_chat} if every question needs "
          f"{MAX_REPAIRS} repairs) + about {embeds} embedding calls.")
    if args.dry_run:
        return 0

    from assistant import knowledge
    from assistant.db import connect_readonly, run_query
    from assistant.graph import ask, build_graph

    graph = build_graph()
    eval_run = f"eval-{dt.datetime.now():%Y%m%d-%H%M%S}"
    conn = connect_readonly()
    records = []
    for q in questions:
        r = ask(graph, q["question"], thread_id=f"{eval_run}-{q['id']}",
                metadata={"eval_run": eval_run, "question_id": q["id"], "category": q["category"]},
                run_id=uuid.uuid4())
        refused = not r["in_scope"]
        if q["expected"] == "refuse":
            correct = refused
        elif refused or r["error"]:
            correct = False
        else:
            _, gold_rows = run_query(q["gold_sql"], conn)
            correct = results_match(gold_rows, r["rows"])
        records.append({**{k: q[k] for k in ("id", "question", "category", "difficulty", "expected")},
                        "correct": correct, "refused": refused, "error": r["error"], "attempts": r["attempts"],
                        "latency_s": r["latency_s"], "usage": r["usage"], "sql": r["sql"],
                        "answer": r["answer"], "run_id": r["run_id"]})
        print(f"{'PASS' if correct else 'FAIL'} {q['id']} ({r['latency_s']}s, repairs {r['attempts']}) "
              f"{q['question']}")
    conn.close()

    _log_to_langsmith(records, eval_run)
    summary = _summarise(records, eval_run, knowledge)
    OUT_JSON.write_text(json.dumps({"summary": summary, "records": records}, indent=2, default=str),
                        encoding="utf-8")
    _write_markdown(summary, records)
    print(json.dumps(summary, indent=2))
    return 0


def _summarise(records, eval_run, knowledge):
    ans = [r for r in records if r["expected"] == "answer"]
    ref = [r for r in records if r["expected"] == "refuse"]
    u = lambda key: sum(r["usage"][key] for r in records)  # noqa: E731
    lat = [r["latency_s"] for r in records]
    return {
        "eval_run": eval_run, "model": OPENAI_MODEL, "questions": len(records),
        "execution_accuracy": f"{sum(r['correct'] for r in ans)}/{len(ans)}",
        "execution_accuracy_pct": round(100 * sum(r["correct"] for r in ans) / len(ans), 1) if ans else None,
        "refusal_correctness": f"{sum(r['correct'] for r in ref)}/{len(ref)}",
        "false_refusals": sum(r["refused"] for r in ans),
        "questions_needing_repair": sum(r["attempts"] > 0 for r in records),
        "failed_after_repairs": sum(bool(r["error"]) for r in records),
        "avg_latency_s": round(statistics.mean(lat), 2) if lat else None,
        "max_latency_s": max(lat) if lat else None,
        "llm_calls": u("llm_calls"), "embedding_calls": u("embedding_calls"),
        "input_tokens": u("input_tokens"), "cached_input_tokens": u("cached_input_tokens"),
        "output_tokens": u("output_tokens"), "embedding_tokens": u("embedding_tokens"),
        "est_cost_usd": round(cost_usd(u("input_tokens"), u("output_tokens"), u("embedding_tokens")), 4),
    }


def _log_to_langsmith(records, eval_run):
    if os.environ.get("LANGCHAIN_TRACING_V2", "").lower() != "true" or not os.environ.get("LANGCHAIN_API_KEY"):
        print("LangSmith tracing off: results kept locally only.")
        return
    try:
        from langchain_core.tracers.langchain import wait_for_all_tracers
        from langsmith import Client
        wait_for_all_tracers()                      # make sure every trace is uploaded first
        client = Client()
        for r in records:
            client.create_feedback(r["run_id"], key="correct", score=int(r["correct"]),
                                   comment=f"{eval_run} {r['id']} expected={r['expected']}")
        print(f"LangSmith: {len(records)} traces scored (filter by metadata eval_run = {eval_run}).")
    except Exception as e:                          # never fail the eval because of logging
        print(f"LangSmith logging failed ({type(e).__name__}); local results are still written.")


def _write_markdown(s, records):
    lines = [
        "# Ask DarkStore — evaluation results", "",
        "> Synthetic data. Generated by `scripts/eval_assistant.py` from "
        "[`golden_questions.json`](golden_questions.json); do not edit by hand. "
        f"Run `{s['eval_run']}`, model `{s['model']}`.", "",
        "| metric | value |", "|---|---|",
        f"| Execution accuracy (relaxed result match) | **{s['execution_accuracy']}** ({s['execution_accuracy_pct']}%) |",
        f"| Refusal correctness (should-refuse questions refused) | **{s['refusal_correctness']}** |",
        f"| False refusals (answerable questions refused) | {s['false_refusals']} |",
        f"| Questions that needed a repair / still failed | {s['questions_needing_repair']} / {s['failed_after_repairs']} |",
        f"| Average / max latency | {s['avg_latency_s']} s / {s['max_latency_s']} s |",
        f"| LLM calls / embedding calls | {s['llm_calls']} / {s['embedding_calls']} |",
        f"| Tokens in (cached) / out / embeddings | {s['input_tokens']:,} ({s['cached_input_tokens']:,}) / "
        f"{s['output_tokens']:,} / {s['embedding_tokens']:,} |",
        f"| Estimated cost | ${s['est_cost_usd']} |", "",
        "## Per question", "",
        "| id | difficulty | question | result | repairs | latency (s) |", "|---|---|---|---|---|---|",
    ]
    for r in records:
        res = "pass" if r["correct"] else ("refused" if r["refused"] and r["expected"] == "answer" else "FAIL")
        lines.append(f"| {r['id']} | {r['difficulty']} | {r['question']} | {res} | {r['attempts']} | {r['latency_s']} |")
    fails = [r for r in records if not r["correct"]]
    if fails:
        lines += ["", "## Failures", ""]
        for r in fails:
            lines += [f"### {r['id']}: {r['question']}", "",
                      f"- refused: {r['refused']}; error: {r['error'] or 'none'}",
                      f"- answer: {r['answer']}", "", "```sql", r["sql"] or "-- no SQL", "```", ""]
    OUT_MD.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"Wrote {OUT_MD.relative_to(ROOT)}")


if __name__ == "__main__":
    sys.exit(main())
