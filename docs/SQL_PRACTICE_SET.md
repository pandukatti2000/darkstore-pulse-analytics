# SQL Practice Set — DarkStore Pulse

> 25 exercises on a realistic quick-commerce schema (synthetic data), graded **Easy (8) → Medium (10) → Hard (7)**.
> Written for analyst interview prep and for teaching a DBMS/SQL course. Solutions with explanations:
> [`SQL_SOLUTIONS.md`](SQL_SOLUTIONS.md), where each one shows a **Check** line (row count and first row)
> so you can compare your result.

## Before you start

- Use the cleaned schema **`core`** (see [`SCHEMA.md`](SCHEMA.md) for the ERD and columns).
- **Revenue questions:** delivered orders only, `core.orders.order_status = 'delivered'`. GMV = `items_subtotal`
  (or `SUM(order_items.line_amount)`), before discounts and excluding delivery fees.
- **Delivery-time questions:** `core.deliveries.time_quality = 'valid'` only. Delivery time =
  `delivered_ts − orders.order_ts`; "on time" = 10 minutes or less.
- Tables you will use most: `stores`, `products`, `categories`, `customers`, `riders`, `orders`,
  `order_items`, `deliveries`, `funnel_events`, `inventory_snapshots`, `weather_daily`.
- Run your answer with `python scripts/run_sql.py -q "SELECT ..."`.

| # | Level | Topic |
|---|---|---|
| E1–E8 | Easy | `SELECT`, `WHERE`, `ORDER BY`, `GROUP BY`, simple joins, `CASE`, `COALESCE` |
| M1–M10 | Medium | multi-table joins, anti-joins, `HAVING`, CTEs, `LAG`, `ROW_NUMBER`, `RANK`, running totals |
| H1–H7 | Hard | median, cohorts, moving averages, gaps-and-islands, funnel from raw events, Pareto |

---

## Easy

**E1. Stores opened after Q1.**
List the name, locality and opening date of every store that opened on or after 1 April 2025, oldest first.
*Output:* one row per store — `store_name, locality, opened_date`.

**E2. Orders by status.**
How many orders are there per `order_status`, and what % of all orders is each?
*Output:* `order_status, orders, pct_of_orders`. *Hint:* a window function over an aggregate gives the grand total.

**E3. Deepest discounts.**
Show the 10 products with the largest discount from MRP, as a percentage of MRP (1 decimal).
*Output:* `product_name, mrp, selling_price, discount_pct`.

**E4. GMV by payment method.**
For delivered orders, show the number of orders and the GMV for each payment method, highest GMV first.
*Output:* `payment_method, delivered_orders, gmv`.

**E5. Customers by acquisition channel.**
Count customers per acquisition channel. Show missing channels as `'unknown'` rather than dropping them.
*Output:* `channel, customers`.

**E6. Rainy days per month.**
For each month of 2025, count rainy days (rainfall ≥ 2.5 mm) and heavy-rain days (`is_heavy_rain`).
*Output:* 12 rows — `month_no, rainy_days, heavy_rain_days`.

**E7. Rider fleet per store.**
For each store, show how many riders use each vehicle type as **columns**, plus a total.
*Output:* `store_name, <one column per vehicle type>, total_riders`. *Hint:* first look at
`SELECT DISTINCT vehicle_type FROM core.riders`.

**E8. Category price profile.**
Per category: number of products, number of perishable products, and average selling price (2 decimals).
*Output:* `category_name, products, perishable_products, avg_selling_price`, most expensive category first.

---

## Medium

**M1. Best-selling products.**
Top 5 products by units sold on delivered orders, with their GMV.
*Output:* `product_name, units_sold, gmv`.

**M2. Signed up, never received an order.**
How many customers have **no** delivered order at all? (Customers with only cancelled orders count.)
*Output:* one number. *Hint:* anti-join; watch out for `NOT IN` with NULLs.

**M3. Stores with a high cancel rate.**
List stores whose cancel rate (cancelled ÷ all orders) is above 2%.
*Output:* `store_name, orders, cancelled, cancel_rate_pct`.

**M4. Month-on-month GMV growth.**
Monthly delivered GMV for 2025 with the previous month's GMV and the % growth.
*Output:* 12 rows — `order_month, gmv, prev_gmv, mom_growth_pct`. January's growth should be NULL.

**M5. On-time rate by store.**
For each store, the number of valid deliveries and the % delivered within 10 minutes, worst store first.
*Output:* `store_name, deliveries, on_time_pct`.

**M6. Where do customers place their first order?**
For each customer find their first delivered order; then count first orders per store.
*Output:* `store_name, first_orders`. *Hint:* make sure each customer has exactly one "first" row.

**M7. Orders by daypart.**
Bucket delivered orders by hour into morning (6–11), afternoon (12–16), evening (17–22) and night (23–5).
Show orders, % of orders and AOV per bucket.
*Output:* 4 rows — `daypart, orders, pct_orders, aov`.

**M8. Does rain slow deliveries?**
Classify each day as `heavy_rain`, `rain` (≥ 2.5 mm) or `dry` and compare average delivery minutes and
on-time %.
*Output:* 3 rows — `day_type, deliveries, avg_minutes, on_time_pct`.

**M9. Top 3 products in each category.**
By delivered GMV, the top 3 products within every category (ties share a rank).
*Output:* `category_name, rnk, product_name, gmv`.

**M10. Cumulative GMV per store.**
Monthly GMV per store with a running total that restarts for each store.
*Output:* `store_name, order_month, gmv, cumulative_gmv`.

---

## Hard

**H1. Typical time between orders.**
For consecutive delivered orders by the same customer: how many gaps are there, what is the **median** gap
in days, and what % of gaps are within 7 and within 30 days?
*Output:* one row — `repeat_orders, median_gap_days, pct_within_7d, pct_within_30d`. *Why median?*

**H2. Month-1 retention by cohort.**
Cohort = month of a customer's first delivered order. For each cohort (January–November), what % of
customers placed a delivered order in the **next** calendar month?
*Output:* `cohort_month, cohort_size, active_month_1, m1_retention_pct`. *Why exclude December?*

**H3. 7-day moving average of orders.**
Compute daily delivered orders and their 7-day trailing moving average; show the 5 days with the highest
moving average.
*Output:* `order_date, orders, ma_7d`. *What would break if some days had no orders?*

**H4. Longest stock-out streak.**
A stock-out day is a store × product × day with `closing_qty = 0`. Find the 5 longest runs of
**consecutive** stock-out days.
*Output:* `store_name, product_name, start_date, end_date, days`. *Hint:* gaps and islands.

**H5. Funnel from raw events.**
From `funnel_events` alone, count sessions that reached each stage (a stage counts once per session) and
compute step conversions and overall session conversion.
*Output:* one row — stage counts and `view_to_cart_pct, cart_to_checkout_pct, checkout_to_order_pct,
session_conversion_pct`.

**H6. Busiest rider per store.**
For each store, the rider with the most delivered orders and their share of that store's deliveries.
*Output:* `store_name, rider_id, deliveries, pct_of_store`.

**H7. Pareto: how few customers make half of GMV?**
Rank customers by delivered GMV. What is the smallest number of top customers whose GMV adds up to at
least 50% of the total, and what % of ordering customers is that?
*Output:* one row — `customers_needed, ordering_customers, pct_of_customers`.

---

### For instructors

- E-level questions fit a first SQL lab; M-level covers joins, aggregation and introductory window
  functions; H-level matches analyst interview "SQL round" difficulty.
- Several Hard answers can be cross-checked against the project's own views (H2 ↔ `mart.cohort_retention`,
  H5 ↔ `mart.funnel_overall`). That's a good habit to teach: reconcile two independent queries.
- Discussion prompts: NULL handling in `NOT IN` (M2), `ROW_NUMBER` vs `RANK` (M6, M9), `ROWS` vs `RANGE`
  frames (M10, H3), right-censoring (H2).
