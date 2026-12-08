"""Run every SQL block in docs/SQL_SOLUTIONS.md and report what it returns.

Each exercise heading looks like "### M4. ..." and is followed by one ```sql block.
Queries run inside a READ ONLY transaction, so a solution can never change data.

    python scripts/check_sql_solutions.py          # run all, print a summary per exercise
    python scripts/check_sql_solutions.py --fill   # also write the "**Check:**" lines into the doc

--fill replaces a placeholder (CHECK_M4) or an existing "**Check:** ..." line, so the numbers in
the doc always come from an actual run.
"""
import re
import sys

from db import ROOT, connect

DOC = ROOT / "docs" / "SQL_SOLUTIONS.md"
BLOCK = re.compile(r"^### (\w+)\. .*?```sql\n(.*?)```", re.S | re.M)
CHECK_LINE = r"^\*\*Check:\*\* .*$"


def fmt(v):
    if v is None:
        return "NULL"
    if isinstance(v, float):
        return f"{v:,.2f}"
    return str(v)


def summarise(cols, rows):
    """'N rows; first row: col=val, ...' (kept short enough for one line)."""
    first = ", ".join(f"{c}={fmt(v)}" for c, v in zip(cols, rows[0])) if rows else "(none)"
    return f"{len(rows)} row(s); first row: {first}"


def main(fill):
    text = DOC.read_text(encoding="utf-8")
    results, failed = {}, 0
    with connect() as conn, conn.cursor() as cur:
        for ex_id, sql in BLOCK.findall(text):
            try:
                cur.execute("BEGIN READ ONLY")
                cur.execute(sql)
                cols = [d[0] for d in cur.description]
                results[ex_id] = summarise(cols, cur.fetchall())
                cur.execute("ROLLBACK")
                print(f"OK   {ex_id}: {results[ex_id]}")
            except Exception as exc:                      # report and keep going
                conn.rollback()
                failed += 1
                print(f"FAIL {ex_id}: {exc}".strip())
    print(f"\n{len(results)} passed, {failed} failed")

    if fill and not failed:
        for ex_id, summary in results.items():
            line = f"**Check:** {summary}"
            text = text.replace(f"**Check:** CHECK_{ex_id}", line)
            # replace an existing Check line that follows this exercise's heading
            text = re.sub(rf"(^### {ex_id}\. .*?){CHECK_LINE}", lambda m: m.group(1) + line,
                          text, count=1, flags=re.S | re.M)
        DOC.write_text(text, encoding="utf-8")
        print(f"Wrote Check lines to {DOC.relative_to(ROOT)}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main("--fill" in sys.argv))
