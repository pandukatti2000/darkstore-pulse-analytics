-- =====================================================================
-- File:      23_customer_cohorts.sql
-- Business question: Do customers come back after their first order, and
--            is retention getting better or worse for newer customers?
-- Approach:  Classic monthly acquisition-cohort retention table.
--              cohort            = calendar month of a customer's FIRST
--                                  delivered order
--              month_number (k)  = months between the cohort month and the
--                                  month of a later order (0 = cohort month)
--              retention_pct(k)  = customers from the cohort who placed >= 1
--                                  delivered order in month k
--                                  / cohort size * 100
--            Plus an "order gap" view using LAG: days between a customer's
--            consecutive orders - the time-to-next-purchase view of loyalty.
-- Output:    views
--              mart.cohort_retention   one row per cohort_month x month_number
--                                      (78 rows = 12+11+...+1; long format,
--                                      pivoted into a triangle by the dashboard)
--              mart.cohort_order_gaps  one row per cohort_month: median days
--                                      between orders and % of repeat orders
--                                      placed within 7 / 30 days
-- Caveats:   1) Right-censoring: the Dec cohort has only month 0; the Jan
--               cohort has 12 months. Compare cohorts at the SAME k only.
--            2) "Active in month k" counts any order in that month - it is
--               not "ordered in every month up to k" (that would be a stricter,
--               "rolling/unbounded" retention definition).
--            3) Cohorts are by first DELIVERED order, not sign-up date:
--               customers who signed up but never got an order are excluded
--               (they belong in the funnel analysis, not retention).
--            4) Month 0 is always 100% by definition.
-- Portability: DATE_TRUNC / PERCENTILE_CONT / date subtraction are PG-specific
--            (MySQL: DATE_FORMAT, window-based median, DATEDIFF).
-- =====================================================================

CREATE OR REPLACE VIEW mart.cohort_retention AS

-- STEP 1 -- one row per (customer, month in which they had a delivered order).
-- We only need to know WHETHER a customer was active in a month, not how many
-- orders they placed, so DISTINCT collapses multiple orders in a month into one.
-- (mart.delivered_orders is defined in 21_business_kpis.sql and already
--  filters order_status = 'delivered'.)
WITH customer_months AS (
    SELECT DISTINCT
           customer_id,
           order_month                    -- first day of the month, e.g. 2025-03-01
    FROM mart.delivered_orders
),

-- STEP 2 -- each customer's cohort = their earliest active month.
-- MIN over the customer's months gives the month of their first order.
cohorts AS (
    SELECT customer_id,
           MIN(order_month) AS cohort_month
    FROM customer_months
    GROUP BY customer_id
),

-- STEP 3 -- cohort size = number of customers whose first order fell in
-- that month. This is the denominator for every cell in the cohort's row.
cohort_size AS (
    SELECT cohort_month,
           COUNT(*) AS cohort_customers
    FROM cohorts
    GROUP BY cohort_month
),

-- STEP 4 -- attach the cohort to every active month and compute k.
-- k = (year difference * 12) + month difference. Using EXTRACT keeps this
-- portable (works the same in MySQL) and avoids day-of-month surprises that
-- "days between / 30" would cause (e.g. Jan 31 -> Feb 1 is 1 month, not 0).
activity AS (
    SELECT cm.customer_id,
           c.cohort_month,
           (EXTRACT(YEAR  FROM cm.order_month) - EXTRACT(YEAR  FROM c.cohort_month)) * 12
         + (EXTRACT(MONTH FROM cm.order_month) - EXTRACT(MONTH FROM c.cohort_month)) AS month_number
    FROM customer_months cm
    JOIN cohorts c ON c.customer_id = cm.customer_id
),

-- STEP 5 -- count how many customers of each cohort were active at each k.
-- COUNT(DISTINCT ...) is defensive: STEP 1 already made (customer, month)
-- unique, so COUNT(*) would give the same answer.
retained AS (
    SELECT cohort_month,
           month_number,
           COUNT(DISTINCT customer_id) AS active_customers
    FROM activity
    GROUP BY cohort_month, month_number
)

-- STEP 6 -- divide by cohort size. 100.0 (not 100) forces decimal division,
-- otherwise integer / integer would truncate to 0 in many databases.
-- LAG gives the previous k's retention in the same cohort, so the dashboard
-- can show "how much did we lose since last month" (month-to-month decay).
SELECT r.cohort_month,
       CAST(r.month_number AS INTEGER)                                  AS month_number,
       s.cohort_customers,
       r.active_customers,
       ROUND(100.0 * r.active_customers / s.cohort_customers, 1)        AS retention_pct,
       ROUND(100.0 * r.active_customers / s.cohort_customers, 1)
         - LAG(ROUND(100.0 * r.active_customers / s.cohort_customers, 1))
               OVER (PARTITION BY r.cohort_month ORDER BY r.month_number) AS change_vs_prev_month_pp
FROM retained r
JOIN cohort_size s ON s.cohort_month = r.cohort_month;


-- ---------------------------------------------------------------------
-- Order gaps: how long until a customer orders again?
-- ---------------------------------------------------------------------
CREATE OR REPLACE VIEW mart.cohort_order_gaps AS

-- STEP 1 -- for every delivered order, find the same customer's PREVIOUS
-- delivered order with LAG. PARTITION BY customer_id restarts the window for
-- each customer; ORDER BY order_ts makes "previous" mean "earlier in time".
-- The first order of every customer has no previous order -> LAG is NULL.
WITH ordered AS (
    SELECT customer_id,
           order_ts,
           LAG(order_ts) OVER (PARTITION BY customer_id ORDER BY order_ts) AS prev_order_ts,
           MIN(order_month) OVER (PARTITION BY customer_id)               AS cohort_month
    FROM mart.delivered_orders
),

-- STEP 2 -- keep only repeat orders (prev_order_ts IS NOT NULL) and convert
-- the gap to days (fractional, so 0.5 = 12 hours).
gaps AS (
    SELECT cohort_month,
           EXTRACT(EPOCH FROM (order_ts - prev_order_ts)) / 86400.0 AS gap_days   -- PG-specific
    FROM ordered
    WHERE prev_order_ts IS NOT NULL
)

-- STEP 3 -- summarise per cohort. Median is used instead of mean because
-- gaps are right-skewed (a few customers come back after months).
SELECT cohort_month,
       COUNT(*)                                                               AS repeat_orders,
       ROUND(CAST(PERCENTILE_CONT(0.5) WITHIN GROUP (ORDER BY gap_days) AS NUMERIC), 1) AS median_gap_days,
       ROUND(100.0 * SUM(CASE WHEN gap_days <= 7  THEN 1 ELSE 0 END) / COUNT(*), 1) AS pct_within_7d,
       ROUND(100.0 * SUM(CASE WHEN gap_days <= 30 THEN 1 ELSE 0 END) / COUNT(*), 1) AS pct_within_30d
FROM gaps
GROUP BY cohort_month;
