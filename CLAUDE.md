# CLAUDE.md — DarkStore Pulse

Project context and working conventions for anyone (human or AI) working in this repo.

## What this project is

**DarkStore Pulse — Quick-Commerce Operations & Growth Analytics (Bengaluru).**
An end-to-end analytics portfolio project for a *fictional* quick-commerce company running
12 dark stores across Bengaluru localities, covering 12 months of operations (calendar 2025).

The owner is a Data Analyst job seeker (B.Tech CSE, M.Tech Data Science) also preparing for
Assistant Professor roles (DBMS/SQL/Python). They must be able to defend every line in an
interview. Treat them as a collaborator, not a spectator.

## Non-negotiables

- **The data is synthetic.** Say so plainly in the README and anywhere results are shown.
  Patterns in the data were *planted* by the generator; analyses *measure* them.
- **Never invent results.** Every number in README/docs must come from an actual query output
  in this repo. If a number is quoted, the SQL file that produced it must be named.
- **Core logic lives in SQL files**, not hidden in pandas. Python is for data generation,
  loading, and presentation (Streamlit). pandas may reshape query results for charts only.
- **Clear over clever.** Readable code, small functions, comments that explain *why*.
- **No unnecessary dependencies.** Current set: pandas, numpy, psycopg2, streamlit, plotly;
  Phase 6 assistant adds langgraph, langchain-core, langchain-openai, langsmith, sqlglot, tiktoken.
  (scipy is not needed; use `math.erf` for normal CDFs.)
- **Reproducible.** The generator is seeded (`SEED` in `data_generation/config.py`);
  re-running it must produce identical CSVs.

## Stack

- Python 3.13, pandas, numpy
- PostgreSQL 18 (local service `postgresql-x64-18`) — database `darkstore_pulse`
  - schema `raw`   : staging tables, every column TEXT, loaded verbatim from CSV (dirty)
  - schema `core`  : typed, cleaned tables with PK/FK constraints (built by cleaning SQL)
  - schema `mart`  : analysis views consumed by the dashboard
- Connection settings come from standard libpq env vars (`PGHOST`, `PGPORT`, `PGUSER`,
  `PGPASSWORD`, `PGDATABASE`), optionally read from a git-ignored `.env` file.
  Never commit credentials. Never print the password.
- Dashboard: Streamlit + Plotly, multi-page (`app/`).

## SQL conventions

- Keep SQL ANSI/standard where possible so it ports to MySQL/Postgres. When a
  Postgres-specific function is unavoidable (e.g. `to_timestamp`, regex), flag it with a
  `-- PG-specific:` comment and note the MySQL equivalent.
- Files in `sql/` are numbered and run in order:
  - `00–09` setup (schemas, raw tables, core tables)
  - `11–15` cleaning, `19` validation checks (`02` + `1x` rerun together)
  - `20–89` analyses (one business question per file); each creates named views in `mart`
    (the dashboard and the assistant read these views, so logic exists once)
  - `90–99` extra dashboard-only mart views, if needed
- Every file starts with a comment header:
  ```sql
  -- =====================================================================
  -- File:      2x_name.sql
  -- Business question: ...
  -- Approach:  ...
  -- Output:    one row per ... ; columns ...
  -- Caveats:   ...
  -- =====================================================================
  ```
- Prefer CTEs over nested subqueries; use window functions where natural
  (RANK, running totals, LAG for retention). lower_snake_case identifiers.
- Timestamps are local Bengaluru time (IST) stored as `TIMESTAMP` (no time zone).
- Money is INR, stored as `NUMERIC(10,2)`.

## Repo layout

```
data_generation/   seeded synthetic data generator + raw loader
data/raw/          generated CSVs (git-ignored; regenerate with the generator)
sql/               numbered SQL files (setup, cleaning, analyses, marts)
app/               Streamlit multi-page dashboard
docs/              schema/ERD, interview prep, SQL practice set + solutions
notebooks/         only if genuinely needed
```

## How we work (phases)

1. Schema + data generator
2. Cleaning & validation report
3. SQL analyses — **before writing each analysis, show the business question and the expected
   output shape first**; the owner may write the query and ask for a review instead.
4. Dashboard
5. Docs (README, INTERVIEW_PREP, SQL_PRACTICE_SET, SQL_SOLUTIONS)

**Stop after each phase**, summarize what was done and what to review, and wait for go-ahead.
Git from the start with small, meaningful commits.

## Commands

```powershell
python data_generation/generate_data.py      # writes data/raw/*.csv + manifest
python data_generation/load_raw.py           # creates DB/schemas, loads raw.* from CSV
python scripts/run_sql.py --all-cleaning     # rebuilds core: 02 + 11..19 (~3 min)
python scripts/build_cleaning_report.py      # writes docs/CLEANING_REPORT.md from DB
python scripts/run_sql.py --all-analyses     # (re)creates mart views from sql/2x_*
python scripts/export_results.py             # writes docs/results/* (evidence for README numbers)
python scripts/check_sql_solutions.py --fill # runs docs/SQL_SOLUTIONS.md blocks, writes Check lines
python scripts/run_sql.py -q "SELECT ..."    # ad-hoc query
python tests/test_sql_guard.py               # offline tests for the assistant's SQL validator
python tests/test_result_checks.py           # offline tests for the empty-result check
python scripts/eval_assistant.py --dry-run   # golden-set eval: shows planned API calls; drop flag to run
python scripts/eval_assistant.py --file docs/eval/holdout_questions.json --out HOLDOUT_RESULTS
python scripts/build_demo_answers.py         # regenerates app/demo_answers.json (uses the API; verified)
python scripts/deploy_to_neon.py --dry-run   # Neon load plan; drop flag to load core+mart + read-only role
```

## Data rules analysts must follow

- SLA / delivery-time metrics: filter `core.deliveries.time_quality = 'valid'`.
- Revenue metrics (GMV, AOV): delivered orders only (`order_status = 'delivered'`),
  regardless of time_quality.
- `core.dq_log` lists every cleaning action; `core.validation_results` every check.
- Metric definitions live in `docs/METRICS_GLOSSARY.md`; README numbers must come from `docs/results/`.
