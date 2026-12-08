"""
Load data/raw/*.csv into PostgreSQL schema `raw`, exactly as exported (no cleaning).

Run from the repo root:
    python data_generation/load_raw.py

Connection uses standard libpq environment variables (PGHOST, PGPORT, PGUSER,
PGPASSWORD, PGDATABASE). If a .env file exists in the repo root, its values are used
for any variable not already set. The target database is created if it is missing.

Steps:
    1. create database darkstore_pulse (if needed)
    2. run sql/00_create_schemas.sql, sql/01_raw_tables.sql, sql/02_core_tables.sql
    3. COPY each CSV into raw.<table>
    4. print row counts and compare them with the generator manifest
"""
import json
import os
from pathlib import Path

import psycopg2
from psycopg2 import sql

ROOT = Path(__file__).resolve().parents[1]
RAW_DIR = ROOT / "data" / "raw"
SQL_DIR = ROOT / "sql"
SETUP_FILES = ["00_create_schemas.sql", "01_raw_tables.sql", "02_core_tables.sql"]
TABLES = ["stores", "categories", "products", "customers", "riders", "weather_daily",
          "app_sessions", "funnel_events", "orders", "order_items", "deliveries",
          "inventory_snapshots", "experiments", "ab_assignments"]


def load_dotenv(path=ROOT / ".env"):
    """Minimal .env reader: KEY=VALUE lines, '#' comments. Does not override real env vars."""
    if not path.exists():
        return
    for line in path.read_text().splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            key, value = line.split("=", 1)
            os.environ.setdefault(key.strip(), value.strip())


def ensure_database(dbname):
    conn = psycopg2.connect(dbname="postgres")
    conn.autocommit = True                      # CREATE DATABASE cannot run in a transaction
    with conn.cursor() as cur:
        cur.execute("SELECT 1 FROM pg_database WHERE datname = %s", (dbname,))
        if cur.fetchone() is None:
            cur.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(dbname)))
            print(f"created database {dbname}")
    conn.close()


def main():
    load_dotenv()
    dbname = os.environ.setdefault("PGDATABASE", "darkstore_pulse")
    ensure_database(dbname)

    manifest = json.loads((RAW_DIR / "generation_manifest.json").read_text())
    expected = manifest["rows_in_raw_csv"]

    with psycopg2.connect(dbname=dbname) as conn, conn.cursor() as cur:
        for f in SETUP_FILES:
            cur.execute((SQL_DIR / f).read_text())
            print(f"ran {f}")
        print(f"\n{'table':22}{'loaded':>10}{'expected':>10}")
        for t in TABLES:
            csv_path = RAW_DIR / f"{t}.csv"
            with open(csv_path, encoding="utf-8") as fh:
                header = fh.readline().strip().split(",")
                fh.seek(0)
                copy = sql.SQL("COPY raw.{} ({}) FROM STDIN WITH (FORMAT csv, HEADER true)").format(
                    sql.Identifier(t), sql.SQL(", ").join(map(sql.Identifier, header)))
                cur.copy_expert(copy.as_string(conn), fh)
            cur.execute(sql.SQL("SELECT COUNT(*) FROM raw.{}").format(sql.Identifier(t)))
            n = cur.fetchone()[0]
            flag = "" if n == expected[t] else "  <-- MISMATCH"
            print(f"{t:22}{n:>10,}{expected[t]:>10,}{flag}")
    conn.close()


if __name__ == "__main__":
    main()
