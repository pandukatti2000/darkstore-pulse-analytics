"""Pre-compute the demo answers served by the public app (app/demo_answers.json).

    python scripts/build_demo_answers.py --dry-run     # list questions and planned API calls
    python scripts/build_demo_answers.py               # uses the OpenAI key in .env

Runs the real assistant (read-only role) once per question and stores the answer, SQL and result
rows. Commit the JSON: the deployed app then answers these questions with no API calls.
"""
import argparse
import datetime as dt
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from assistant.config import OPENAI_MODEL  # noqa: E402
from assistant.demo import DEMO_FILE, DEMO_QUESTIONS  # noqa: E402


def jsonable(v):
    if isinstance(v, (dt.date, dt.datetime)):
        return v.isoformat()[:10] if isinstance(v, dt.datetime) and v.time() == dt.time() else v.isoformat()
    return v


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()
    print(f"{len(DEMO_QUESTIONS)} demo questions, model {OPENAI_MODEL}: about {3 * len(DEMO_QUESTIONS)} chat "
          f"calls (more if a query needs repair) + {len(DEMO_QUESTIONS)} embedding calls.")
    if args.dry_run:
        return 0

    from assistant.graph import ask, build_graph
    graph = build_graph()
    answers, failed = [], 0
    for i, q in enumerate(DEMO_QUESTIONS):
        r = ask(graph, q, thread_id=f"demo-{i}", metadata={"source": "build_demo_answers"})
        ok = r["in_scope"] and not r["error"] and r["rows"]
        failed += not ok
        print(f"{'ok  ' if ok else 'FAIL'} {q} ({r['latency_s']}s)")
        answers.append({k: r[k] for k in ("question", "answer", "sql", "notes", "columns", "steps", "sources")}
                       | {"rows": [[jsonable(v) for v in row] for row in r["rows"]], "latency_s": r["latency_s"]})
    DEMO_FILE.write_text(json.dumps({
        "note": "Synthetic data. Pre-computed by scripts/build_demo_answers.py; served by the public app "
                "without API calls.",
        "generated_at": dt.date.today().isoformat(), "model": OPENAI_MODEL, "answers": answers},
        indent=2), encoding="utf-8")
    print(f"Wrote {DEMO_FILE.relative_to(ROOT)} ({len(answers) - failed}/{len(answers)} ok)")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
