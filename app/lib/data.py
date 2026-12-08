"""
Data access for the dashboard.

The dashboard only READS the mart views built by sql/2x_*.sql. It does not
re-implement metric logic: if a number looks wrong, fix the SQL, not the page.
Results are cached for 10 minutes so page switches are instant.
"""
import sys
from pathlib import Path

import pandas as pd
import psycopg2.extensions as pgext
import streamlit as st

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
from db import connect  # noqa: E402  (scripts/db.py reads .env)


@st.cache_resource
def _conn():
    conn = connect()
    conn.set_session(readonly=True, autocommit=True)   # the dashboard never writes
    # Return NUMERIC as float (psycopg2 default is Decimal, which Plotly handles poorly).
    numeric_as_float = pgext.new_type(pgext.DECIMAL.values, "NUMERIC_AS_FLOAT",
                                      lambda v, cur: float(v) if v is not None else None)
    pgext.register_type(numeric_as_float, conn)
    return conn


@st.cache_data(ttl=600, show_spinner=False)
def query(sql: str, params: tuple | None = None) -> pd.DataFrame:
    """Run a SELECT and return a DataFrame. Use %s placeholders + params for filters."""
    conn = _conn()
    if conn.closed:
        _conn.clear()
        conn = _conn()
    with conn.cursor() as cur:
        cur.execute(sql, params)
        cols = [d[0] for d in cur.description]
        df = pd.DataFrame(cur.fetchall(), columns=cols)
    return df
