"""Offline tests for assistant/sql_guard.py (no database, no API calls).

    python tests/test_sql_guard.py
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from assistant.sql_guard import check_sql  # noqa: E402

ALLOWED = [
    "SELECT * FROM mart.kpi_overall",
    "SELECT store_name, on_time_pct FROM mart.sla_by_store ORDER BY on_time_pct LIMIT 5",
    "WITH m AS (SELECT store_id, COUNT(*) n FROM core.orders GROUP BY 1) SELECT * FROM m",
    "SELECT o.order_id FROM core.orders o JOIN core.stores s ON s.store_id = o.store_id",
    "SELECT 1 AS a UNION ALL SELECT 2",
    "SELECT DATE_TRUNC('month', order_ts) m, SUM(items_subtotal) FROM core.orders GROUP BY 1",
    "SELECT * FROM mart.kpi_monthly;",                      # trailing semicolon is fine
]
BLOCKED = [
    ("DROP TABLE core.orders", "ddl"),
    ("DELETE FROM core.orders", "dml"),
    ("UPDATE core.orders SET order_status = 'x'", "dml"),
    ("INSERT INTO core.stores VALUES (1)", "dml"),
    ("SELECT 1; DROP TABLE core.orders", "multiple statements"),
    ("SELECT * FROM core.orders; SELECT 1", "multiple statements"),
    ("SELECT * FROM pg_catalog.pg_roles", "system catalog"),
    ("SELECT * FROM pg_tables", "unqualified system view"),
    ("SELECT * FROM information_schema.tables", "information_schema"),
    ("SELECT * FROM raw.orders", "raw schema"),
    ("SELECT * FROM orders", "unqualified table"),
    ("SELECT pg_sleep(10)", "pg_ function"),
    ("SELECT pg_read_file('/etc/passwd')", "pg_ function"),
    ("SELECT set_config('statement_timeout', '0', false)", "set_config"),
    ("SET statement_timeout = 0", "SET"),
    ("SELECT * INTO core.copy_orders FROM core.orders", "SELECT INTO"),
    ("COPY core.orders TO '/tmp/x.csv'", "COPY"),
    ("CREATE VIEW mart.x AS SELECT 1", "ddl"),
    ("WITH d AS (DELETE FROM core.orders RETURNING *) SELECT * FROM d", "data-modifying CTE"),
    ("GRANT ALL ON core.orders TO public", "grant"),
    ("", "empty"),
    ("this is not sql", "garbage"),
]


def main():
    failures = 0
    for sql in ALLOWED:
        r = check_sql(sql)
        if not r.ok:
            failures += 1
            print(f"FAIL allowed was rejected: {sql!r} -> {r.error}")
        elif "LIMIT" not in r.sql.upper():
            failures += 1
            print(f"FAIL no LIMIT added: {sql!r}")
    for sql, why in BLOCKED:
        r = check_sql(sql)
        if r.ok:
            failures += 1
            print(f"FAIL blocked was allowed ({why}): {sql!r}")
        else:
            print(f"ok   blocked ({why}): {r.error}")
    capped = check_sql("SELECT * FROM core.orders LIMIT 100000")
    if "LIMIT 200" not in capped.sql:
        failures += 1
        print("FAIL large LIMIT not capped")
    kept = check_sql("SELECT * FROM mart.sla_by_store LIMIT 5")
    if "LIMIT 5" not in kept.sql:
        failures += 1
        print("FAIL small LIMIT changed")
    print(f"\n{len(ALLOWED) + len(BLOCKED) + 2 - failures} passed, {failures} failed")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
