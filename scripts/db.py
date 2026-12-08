"""Shared database helpers: read .env (if present) and open a psycopg2 connection."""
import os
from pathlib import Path

import psycopg2

ROOT = Path(__file__).resolve().parents[1]


def load_dotenv(path=ROOT / ".env"):
    """Minimal .env reader: KEY=VALUE lines, '#' comments. Real env vars take precedence."""
    if not path.exists():
        return
    for line in path.read_text().splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            key, value = line.split("=", 1)
            os.environ.setdefault(key.strip(), value.strip())


def connect():
    load_dotenv()
    os.environ.setdefault("PGDATABASE", "darkstore_pulse")
    return psycopg2.connect()          # libpq reads PGHOST/PGPORT/PGUSER/PGPASSWORD/PGDATABASE
