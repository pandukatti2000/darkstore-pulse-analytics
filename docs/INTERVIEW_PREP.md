# Interview Prep — DarkStore Pulse

> Answers are written in my own voice, the way I would say them in an interview. Numbers come from
> [`docs/results/`](results/) (synthetic data); the SQL file behind each one is named.
> Each answer has a **30-second version** first; the rest is for follow-ups.

---

### 1. Walk me through this project.

**30 seconds:** I built an end-to-end analytics project for a fictional quick-commerce company with 12 dark
stores in Bengaluru. I generated a year of realistic, deliberately messy data with a seeded Python
generator, loaded it into Postgres, cleaned it in SQL, answered seven business questions with SQL
views, and put a Streamlit dashboard on top. The headline findings: only 60.8% of deliveries meet the
10-minute promise, mostly because of the evening last mile; one customer in five drives 56% of GMV; and the
free-delivery A/B test was inconclusive.

**More:** The layers are `raw` (every column TEXT, loaded as-is), `core` (typed, with PK/FK/CHECK
constraints) and `mart` (one view per business question). The dashboard and the results export both read the same
mart views, so every number has exactly one definition.

---

### 2. Why did you generate synthetic data instead of using a Kaggle dataset?

**30 seconds:** Two reasons. Public quick-commerce data with orders, deliveries, inventory, app funnel *and* an
A/B test all linked together doesn't exist. And because I generated it, I know the ground truth, so I can
check whether my analysis actually recovers what's there.

**More:** For example, the generator records the true units lost to stock-outs (10,593). My SQL estimate
recovered only 603 (5.7%). On a real dataset I would never have known how far off that estimate was. I say clearly
everywhere that the data is synthetic, and I describe the findings as "the method recovers the planted pattern",
not as facts about Bengaluru.

---

### 3. How did you clean the data? Give me an example of a judgment call.

**30 seconds:** The generator plants 21 kinds of problems: duplicates, mixed date formats, epoch-default
timestamps, casing variants, swapped MRP/price, negative quantities, orphans, missing or clock-skewed
delivery timestamps. I fixed each one in SQL, logged every action with a row count in `core.dq_log`, and wrote 16
validation checks that all pass. Every planted issue was detected with the exact planted count.

**Judgment call:** When a delivery's timestamps were missing, clock-skewed or implausible, I did **not** delete the delivery. The
order was still delivered and paid for, so deleting it would understate GMV. Instead I added a
`time_quality` flag: revenue metrics use all delivered orders, and SLA metrics use only `time_quality = 'valid'`.
Different questions need different filters on the same row. *(sql/14_clean_deliveries.sql)*

---

### 4. How do you define GMV and AOV, and why that way?

GMV is `SUM(quantity × unit_price)` on **delivered** orders, before discounts and excluding delivery fees,
so it measures what customers bought. Net revenue is reported separately: GMV − discounts − refunds +
delivery fees. AOV is GMV ÷ delivered orders. I left cancelled orders out because nobody paid for them.
The point is less which definition is "right" than writing it down once (`docs/METRICS_GLOSSARY.md`) and using it
everywhere. I also checked in validation that line-item GMV equals the order-header subtotal.
*(sql/21_business_kpis.sql)*

---

### 5. Your stores opened on different dates. How did you compare them fairly?

Total GMV would reward stores just for being older: Koramangala was open 365 days and Hebbal 122. So I ranked
on **GMV per open day**, using each store's own opening date as the denominator. On that measure Koramangala
leads at ₹12,563/day, and the two newest stores are at the bottom because they are still ramping up, which is
expected and not necessarily a problem. I'd be careful about calling them "underperformers" until they have a comparable
number of months behind them. *(mart.kpi_store_scorecard)*

---

### 6. On-time is 60.8%. How did you find out *why* deliveries are late?

**30 seconds:** I split delivery time into three stages: pick-pack, rider wait, and last mile. Then for each store I compared
late orders with on-time orders, stage by stage. Whichever stage grows most when an order is late is the
bottleneck. In all 12 stores it's the last mile: late orders spend 4.0–5.3 extra minutes on the road,
against 0.6–0.8 extra minutes in pick-pack.

**More:** The average stage time alone can mislead, because the biggest stage isn't necessarily the one that *varies*.
Then I cut by hour (39.8% on-time at 7 pm), by store (Electronic City 27.6%, average distance 2.54 km) and by
weather (heavy-rain days 26.7–32.1%). So my recommendation is riders and delivery radius at evening peak, not
warehouse speed. *(sql/22_delivery_sla.sql)*

---

### 7. Explain your cohort retention query.

I define each customer's cohort as the month of their **first delivered order**, using `MIN(order_month)` per customer.
Then for every later order I compute the month number *k* = months between the cohort month and the order
month. Retention at *k* = distinct customers active in month *k* ÷ cohort size. I count *distinct customers*,
not orders, so one heavy user can't inflate it. Month-1 retention is 45.7–54.2% across cohorts. The caveat is
right-censoring: the December cohort has no future months yet, so the triangle is empty on the right, and I don't
compare late cohorts at months they haven't reached. *(sql/23_customer_cohorts.sql)*

---

### 8. Why did you score frequency with fixed thresholds instead of NTILE in RFM?

Most customers have exactly one order. `NTILE(5)` splits rows into equal-sized buckets, so customers with
identical frequency (one order) would land in different scores depending on arbitrary row order. That's not
reproducible and doesn't mean anything. Fixed thresholds (1 / 2 / 3–4 / 5–9 / 10+) give ties the same score. Recency and
monetary are continuous enough for `NTILE`. The result: Champions are 19.3% of customers and 56.3% of
GMV. *(sql/24_rfm_segmentation.sql)*

---

### 9. Walk me through the A/B test and your decision.

**30 seconds:** We tested lowering the free-delivery threshold from ₹199 to ₹149, randomised per customer.
Before looking at results I wrote the ship rule: no sample-ratio mismatch, conversion up significantly at
α = 0.05, and net revenue per user not down more than 2%. The SRM check passed (χ² = 0.04). Conversion went from
72.8% to 74.9%, but p = 0.084, so it failed the primary criterion. Decision: don't ship yet; re-run with
about 7,428 customers per arm.

**More:** I used a two-proportion z-test for conversion (pooled SE for z, unpooled for the CI) and Welch's z for the
revenue means. Net revenue per user was +1.36%, so the guardrail held. The lower fee revenue (−28%) was offset by
slightly more orders. *(sql/26_ab_test_free_delivery.sql, scripts/ab_test_report.py)*

---

### 10. What's the difference between statistical and practical significance here?

Statistical significance asks *could this be luck?* A 2 pp lift this size shows up by chance about 8% of the time
with no real effect, which is above our 5% bar. Practical significance asks *if it's real, does it matter?* A
2 pp conversion lift with no revenue loss would matter to the business. So this isn't a "no effect"
result, it's a "not proven yet" result. The test was under-powered: its minimum detectable effect was 3.3 pp
and we saw 2.0. That's why the recommendation is a bigger test, not "the idea failed".

---

### 11. Why does the unit of analysis matter in your A/B test?

We randomised **customers**, but each customer had about 5.3 sessions. If you treat sessions as the unit, you're
pretending 30,000 sessions are independent when they're really clustered within about 5,700 people. That understates the
standard error. Per session the test says z = 2.72, p = 0.0065, "significant, ship it". Per customer it
says z = 1.73, not significant. I kept the session-level version in the repo as a deliberate anti-pattern
(`mart.ab_naive_session_level`) because it's the most common mistake I've read about in A/B analysis.

---

### 12. How did you estimate lost sales from stock-outs, and how good is the estimate?

You can't observe demand that didn't happen. On each stock-out day I estimated expected sales as the average
daily units sold on in-stock days over the **previous 28 days** (a window function with
`ROWS BETWEEN 28 PRECEDING AND 1 PRECEDING`), and lost units = expected − actually sold. Because I have
ground truth, I checked it: the estimate captures only 5.7% of true lost units. Stock-outs happen on high-demand
days, and an end-of-day snapshot can't see demand after the shelf emptied. So I present ₹54,166 as
a **floor**, not an estimate of the total. I think catching that limitation is the most valuable part of
this analysis. *(sql/27_inventory_health.sql)*

---

### 13. Why do the core logic in SQL and not pandas?

Three reasons. **One source of truth:** the dashboard and the results export read the same mart views, so
a number can't drift between them. **Portability:** SQL runs where the data lives, and any analyst on a team can read and
re-run it. I kept it close to ANSI and flagged Postgres-only functions with a `-- PG-specific:` comment and the
MySQL equivalent. **Reviewability:** each file answers one question and has a header with the business question,
approach, output and caveats. pandas only reshapes query results for charts.

---

### 14. How do you know your numbers are right?

Several layers. PK/FK/CHECK constraints in `core`, so bad rows fail on insert. 16 validation checks on the cleaned
data: business rules like subtotal = sum of line amounts, total = subtotal + fee − discount, one delivery
per order, every `order_placed` event has an order, inventory units sold = units on order lines. Planted-vs-detected
counts for every data issue. A ground-truth comparison where the generator allows it (lost units from stock-outs). Cross-checks between views:
monthly GMV sums to the yearly total. And the README only quotes numbers that are saved in `docs/results/` by
a script, never typed by hand. If someone asks "where does 60.8% come from?", I can point to the file and the
view.

---

### 15. What would you do differently with real data?

- **Expect problems I didn't plant.** My generator only creates the problems I thought of. Real data has
  unknown unknowns: timezone bugs, app-version changes in event logging, silent schema changes. I'd profile
  first (null rates, distributions over time, duplicates by natural key) before writing any analysis.
- **Validate the event data against the ledger.** Funnel events come from the app and orders come from the payment
  system. In reality they disagree, and I'd reconcile them before trusting conversion rates.
- **Treat lost-sales estimation properly.** Use intraday stock data or a demand model with censoring,
  because I've shown an end-of-day snapshot misses most of it.
- **A/B tests:** a pre-registered power calculation *before* launch, CUPED or similar variance reduction
  using pre-period behaviour, and checks for novelty effects over time.
- **Causality.** Store distance and evening peak are correlated with lateness here because I built them in.
  With real data I'd be careful about causal claims and would want an experiment (e.g. extra riders at
  two stores) before recommending spend.
- **Engineering:** schedule the pipeline (e.g. dbt + Airflow), add tests on each model, and make the
  dashboard read from a scheduled extract rather than live views.
