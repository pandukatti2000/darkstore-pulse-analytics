-- =====================================================================
-- File:      21_business_kpis.sql
-- Business question: How fast is DarkStore Pulse growing, and which
--            stores drive GMV, order volume and repeat business?
-- Approach:  Metric definitions (agreed, see docs/METRICS_GLOSSARY.md):
--              GMV          = SUM(quantity * unit_price) on delivered orders,
--                             before discounts, excluding delivery fees
--                             (= SUM(items_subtotal); validation check #8
--                             proves the two are identical)
--              Net revenue  = GMV - discounts - refunds + delivery fees
--                             (no refunds exist in this dataset -> 0)
--              AOV          = GMV / delivered orders
--              Repeat rate  = % of ordering customers with >= 2 delivered orders
--              Ordered again within 30 days = for each customer's first
--                             delivered order in a month, did they place
--                             another delivered order within 30 days?
--            Window functions: LAG for month-over-month growth, running SUM
--            for cumulative GMV, LEAD for "next order", RANK for store ranks.
-- Output:    views
--              mart.kpi_overall          1 row  (full-year headline numbers)
--              mart.kpi_monthly          12 rows (one per month)
--              mart.kpi_store_scorecard  12 rows (one per store)
--              mart.kpi_store_month      one row per store x month open
-- Caveats:   Stores opened on different dates, so compare stores on
--            per-day rates, not totals. December's 30-day re-order rate is
--            NULL: an order placed after 1 Dec cannot have a full 30-day window.
--            Each store serves exactly one locality, so "by locality" = "by store".
-- Portability: DATE_TRUNC and date - date arithmetic are PG-specific
--            (MySQL: DATE_FORMAT(ts, '%Y-%m-01'), DATEDIFF(d1, d2)).
-- =====================================================================

-- ---------------------------------------------------------------------
-- Building block: one row per delivered order with the money split out.
-- ---------------------------------------------------------------------
CREATE OR REPLACE VIEW mart.delivered_orders AS
SELECT o.order_id,
       o.customer_id,
       o.store_id,
       o.order_ts,
       CAST(DATE_TRUNC('month', o.order_ts) AS DATE)          AS order_month,   -- PG-specific
       o.items_subtotal                                         AS gmv,
       o.discount_amount,
       o.delivery_fee,
       0.00                                                     AS refund_amount, -- no refunds in source
       o.items_subtotal - o.discount_amount + o.delivery_fee    AS net_revenue
FROM core.orders o
WHERE o.order_status = 'delivered';

-- ---------------------------------------------------------------------
-- Full-year headline numbers.
-- ---------------------------------------------------------------------
CREATE OR REPLACE VIEW mart.kpi_overall AS
WITH per_customer AS (
    SELECT customer_id, COUNT(*) AS orders
    FROM mart.delivered_orders
    GROUP BY customer_id
)
SELECT (SELECT COUNT(*) FROM mart.delivered_orders)                         AS delivered_orders,
       (SELECT COUNT(*) FROM core.orders WHERE order_status = 'cancelled')  AS cancelled_orders,
       (SELECT SUM(gmv) FROM mart.delivered_orders)                         AS gmv,
       (SELECT SUM(discount_amount) FROM mart.delivered_orders)             AS discounts,
       (SELECT SUM(delivery_fee) FROM mart.delivered_orders)                AS delivery_fees,
       (SELECT SUM(net_revenue) FROM mart.delivered_orders)                 AS net_revenue,
       (SELECT ROUND(SUM(gmv) / COUNT(*), 2) FROM mart.delivered_orders)    AS aov,
       (SELECT ROUND(COUNT(*) / 365.0, 1) FROM mart.delivered_orders)       AS orders_per_day,
       COUNT(*)                                                             AS ordering_customers,
       ROUND(100.0 * SUM(CASE WHEN orders >= 2 THEN 1 ELSE 0 END) / COUNT(*), 1) AS repeat_rate_pct
FROM per_customer;

-- ---------------------------------------------------------------------
-- Monthly trend.
-- ---------------------------------------------------------------------
CREATE OR REPLACE VIEW mart.kpi_monthly AS
WITH next_order AS (
    -- LEAD looks one row ahead within each customer's timeline of delivered orders.
    SELECT d.*,
           LEAD(order_ts) OVER (PARTITION BY customer_id ORDER BY order_ts) AS next_order_ts,
           ROW_NUMBER()   OVER (PARTITION BY customer_id, order_month ORDER BY order_ts) AS nth_in_month
    FROM mart.delivered_orders d
),
reorder AS (
    -- one row per customer per month: their first order that month
    SELECT order_month,
           COUNT(*) AS customers,
           SUM(CASE WHEN next_order_ts <= order_ts + INTERVAL '30' DAY THEN 1 ELSE 0 END) AS reordered_30d
    FROM next_order
    WHERE nth_in_month = 1
    GROUP BY order_month
),
first_order AS (
    SELECT customer_id, MIN(order_month) AS first_month
    FROM mart.delivered_orders
    GROUP BY customer_id
),
cancelled AS (
    SELECT CAST(DATE_TRUNC('month', order_ts) AS DATE) AS order_month, COUNT(*) AS cancelled_orders
    FROM core.orders
    WHERE order_status = 'cancelled'
    GROUP BY 1
),
monthly AS (
    SELECT d.order_month,
           COUNT(*)                       AS delivered_orders,
           SUM(d.gmv)                     AS gmv,
           SUM(d.discount_amount)         AS discounts,
           SUM(d.delivery_fee)            AS delivery_fees,
           SUM(d.net_revenue)             AS net_revenue,
           COUNT(DISTINCT d.customer_id)  AS active_customers
    FROM mart.delivered_orders d
    GROUP BY d.order_month
)
SELECT m.order_month,
       m.delivered_orders,
       c.cancelled_orders,
       ROUND(m.delivered_orders * 1.0
             / EXTRACT(DAY FROM (m.order_month + INTERVAL '1' MONTH - INTERVAL '1' DAY)), 1) AS orders_per_day,
       m.gmv,
       m.discounts,
       m.delivery_fees,
       m.net_revenue,
       ROUND(m.gmv / m.delivered_orders, 2)                                  AS aov,
       m.active_customers,
       (SELECT COUNT(*) FROM first_order f WHERE f.first_month = m.order_month) AS new_customers,
       ROUND(100.0 * (m.gmv - LAG(m.gmv) OVER (ORDER BY m.order_month))
             / LAG(m.gmv) OVER (ORDER BY m.order_month), 1)                  AS gmv_mom_growth_pct,
       SUM(m.gmv) OVER (ORDER BY m.order_month
                        ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW)    AS cumulative_gmv,
       CASE WHEN m.order_month < DATE '2025-12-01'
            THEN ROUND(100.0 * r.reordered_30d / r.customers, 1) END          AS ordered_again_30d_pct
FROM monthly m
JOIN reorder r        ON r.order_month = m.order_month
LEFT JOIN cancelled c ON c.order_month = m.order_month;

-- ---------------------------------------------------------------------
-- Store scorecard.
-- ---------------------------------------------------------------------
CREATE OR REPLACE VIEW mart.kpi_store_scorecard AS
WITH store_orders AS (
    SELECT store_id,
           COUNT(*)                     AS delivered_orders,
           SUM(gmv)                     AS gmv,
           SUM(net_revenue)             AS net_revenue,
           COUNT(DISTINCT customer_id)  AS customers
    FROM mart.delivered_orders
    GROUP BY store_id
),
store_repeat AS (
    SELECT store_id,
           ROUND(100.0 * SUM(CASE WHEN n >= 2 THEN 1 ELSE 0 END) / COUNT(*), 1) AS repeat_rate_pct
    FROM (SELECT store_id, customer_id, COUNT(*) AS n
          FROM mart.delivered_orders GROUP BY store_id, customer_id) x
    GROUP BY store_id
),
store_cancel AS (
    SELECT store_id,
           ROUND(100.0 * SUM(CASE WHEN order_status = 'cancelled' THEN 1 ELSE 0 END) / COUNT(*), 2)
               AS cancel_rate_pct
    FROM core.orders
    GROUP BY store_id
)
SELECT s.store_id,
       s.store_name,
       s.locality,
       s.opened_date,
       (DATE '2025-12-31' - s.opened_date) + 1                          AS days_open,   -- PG-specific
       so.delivered_orders,
       ROUND(so.delivered_orders * 1.0 / ((DATE '2025-12-31' - s.opened_date) + 1), 1) AS orders_per_open_day,
       so.gmv,
       ROUND(so.gmv / ((DATE '2025-12-31' - s.opened_date) + 1), 0)     AS gmv_per_open_day,
       so.net_revenue,
       ROUND(so.gmv / so.delivered_orders, 2)                           AS aov,
       so.customers,
       sr.repeat_rate_pct,
       sc.cancel_rate_pct,
       RANK() OVER (ORDER BY so.gmv DESC)                               AS gmv_rank,
       RANK() OVER (ORDER BY so.gmv * 1.0 / ((DATE '2025-12-31' - s.opened_date) + 1) DESC)
                                                                        AS gmv_per_day_rank
FROM core.stores s
JOIN store_orders so ON so.store_id = s.store_id
JOIN store_repeat sr ON sr.store_id = s.store_id
JOIN store_cancel sc ON sc.store_id = s.store_id;

-- ---------------------------------------------------------------------
-- Store x month (input for a heatmap).
-- ---------------------------------------------------------------------
CREATE OR REPLACE VIEW mart.kpi_store_month AS
SELECT s.store_id,
       s.store_name,
       d.order_month,
       COUNT(*)                          AS delivered_orders,
       SUM(d.gmv)                        AS gmv,
       ROUND(SUM(d.gmv) / COUNT(*), 2)   AS aov
FROM mart.delivered_orders d
JOIN core.stores s ON s.store_id = d.store_id
GROUP BY s.store_id, s.store_name, d.order_month;
