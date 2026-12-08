"""
Data access for the dashboard.

The dashboard only READS the mart views built by sql/2x_*.sql. It does not
re-implement metric logic: if a number looks wrong, fix the SQL, not the page.
Results are cached for 10 minutes so page switches are instant.

Connection: READONLY_DATABASE_URL (the darkstore_readonly role) whenever it is set, which is
always the case in deployment. Only a local checkout without that role falls back to the admin
PG* settings, and even then the session is read-only.
"""
import sys
from pathlib import Path

import pandas as pd
import psycopg2
import psycopg2.extensions as pgext
import streamlit as st

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))
import settings  # noqa: E402  (.env locally, Streamlit secrets when deployed)
from assistant.db import connect_with_retry  # noqa: E402

_STALE = (psycopg2.OperationalError, psycopg2.InterfaceError)


@st.cache_resource(show_spinner="Connecting to the database… a free-tier database that was asleep "
                                "can take up to ~30 seconds to wake.")
def _conn():
    url = settings.get("READONLY_DATABASE_URL")
    if url:
        conn = connect_with_retry(url)
    else:                                   # local development before sql/03 has been run
        from db import connect
        conn = connect()
    conn.set_session(readonly=True, autocommit=True)   # the dashboard never writes
    # Return NUMERIC as float (psycopg2 default is Decimal, which Plotly handles poorly).
    numeric_as_float = pgext.new_type(pgext.DECIMAL.values, "NUMERIC_AS_FLOAT",
                                      lambda v, cur: float(v) if v is not None else None)
    pgext.register_type(numeric_as_float, conn)
    return conn


def with_cursor(fn):
    """Call fn(cursor). If the cached connection went stale (the database suspended while idle,
    or the network dropped it), reconnect once and retry."""
    for attempt in (1, 2):
        conn = _conn()
        try:
            if conn.closed:
                raise psycopg2.InterfaceError("connection closed")
            with conn.cursor() as cur:
                return fn(cur)
        except _STALE:
            _conn.clear()
            if attempt == 2:
                raise


@st.cache_data(ttl=600, show_spinner=False)
def query(sql: str, params: tuple | None = None) -> pd.DataFrame:
    """Run a SELECT and return a DataFrame. Use %s placeholders + params for filters."""
    def run(cur):
        cur.execute(sql, params)
        cols = [d[0] for d in cur.description]
        return pd.DataFrame(cur.fetchall(), columns=cols)
    return with_cursor(run)
