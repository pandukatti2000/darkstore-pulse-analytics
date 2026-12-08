"""Admin database connection for the loaders and SQL runner (local only; never used by the deployed app)."""
import os
import sys
from pathlib import Path

import psycopg2

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from settings import load_dotenv  # noqa: E402,F401  (shared .env reader; re-exported)


def connect():
    load_dotenv()
    os.environ.setdefault("PGDATABASE", "darkstore_pulse")
    return psycopg2.connect()          # libpq reads PGHOST/PGPORT/PGUSER/PGPASSWORD/PGDATABASE
