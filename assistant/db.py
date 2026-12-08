"""Run validated SQL as the read-only role. The assistant never uses the admin connection."""
import decimal
import time

import psycopg2
import psycopg2.extensions

from assistant.config import MAX_ROWS, STATEMENT_TIMEOUT_MS, require

# NUMERIC -> float, so results serialise cleanly to JSON / pandas.
_DEC2FLOAT = psycopg2.extensions.new_type(
    psycopg2.extensions.DECIMAL.values, "DEC2FLOAT",
    lambda v, cur: float(v) if v is not None else None)


def connect_with_retry(dsn, attempts=4, first_wait=1.5):
    """Connect, retrying with back-off. A suspended serverless Postgres (Neon) can take a few
    seconds to wake, and the first attempt may time out."""
    for i in range(attempts):
        try:
            return psycopg2.connect(dsn, connect_timeout=10, application_name="darkstore_pulse")
        except psycopg2.OperationalError:
            if i == attempts - 1:
                raise
            time.sleep(first_wait * 2 ** i)        # 1.5 s, 3 s, 6 s


def connect_readonly():
    conn = connect_with_retry(require("READONLY_DATABASE_URL"))
    psycopg2.extensions.register_type(_DEC2FLOAT, conn)
    conn.set_session(readonly=True, autocommit=False)
    return conn


def run_query(sql, conn=None):
    """Execute one SELECT; return (columns, rows). Always rolls back (nothing to commit anyway)."""
    own = conn is None
    conn = conn or connect_readonly()
    try:
        with conn.cursor() as cur:
            cur.execute(f"SET LOCAL statement_timeout = {int(STATEMENT_TIMEOUT_MS)}")
            cur.execute(sql)
            cols = [d[0] for d in cur.description]
            rows = cur.fetchmany(MAX_ROWS)
        rows = [tuple(float(v) if isinstance(v, decimal.Decimal) else v for v in r) for r in rows]
        return cols, rows
    finally:
        if not conn.closed:
            conn.rollback()
        if own:
            conn.close()
