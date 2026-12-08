"""
Run SQL files in order, or a single ad-hoc query.

    python scripts/run_sql.py sql/10_clean_dimensions.sql sql/11_clean_facts.sql
    python scripts/run_sql.py --all-cleaning          # rebuild core: 02_core_tables.sql + every sql/1x_*.sql
    python scripts/run_sql.py --all-analyses          # (re)create mart views: every sql/2x_*.sql
    (both also re-run sql/04_readonly_grants.sql for the assistant's read-only role)
    python scripts/run_sql.py -q "SELECT COUNT(*) FROM core.orders"

Each file runs in its own transaction: if any statement fails, that file is rolled back.
If the last statement of a file returns rows, they are printed.
"""
import argparse
import sys
import time
from pathlib import Path

from db import ROOT, connect


def print_rows(cur, max_rows=60):
    if cur.description is None:
        return
    cols = [d[0] for d in cur.description]
    rows = cur.fetchmany(max_rows)
    widths = [max(len(str(c)), *(len(str(r[i])) for r in rows)) if rows else len(c)
              for i, c in enumerate(cols)]
    print("  ".join(str(c).ljust(w) for c, w in zip(cols, widths)))
    print("  ".join("-" * w for w in widths))
    for r in rows:
        print("  ".join(str(v).ljust(w) for v, w in zip(r, widths)))


def run_file(conn, path):
    t0 = time.time()
    with conn, conn.cursor() as cur:            # one transaction per file
        cur.execute(Path(path).read_text(encoding="utf-8"))
        print(f"ok   {Path(path).name}  ({time.time() - t0:.1f}s)")
        print_rows(cur)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("files", nargs="*")
    ap.add_argument("-q", "--query")
    ap.add_argument("--all-cleaning", action="store_true")
    ap.add_argument("--all-analyses", action="store_true")
    args = ap.parse_args()

    files = list(args.files)
    if args.all_cleaning:
        files += [str(ROOT / "sql" / "02_core_tables.sql")]
        files += sorted(str(p) for p in (ROOT / "sql").glob("1[0-9]_*.sql"))
    if args.all_analyses:
        files += sorted(str(p) for p in (ROOT / "sql").glob("2[0-9]_*.sql"))
    if args.all_cleaning or args.all_analyses:
        # Rebuilding core drops its grants; new mart views have none. Re-grant the assistant's role.
        files += [str(ROOT / "sql" / "04_readonly_grants.sql")]
    conn = connect()
    try:
        if args.query:
            with conn, conn.cursor() as cur:
                cur.execute(args.query)
                print_rows(cur, max_rows=500)
        for f in files:
            run_file(conn, f)
    except Exception as e:
        print(f"FAILED: {e}", file=sys.stderr)
        sys.exit(1)
    finally:
        conn.close()


if __name__ == "__main__":
    main()
