"""Validate LLM-generated SQL before it reaches the database.

Rules (all must hold):
  1. Exactly one statement, and it parses as Postgres SQL.
  2. It is a query (SELECT / WITH ... SELECT / UNION of SELECTs), nothing else.
  3. No write, DDL, transaction, SET, COPY or SELECT ... INTO anywhere in the tree.
  4. Every table is schema-qualified as core.* or mart.*, or is a CTE defined in the query.
     (So pg_catalog, information_schema and raw.* are rejected.)
  5. No dangerous / system functions (pg_*, set_config, dblink, ...).
  6. A LIMIT is enforced: added if missing, lowered if larger than MAX_ROWS.

The database role is the real safety net (SELECT-only grants, read-only, timeout).
This guard exists so bad SQL is rejected early, with an error message the repair
step can learn from.
"""
from dataclasses import dataclass

import sqlglot
from sqlglot import exp

from assistant.config import ALLOWED_SCHEMAS, MAX_ROWS

# Node types that must never appear. getattr: names differ slightly across sqlglot versions.
_FORBIDDEN = tuple(t for t in (getattr(exp, n, None) for n in (
    "Insert", "Update", "Delete", "Merge", "Create", "Drop", "Alter", "AlterTable",
    "TruncateTable", "Command", "Copy", "Set", "Transaction", "Commit", "Rollback",
    "Grant", "Revoke", "Into", "LoadData", "Use", "Pragma", "Analyze")) if t is not None)

_FORBIDDEN_FUNCS = {"set_config", "current_setting", "dblink", "dblink_exec", "lo_import",
                    "lo_export", "query_to_xml", "copy", "version", "txid_current"}
_QUERY_TYPES = (exp.Select, exp.Union, exp.Intersect, exp.Except)


@dataclass
class GuardResult:
    ok: bool
    sql: str = ""        # the (possibly LIMIT-adjusted) SQL to run
    error: str = ""      # why it was rejected (fed to the repair step)


def _func_name(f):
    if isinstance(f, exp.Anonymous):
        return str(f.name).lower()
    return (f.sql_name() or "").lower()


def check_sql(sql: str) -> GuardResult:
    sql = (sql or "").strip().rstrip(";").strip()
    if not sql:
        return GuardResult(False, error="Empty SQL.")
    try:
        statements = [s for s in sqlglot.parse(sql, read="postgres") if s is not None]
    except sqlglot.errors.ParseError as e:
        return GuardResult(False, error=f"SQL does not parse: {str(e).splitlines()[0]}")
    if len(statements) != 1:
        return GuardResult(False, error=f"Exactly one statement allowed, got {len(statements)}.")
    tree = statements[0]

    if not isinstance(tree, _QUERY_TYPES):
        return GuardResult(False, error=f"Only SELECT queries are allowed (got {tree.key.upper()}).")
    for node in tree.walk():
        if isinstance(node, _FORBIDDEN):
            return GuardResult(False, error=f"Forbidden operation: {node.key.upper()}.")

    cte_names = {c.alias_or_name.lower() for c in tree.find_all(exp.CTE)}
    for t in tree.find_all(exp.Table):
        schema, name = (t.db or "").lower(), (t.name or "").lower()
        if not name:
            return GuardResult(False, error="Table functions in FROM are not allowed.")
        if t.catalog:
            return GuardResult(False, error=f"Cross-database reference not allowed: {t.sql()}.")
        if not schema and name in cte_names:
            continue
        if schema not in ALLOWED_SCHEMAS:
            where = f"{schema}.{name}" if schema else name
            return GuardResult(False, error=f"Table {where} is not allowed. Use schema-qualified "
                                            f"core.<table> or mart.<view> only.")

    for f in tree.find_all(exp.Func):
        name = _func_name(f)
        if name.startswith("pg_") or name in _FORBIDDEN_FUNCS:
            return GuardResult(False, error=f"Function {name}() is not allowed.")

    # Enforce the row cap on the outermost query.
    limit = tree.args.get("limit")
    current = None
    if limit is not None:
        lit = limit.expression if isinstance(limit, exp.Limit) else None
        if isinstance(lit, exp.Literal) and lit.is_int:
            current = int(lit.this)
    if current is None or current > MAX_ROWS:
        tree = tree.limit(MAX_ROWS)
    return GuardResult(True, sql=tree.sql(dialect="postgres", pretty=True))
