"""Copy the cleaned `core` schema and the `mart` views to Neon (free serverless Postgres).

    python scripts/deploy_to_neon.py --dry-run     # sizes + plan, no connection to Neon
    python scripts/deploy_to_neon.py               # full load (drops and recreates core/mart on Neon)
    python scripts/deploy_to_neon.py --rotate-readonly-password

Needs NEON_DATABASE_URL in .env: the Neon *owner* connection string (direct, not "-pooler").
It is used only from your machine and is never given to the deployed app.

What it does
  1. Recreates schema core on Neon with sql/02_core_tables.sql (same constraints as local).
  2. Streams every core table from local Postgres with COPY (CSV), parents before children (FKs).
  3. Resets identity sequences, recreates the mart views (sql/2x_*.sql), runs ANALYZE.
     The raw layer is not deployed: the app never reads it, and it would use ~185 MB of the
     1 GB free-tier storage.
  4. Creates the darkstore_readonly role (same settings as sql/03) with a random password
     generated here, applies sql/04_readonly_grants.sql, and writes the read-only connection
     string into .env as NEON_READONLY_DATABASE_URL. The password is never printed.
  5. Verifies: row counts match local, and the read-only role cannot write.
"""
import argparse
import secrets
import sys
import tempfile
import time
from pathlib import Path
from urllib.parse import quote, urlsplit, urlunsplit

import psycopg2

from db import ROOT, connect

sys.path.insert(0, str(ROOT))
import settings  # noqa: E402
from assistant.db import connect_with_retry  # noqa: E402

SQL = ROOT / "sql"
ROLE = "darkstore_readonly"
ENV_KEY = "NEON_READONLY_DATABASE_URL"


def core_tables_in_fk_order(cur):
    """Topological order of core tables so parents are loaded before children."""
    cur.execute("""SELECT c.relname FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
                   WHERE n.nspname = 'core' AND c.relkind = 'r'""")
    tables = {r[0] for r in cur.fetchall()}
    cur.execute("""SELECT child.relname, parent.relname
                   FROM pg_constraint k
                   JOIN pg_class child  ON child.oid  = k.conrelid
                   JOIN pg_class parent ON parent.oid = k.confrelid
                   JOIN pg_namespace n  ON n.oid = child.relnamespace
                   WHERE k.contype = 'f' AND n.nspname = 'core'""")
    parents = {t: set() for t in tables}
    for child, parent in cur.fetchall():
        if child != parent:
            parents[child].add(parent)
    order = []
    while parents:
        ready = sorted(t for t, ps in parents.items() if not ps - set(order))
        if not ready:
            raise RuntimeError(f"FK cycle among {sorted(parents)}")
        order += ready
        for t in ready:
            parents.pop(t)
    return order


def sizes(cur):
    cur.execute("""SELECT n.nspname, pg_size_pretty(SUM(pg_total_relation_size(c.oid)))
                   FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
                   WHERE n.nspname IN ('raw', 'core') AND c.relkind = 'r' GROUP BY 1 ORDER BY 1""")
    return dict(cur.fetchall())


def run_file(cur, path):
    cur.execute(path.read_text(encoding="utf-8"))
    print(f"  ran {path.name}")


def set_env_line(key, value, path=ROOT / ".env"):
    """Set KEY=value in .env (replace the line or append). Prints nothing about the value."""
    lines = path.read_text(encoding="utf-8").splitlines() if path.exists() else []
    out, done = [], False
    for line in lines:
        if line.split("=", 1)[0].strip() == key and not line.lstrip().startswith("#"):
            out.append(f"{key}={value}")
            done = True
        else:
            out.append(line)
    if not done:
        out.append(f"{key}={value}")
    path.write_text("\n".join(out) + "\n", encoding="utf-8")


def read_env_line(key, path=ROOT / ".env"):
    """Current value of KEY in .env, read fresh from the file (os.environ may hold an old one)."""
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.split("=", 1)[0].strip() == key and not line.lstrip().startswith("#"):
            return line.split("=", 1)[1].strip()
    return ""


def readonly_url(owner_url, password):
    parts = urlsplit(owner_url)
    host = parts.netloc.rsplit("@", 1)[-1]
    return urlunsplit(parts._replace(netloc=f"{ROLE}:{quote(password, safe='')}@{host}"))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--rotate-readonly-password", action="store_true")
    args = ap.parse_args()

    local = connect()
    lcur = local.cursor()
    order = core_tables_in_fk_order(lcur)
    print(f"Local sizes: {sizes(lcur)} (only core is deployed; mart is views)")
    print(f"Load order ({len(order)} tables): {', '.join(order)}")
    owner_url = settings.get("NEON_DATABASE_URL")
    if args.dry_run:
        print(f"NEON_DATABASE_URL is {'set' if owner_url else 'NOT set'} in .env. Dry run: nothing written.")
        return 0
    owner_url = settings.require("NEON_DATABASE_URL")
    if "-pooler" in urlsplit(owner_url).netloc:
        print("Use the *direct* Neon connection string (host without '-pooler') for loading.")
        return 1

    print("Connecting to Neon (a suspended database can take a few seconds to wake)...")
    neon = connect_with_retry(owner_url)
    ncur = neon.cursor()
    ncur.execute("SELECT current_user, current_database(), current_setting('server_version')")
    user, dbname, version = ncur.fetchone()
    print(f"Neon: database {dbname}, user {user}, Postgres {version}")

    # 1-3. schema, data, views -------------------------------------------------------------
    t0 = time.time()
    ncur.execute("DROP SCHEMA IF EXISTS mart CASCADE; DROP SCHEMA IF EXISTS core CASCADE; CREATE SCHEMA mart;")
    run_file(ncur, SQL / "02_core_tables.sql")
    neon.commit()
    for table in order:
        with tempfile.TemporaryFile() as buf:
            lcur.copy_expert(f"COPY core.{table} TO STDOUT WITH (FORMAT csv)", buf)
            buf.seek(0)
            ncur.copy_expert(f"COPY core.{table} FROM STDIN WITH (FORMAT csv)", buf)
        neon.commit()
        print(f"  copied core.{table} ({ncur.rowcount:,} rows)")
    lcur.execute("""SELECT table_name, column_name FROM information_schema.columns
                    WHERE table_schema = 'core' AND is_identity = 'YES'""")
    for table, col in lcur.fetchall():
        ncur.execute(f"SELECT setval(pg_get_serial_sequence('core.{table}', '{col}'), "
                     f"COALESCE((SELECT MAX({col}) FROM core.{table}), 1))")
    for path in sorted(SQL.glob("2[0-9]_*.sql")):
        run_file(ncur, path)
    neon.commit()
    neon.autocommit = True
    ncur.execute("ANALYZE")
    print(f"Data and views loaded in {time.time() - t0:.0f}s")

    # 4. read-only role ---------------------------------------------------------------------
    ncur.execute("SELECT 1 FROM pg_roles WHERE rolname = %s", (ROLE,))
    exists = ncur.fetchone() is not None
    if not exists or args.rotate_readonly_password:
        password = secrets.token_urlsafe(32)          # ~256 bits; Neon requires strong passwords
        verb = "ALTER" if exists else "CREATE"
        ncur.execute(f"{verb} ROLE {ROLE} WITH LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE "
                     f"CONNECTION LIMIT 10 PASSWORD %s", (password,))
        set_env_line(ENV_KEY, readonly_url(owner_url, password))
        print(f"  {verb.lower()}d role {ROLE}; connection string written to .env as {ENV_KEY}")
    else:
        print(f"  role {ROLE} exists; password unchanged (use --rotate-readonly-password to change it)")
    for setting in ("default_transaction_read_only = on", "statement_timeout = '5s'",
                    "idle_in_transaction_session_timeout = '30s'", "search_path = mart, core"):
        ncur.execute(f"ALTER ROLE {ROLE} SET {setting}")
    ncur.execute(f'GRANT CONNECT ON DATABASE "{dbname}" TO {ROLE}')
    run_file(ncur, SQL / "04_readonly_grants.sql")

    # 5. verify -----------------------------------------------------------------------------
    ro_url = read_env_line(ENV_KEY)
    if not ro_url:
        print(f"{ENV_KEY} is not in .env (role was created elsewhere). Re-run with --rotate-readonly-password.")
        return 1
    ro = connect_with_retry(ro_url)
    rcur = ro.cursor()
    mismatches = 0
    for table in order:
        lcur.execute(f"SELECT COUNT(*) FROM core.{table}")
        rcur.execute(f"SELECT COUNT(*) FROM core.{table}")
        a, b = lcur.fetchone()[0], rcur.fetchone()[0]
        mismatches += a != b
        if a != b:
            print(f"  MISMATCH core.{table}: local {a:,} vs Neon {b:,}")
    rcur.execute("SELECT gmv, delivered_orders FROM mart.kpi_overall")
    print(f"  mart.kpi_overall on Neon (read-only role): {rcur.fetchone()}")
    ro.rollback()
    try:
        rcur.execute("CREATE TABLE mart.should_fail (x int)")
        print("  WARNING: read-only role could create a table!")
        mismatches += 1
    except psycopg2.Error:
        print("  read-only role cannot write: ok")
    ro.close()
    neon.close()
    local.close()
    print("Verification passed." if not mismatches else f"Verification found {mismatches} problem(s).")
    return 1 if mismatches else 0


if __name__ == "__main__":
    sys.exit(main())
