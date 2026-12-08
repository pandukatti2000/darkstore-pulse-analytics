"""Pre-compute the demo answers served by the public app (app/demo_answers.json).

    python scripts/build_demo_answers.py --dry-run     # list questions and planned API calls
    python scripts/build_demo_answers.py               # uses the OpenAI key in .env

Runs the real assistant (read-only role) for each question in assistant/demo.py and checks the
result against that question's reference SQL. An answer is saved only if it matches; otherwise the
question is retried (fresh conversation) up to MAX_TRIES times. If any question still fails, nothing
is written, so a wrong cached answer can never reach the public app. Review the answers' wording
before committing the JSON.
"""
import argparse
import datetime as dt
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.stdout.reconfigure(encoding="utf-8")   # answers contain ₹ and arrows; Windows consoles default to cp1252
sys.path.insert(0, str(ROOT))

from assistant.config import OPENAI_MODEL  # noqa: E402
from assistant.demo import DEMO_CHECKS, DEMO_FILE  # noqa: E402

MAX_TRIES = 3


def jsonable(v):
    if isinstance(v, dt.datetime):
        return v.isoformat()
    if isinstance(v, dt.date):
        return v.isoformat()
    return v


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()
    n = len(DEMO_CHECKS)
    print(f"{n} demo questions, model {OPENAI_MODEL}: about {3 * n} chat calls (up to {3 * n * MAX_TRIES} "
          f"with retries/repairs) + {n} embedding calls.")
    if args.dry_run:
        return 0

    from assistant.db import connect_readonly, run_query
    from assistant.evaluation import results_contain, results_match
    from assistant.graph import ask, build_graph
    graph, conn = build_graph(), connect_readonly()
    answers, failed = [], []
    for i, (q, gold_sql, mode) in enumerate(DEMO_CHECKS):
        _, gold = run_query(gold_sql, conn)
        check = results_match if mode == "match" else results_contain
        for attempt in range(1, MAX_TRIES + 1):
            r = ask(graph, q, thread_id=f"demo-{i}-{attempt}", metadata={"source": "build_demo_answers"})
            ok = bool(r["in_scope"] and r["rows"] and not r["error"] and check(gold, r["rows"]))
            print(f"{'ok  ' if ok else 'miss'} try {attempt}: {q} ({r['latency_s']}s)")
            if ok:
                break
        if not ok:
            failed.append(q)
            continue
        answers.append({k: r[k] for k in ("question", "answer", "sql", "notes", "columns", "steps", "sources")}
                       | {"rows": [[jsonable(v) for v in row] for row in r["rows"]], "latency_s": r["latency_s"],
                          "verified_against": gold_sql})
    conn.close()
    if failed:
        print(f"Not written: {len(failed)} question(s) never matched their reference SQL: {failed}")
        return 1
    DEMO_FILE.write_text(json.dumps({
        "note": "Synthetic data. Pre-computed by scripts/build_demo_answers.py and verified against reference "
                "SQL; served by the public app without API calls.",
        "generated_at": dt.date.today().isoformat(), "model": OPENAI_MODEL, "answers": answers},
        indent=2), encoding="utf-8")
    print(f"Wrote {DEMO_FILE.relative_to(ROOT)} ({n}/{n} verified)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
