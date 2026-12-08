# SQL Solutions — DarkStore Pulse practice set

> Solutions to [`SQL_PRACTICE_SET.md`](SQL_PRACTICE_SET.md). Try each exercise first.
> All queries run on the cleaned `core` schema (synthetic data). Every block below is executed by
> `python scripts/check_sql_solutions.py`, and the **Check** line under each one is copied from
> that run, so you can compare your answer. Postgres-only syntax is marked `-- PG-specific:` with the
> MySQL equivalent.

Remember the two data rules: revenue uses `order_status = 'delivered'`, and delivery-time questions
use `time_quality = 'valid'`.

---

## Easy

### E1. Stores opened after Q1

```sql
SELECT store_name, locality, opened_date
FROM core.stores
WHERE opened_date >= DATE '2025-04-01'
ORDER BY opened_date;
```
Simple filter + sort. `DATE '2025-04-01'` is a standard SQL date literal.

**Check:** 4 row(s); first row: store_name=DarkStore Pulse JP Nagar, locality=JP Nagar, opened_date=2025-04-01