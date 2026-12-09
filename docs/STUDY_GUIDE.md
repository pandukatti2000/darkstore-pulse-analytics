# Study guide — DarkStore Pulse

> How to learn this repo well enough to defend every line. Read the phases in order: each one builds on
> the one before. After each phase, answer the self-check questions **out loud, without looking**, then
> check yourself against the file named in *Where to check*. If you can't answer one, reread that file.

Time needed: about 2 hours per phase on a first pass.

---

## Phase 1 — Schema and synthetic data

**Read, in order**
1. [`docs/SCHEMA.md`](SCHEMA.md): the ERD and what each table means.
2. [`data_generation/config.py`](../data_generation/config.py): `SEED`, stores, dates, and every planted pattern's parameters.
3. [`data_generation/generate_data.py`](../data_generation/generate_data.py): how orders, deliveries, sessions and stock are produced.
4. [`data_generation/dirty.py`](../data_generation/dirty.py): the data-quality problems injected on purpose.
5. [`sql/00`–`02`](../sql/): the three schemas (`raw`, `core`, `mart`) and why `raw` is all TEXT.

**Self-check**
1. Why is every `raw` column TEXT, and what would go wrong if `raw` were typed?
2. Name three patterns the generator plants and the analysis file that later measures each.
3. How would you prove that re-running the generator gives identical CSVs?

*Where to check:* `sql/01_raw_tables.sql` header; `config.py` vs `docs/METRICS_GLOSSARY.md`; the manifest the generator writes.

---

## Phase 2 — Cleaning and validation

**Read, in order**
1. [`docs/CLEANING_REPORT.md`](CLEANING_REPORT.md): what was fixed, with counts.
2. [`sql/11`–`15`](../sql/): one cleaning file per area; read the comment headers first.
3. [`sql/19_validation_checks.sql`](../sql/19_validation_checks.sql): the checks and what "pass" means.
4. `core.dq_log` and `core.validation_results` in the database (`python scripts/run_sql.py -q "..."`).

**Self-check**
1. Give one cleaning judgment call (e.g. a duplicate, an impossible timestamp, a locality alias): what did you
   do, and what was the alternative?
2. Why does `core.deliveries` keep bad-time rows with `time_quality` instead of deleting them? Which metrics use
   them and which don't?
3. What is the difference between `dq_log` and `validation_results`?

*Where to check:* `CLEANING_REPORT.md`; `sql/14_clean_deliveries.sql`; the "Data rules" section of `CLAUDE.md`.

---

## Phase 3 — SQL analyses

**Read, in order**
1. [`docs/METRICS_GLOSSARY.md`](METRICS_GLOSSARY.md): every metric's definition and its source file.
2. `sql/21` → `27`, one business question each (`28` is a helper: store zones from coordinates). For every file: read the header, predict the output shape,
   then read the query.
3. [`docs/results/`](results/): the saved outputs that the README quotes.

**Self-check**
1. Why is store performance ranked on GMV per open day and not total GMV?
2. Walk through the cohort retention query: how is the cohort defined, how is month number computed, and why
   are late cohorts right-censored?
3. In the A/B test, why is the unit of analysis the user and not the session? What does
   `mart.ab_naive_session_level` show?

*Where to check:* `sql/21_business_kpis.sql`, `sql/23_customer_cohorts.sql`, `sql/26_ab_test_free_delivery.sql`;
INTERVIEW_PREP questions 5, 7 and 11.

---

## Phase 4 — Dashboard

**Read, in order**
1. [`app/Home.py`](../app/Home.py), then [`app/lib/data.py`](../app/lib/data.py) (connection, caching, reconnect).
2. Any two pages in `app/pages/`, e.g. `2_Delivery_SLA.py` and `5_AB_Test.py`.
3. `app/lib/ui.py` and `app/lib/theme.py`: shared chart and layout helpers.

**Self-check**
1. Why does the dashboard read only `mart` views instead of computing metrics in pandas?
2. What does `st.cache_resource` cache here, and what happens when Neon closes an idle connection?
3. Where does the A/B page's confidence interval come from: SQL or Python, and why?

*Where to check:* `CLAUDE.md` ("Core logic lives in SQL"); `app/lib/data.py` (`with_cursor`); `scripts/ab_test_report.py`.

---

## Phase 5 — Documentation and SQL practice

**Read, in order**
1. [`README.md`](../README.md) sections 1–4: problem, data, insights, recommendations.
2. [`docs/INTERVIEW_PREP.md`](INTERVIEW_PREP.md) questions 1–15.
3. [`docs/SQL_PRACTICE_SET.md`](SQL_PRACTICE_SET.md): solve at least E1–E4, M2, M6 and H2 yourself before opening
   [`SQL_SOLUTIONS.md`](SQL_SOLUTIONS.md).

**Self-check**
1. Pick any number in the README. Which file in `docs/results/` and which SQL file produced it?
2. Why is `NOT IN` dangerous in M2, and what do you use instead?
3. `ROW_NUMBER` vs `RANK`: which does M6 need and which does M9 need, and why?

*Where to check:* the citation next to the README number; `SQL_SOLUTIONS.md` M2, M6, M9.

---

## Phase 6 — Ask DarkStore (GenAI assistant)

**Read, in order**
1. README section 6 (architecture diagram and safety table).
2. [`assistant/sql_guard.py`](../assistant/sql_guard.py), then [`tests/test_sql_guard.py`](../tests/test_sql_guard.py).
3. [`sql/03_readonly_role.sql`](../sql/03_readonly_role.sql) and [`sql/04_readonly_grants.sql`](../sql/04_readonly_grants.sql).
4. [`assistant/graph.py`](../assistant/graph.py): the state, each node, the routing functions, `result_warning`.
5. [`assistant/prompts.py`](../assistant/prompts.py) and [`assistant/knowledge.py`](../assistant/knowledge.py): prompts, schema context, retrieval.
6. [`docs/eval/README.md`](eval/README.md), then `scripts/eval_assistant.py` and `assistant/evaluation.py`.
7. INTERVIEW_PREP questions 16–25.

**Self-check**
1. Trace "Which store had the worst on-time rate?" through every node. What is in the state after each one?
2. If the SQL guard had a bug and let `DROP TABLE core.orders` through, what would stop it?
3. Why is the held-out score more trustworthy than the golden score? Name one final failure case and the
   check that would have caught it.

*Where to check:* `graph.py` `build_graph()`; `sql/03` + `04`; `docs/eval/README.md` "Failure cases".

---

## Phase 7 — Deployment

**Read, in order**
1. [`docs/DEPLOYMENT.md`](DEPLOYMENT.md): architecture, where secrets live, redeploying.
2. [`settings.py`](../settings.py): one config module for `.env` locally and `st.secrets` when deployed.
3. [`scripts/deploy_to_neon.py`](../scripts/deploy_to_neon.py): load order, `COPY`, the read-only role on Neon.
4. [`assistant/db.py`](../assistant/db.py) (`connect_with_retry`) and the caps in `app/pages/8_Ask_DarkStore.py`.
5. [`assistant/demo.py`](../assistant/demo.py) and `scripts/build_demo_answers.py`: cached, verified demo answers.

**Self-check**
1. Why are tables loaded in foreign-key order, and why must identity sequences be reset after `COPY`?
2. What happens when a visitor opens the app after a quiet day, step by step, and what makes it survive the wait?
3. List every layer that limits OpenAI spend on the public app, and say which one still works if the app
   restarts every hour.

*Where to check:* `deploy_to_neon.py` (`topological order`, `setval`); `assistant/db.py`; INTERVIEW_PREP question 23.
