"""
Build docs/CLEANING_REPORT.md from the database (run after the cleaning SQL).

    python scripts/build_cleaning_report.py

Every number in the report is read from Postgres at run time:
  - row counts in raw vs core
  - core.dq_log            (issues detected by the cleaning SQL)
  - core.validation_results (checks from 19_validation_checks.sql)
  - deliveries.time_quality distribution
The generator manifest (data/raw/generation_manifest.json) is used only to compare
"planted" vs "detected" counts.
"""
import json
from datetime import date

from db import ROOT, connect

OUT = ROOT / "docs" / "CLEANING_REPORT.md"
MANIFEST = ROOT / "data" / "raw" / "generation_manifest.json"

# (table, raw key expression, core table) — raw keys are counted with COUNT(DISTINCT ...)
TABLES = [
    ("stores", "store_id", "stores"),
    ("categories", "category_id", "categories"),
    ("products", "product_id", "products"),
    ("customers", "customer_id", "customers"),
    ("riders", "rider_id", "riders"),
    ("weather_daily", "weather_date", "weather_daily"),
    ("app_sessions", "session_id", "app_sessions"),
    ("funnel_events", "event_id", "funnel_events"),
    ("orders", "order_id", "orders"),
    ("order_items", "order_item_id", "order_items"),
    ("deliveries", "delivery_id", "deliveries"),
    ("inventory_snapshots", "(snapshot_date, store_id, product_id)", "inventory_snapshots"),
    ("experiments", "experiment_id", "experiments"),
    ("ab_assignments", "(experiment_id, customer_id)", "ab_assignments"),
]

# Which dq_log issue detects which planted issue (manifest wording -> dq_log wording).
PLANTED_TO_DETECTED = {
    ("customers", "inconsistent locality spelling / casing / sub-locality suffix"): "locality not in standard spelling",
    ("customers", "missing acquisition_channel"): "missing acquisition_channel",
    ("customers", "exact duplicate rows"): "exact duplicate rows",
    ("products", "missing unit_cost"): "missing unit_cost",
    ("products", "mrp and selling_price swapped (selling_price > mrp)"): "selling_price greater than mrp (values swapped)",
    ("app_sessions", "inconsistent device_os casing / whitespace"): "device_os casing / whitespace inconsistent",
    ("funnel_events", "exact duplicate rows"): "exact duplicate rows",
    ("orders", "order_ts in DD-MM-YYYY format (legacy POS export)"): "order_ts in DD-MM-YYYY format",
    ("orders", "order_ts defaulted to Unix epoch (1970-01-01 05:30 IST)"): "order_ts is the Unix-epoch default (before 2025)",
    ("orders", "inconsistent payment_method casing / whitespace"): "payment_method casing / whitespace inconsistent",
    ("orders", "missing total_amount"): "missing total_amount",
    ("orders", "exact duplicate rows"): "exact duplicate rows",
    ("order_items", "negative quantity (sign error; line_amount still positive)"): "quantity zero or negative",
    ("order_items", "orphan rows (order_id not in orders)"): "orphan rows (order_id not in orders)",
    ("order_items", "exact duplicate rows"): "exact duplicate rows",
    ("deliveries", "missing delivered_ts for a delivered order (missed scan)"): "delivered order has no delivered_ts (missed scan)",
    ("deliveries", "delivered_ts before picked_up_ts (device clock skew)"): "delivered_ts earlier than picked_up_ts (clock skew)",
    ("deliveries", "absurd duration (rider marked delivered hours later)"): "order-to-door time above 120 minutes",
    ("deliveries", "unknown rider_id 9999 (not in riders)"): "rider_id not found in riders",
    ("inventory_snapshots", "negative closing_qty (sign error)"): "negative closing_qty",
    ("inventory_snapshots", "exact duplicate rows"): "exact duplicate rows",
}


def query(cur, sql):
    cur.execute(sql)
    return cur.fetchall()


def md_table(headers, rows):
    out = ["| " + " | ".join(headers) + " |", "|" + "|".join("---" for _ in headers) + "|"]
    out += ["| " + " | ".join(str(v) for v in r) + " |" for r in rows]
    return "\n".join(out)


def fmt(n):
    return f"{n:,}"


def main():
    manifest = json.loads(MANIFEST.read_text())
    conn = connect()
    cur = conn.cursor()

    # 1. row counts
    count_rows = []
    for raw_t, key, core_t in TABLES:
        raw_n, raw_keys = query(cur, f"SELECT COUNT(*), COUNT(DISTINCT {key}) FROM raw.{raw_t}")[0]
        core_n = query(cur, f"SELECT COUNT(*) FROM core.{core_t}")[0][0]
        count_rows.append((raw_t, fmt(raw_n), fmt(raw_keys), fmt(core_n), fmt(raw_n - core_n)))

    # 2. detected issues
    dq = query(cur, """SELECT sql_file, table_name, issue, rows_affected, action_taken
                       FROM core.dq_log ORDER BY log_id""")
    detected = {(t, issue): n for _, t, issue, n, _ in dq}
    found = [r for r in dq if r[3] > 0]

    # 3. planted vs detected
    pvd_rows, all_match = [], True
    for item in manifest["planted_issues"]:
        key = (item["table"], item["issue"])
        det_issue = PLANTED_TO_DETECTED.get(key)
        det_n = detected.get((item["table"], det_issue)) if det_issue else None
        ok = det_n == item["rows_affected"]
        all_match &= ok
        pvd_rows.append((item["table"], item["issue"], fmt(item["rows_affected"]),
                         "—" if det_n is None else fmt(det_n), "yes" if ok else "**NO**"))

    # 4. delivery time quality
    tq = query(cur, """SELECT time_quality, COUNT(*),
                              ROUND(100.0 * COUNT(*) / SUM(COUNT(*)) OVER (), 2)
                       FROM core.deliveries GROUP BY time_quality ORDER BY COUNT(*) DESC""")

    # 5. validation checks
    checks = query(cur, """SELECT check_id, check_name, expected, actual,
                                  CASE WHEN passed THEN 'PASS' ELSE '**FAIL**' END
                           FROM core.validation_results ORDER BY check_id""")
    n_pass = sum(1 for c in checks if c[4] == "PASS")
    conn.close()

    md = f"""# Data Cleaning & Validation Report

> **Synthetic data.** Every problem below was planted on purpose by `data_generation/dirty.py`
> so that cleaning is a real exercise. Detection and fixes are done in SQL
> (`sql/11_*` … `sql/15_*`); checks are in `sql/19_validation_checks.sql`.
> This file is generated by `scripts/build_cleaning_report.py` from live query results
> (last built {date.today().isoformat()}). Do not edit numbers by hand.

## 1. Summary

- **{len(found)} data-quality issues** detected and fixed or flagged across
  {len({t for _, t, *_ in found})} tables (plus {len(dq) - len(found)} safety-net check(s) that found nothing).
- **Planted vs detected:** {"every planted issue was detected with the exact row count." if all_match
  else "some planted issues were NOT matched exactly — see section 3."}
- **Validation:** {n_pass} of {len(checks)} automated checks pass.
- Nothing is silently deleted: rows removed are exact duplicates or orphans, and each
  removal is logged in `core.dq_log`. Unusable delivery timestamps are **flagged**
  (`deliveries.time_quality`), not dropped, because those orders still count for GMV.

## 2. Row counts: raw → core

"Raw distinct keys" counts unique primary-key values in the raw table; the difference
between raw rows and core rows is duplicates plus dropped orphans.

{md_table(["table", "raw rows", "raw distinct keys", "core rows", "rows removed"], count_rows)}

## 3. Planted vs detected

Planted counts come from the generator manifest; detected counts come from `core.dq_log`,
i.e. from SQL that never looks at the manifest.

{md_table(["table", "planted issue", "planted", "detected", "match"], pvd_rows)}

## 4. Issues found and actions taken (`core.dq_log`)

{md_table(["sql file", "table", "issue", "rows", "action"], dq)}

## 5. Delivery records: usable for SLA analysis?

SLA analyses use only `time_quality = 'valid'`. `not_delivered` = cancelled orders (expected,
not a data problem).

{md_table(["time_quality", "rows", "% of deliveries"], [(t, fmt(n), p) for t, n, p in tq])}

## 6. Validation checks (`core.validation_results`)

{md_table(["#", "check", "expected", "actual", "result"], checks)}

## 7. Judgment calls (and how I would defend them)

| Decision | Why | Alternative considered |
|---|---|---|
| Load raw data as all-`TEXT` | Typed columns would make `COPY` reject bad rows, hiding the problems we need to count. | Clean in pandas before loading — rejected: logic would be hidden outside SQL. |
| Duplicates: keep one row with `ROW_NUMBER()` | Profiling showed duplicates are exact copies (distinct rows = distinct keys), so which copy we keep does not matter. | `SELECT DISTINCT` — same result here, but `ROW_NUMBER` still works if copies ever differ. |
| Localities: alias table + prefix rule, validated against home store | A reviewed alias list is transparent and reusable; the home-store check proves every mapping is right. | Fuzzy matching (Levenshtein) — more magic, harder to defend, needs an extension. |
| Epoch `order_ts` recovered from the `order_placed` event | The funnel event records the same moment; check #6 proves they agree for every other order. | Drop the 25 orders — would lose real revenue. |
| Negative quantity → `line_amount / unit_price` | `line_amount` is positive and consistent, so the sign is the only error. | `ABS(quantity)` — same answer here, but less defensible. |
| Orphan order lines dropped | No order means no store, customer or date — they cannot enter any metric. | Keep in a quarantine table — sensible in production. |
| Bad delivery timestamps flagged, not deleted | Order still happened (GMV); only SLA metrics need to exclude it. | Delete — would understate GMV and orders. |
| 120-minute outlier cutoff | Genuine durations top out under 50 min; corrupted ones start above 6 hours, so any cutoff in between gives the same result. | Statistical rule (e.g. 3×IQR) — fine too, but a business rule is easier to explain. |
| Missing `unit_cost` imputed from category cost ratio | Only 3 SKUs; affects margin estimates, not GMV. Flagged in `dq_log`. | Leave NULL — would drop those SKUs from margin analysis. |
| Missing `acquisition_channel` → `'unknown'` | The channel cannot be inferred from other columns; guessing would bias channel analysis. | Impute the most common channel — rejected (invents data). |

## How to reproduce

```powershell
python data_generation/generate_data.py
python data_generation/load_raw.py
python scripts/run_sql.py --all-cleaning
python scripts/build_cleaning_report.py
```
"""
    OUT.write_text(md, encoding="utf-8")
    print(f"wrote {OUT.relative_to(ROOT)}  |  checks passed: {n_pass}/{len(checks)}  |  "
          f"planted==detected: {all_match}")


if __name__ == "__main__":
    main()
