-- =====================================================================
-- File:      27_inventory_health.sql
-- Business question: How often do products go out of stock, how much
--            revenue does that cost us, and how much cash sits in dead stock?
-- Approach:  Stock-out day  = store x product x day with closing_qty = 0.
--            Stock-out rate = stock-out days / store-product-days observed.
--            Lost sales cannot be observed (customers simply could not buy),
--            so they are ESTIMATED:
--              expected_units = average daily units sold on IN-STOCK days for
--                               the same store x product over the previous
--                               28 days (window frame; stock-out days are
--                               excluded because their sales are capped)
--              lost_units     = max(expected_units - sold_qty, 0) on stock-out days
--              lost_revenue   = lost_units x selling_price
--            Dead stock = store x product with stock on hand on 31 Dec but
--            zero units sold in the last 60 days of the year; valued at cost.
-- Output:    views
--              mart.inv_daily            one row per store x product x day
--              mart.inv_by_store         12 rows
--              mart.inv_by_category      12 rows
--              mart.inv_by_month         12 rows
--              mart.inv_top_lost_skus    top 15 store x product by lost revenue
--              mart.inv_dead_stock       one row per dead store x product
-- Caveats:   Snapshots are end-of-day: an item that sold out at 23:50 counts
--            the same as one that sold out at 09:00. The 28-day average lags
--            demand spikes (Diwali), so festival losses are UNDER-estimated.
--            The generator recorded true lost units, so this estimate can be
--            checked against ground truth (scripts/export_results.py) - a
--            luxury real analysts do not have.
-- Portability: GREATEST is supported by PG and MySQL (not strict ANSI).
-- =====================================================================

CREATE OR REPLACE VIEW mart.inv_daily AS
WITH with_expected AS (
    SELECT i.*,
           CASE WHEN i.closing_qty = 0 THEN 1 ELSE 0 END                 AS is_stockout,
           -- AVG ignores NULLs, so the CASE keeps only in-stock days in the average.
           AVG(CASE WHEN i.closing_qty > 0 THEN i.sold_qty END) OVER (
               PARTITION BY i.store_id, i.product_id
               ORDER BY i.snapshot_date
               ROWS BETWEEN 28 PRECEDING AND 1 PRECEDING)                 AS expected_units
    FROM core.inventory_snapshots i
)
SELECT w.snapshot_date,
       CAST(DATE_TRUNC('month', w.snapshot_date) AS DATE)                AS snapshot_month,  -- PG-specific
       w.store_id,
       w.product_id,
       p.category_id,
       w.opening_qty, w.received_qty, w.sold_qty, w.closing_qty,
       w.is_stockout,
       w.expected_units,
       CASE WHEN w.is_stockout = 1
            THEN GREATEST(COALESCE(w.expected_units, 0) - w.sold_qty, 0) ELSE 0 END AS lost_units_est,
       CASE WHEN w.is_stockout = 1
            THEN GREATEST(COALESCE(w.expected_units, 0) - w.sold_qty, 0) * p.selling_price ELSE 0 END
                                                                         AS lost_revenue_est,
       w.sold_qty * p.selling_price                                      AS sales_value
FROM with_expected w
JOIN core.products p ON p.product_id = w.product_id;

CREATE OR REPLACE VIEW mart.inv_by_store AS
SELECT s.store_id,
       s.store_name,
       COUNT(*)                                                      AS store_product_days,
       SUM(d.is_stockout)                                            AS stockout_days,
       ROUND(100.0 * SUM(d.is_stockout) / COUNT(*), 2)               AS stockout_rate_pct,
       ROUND(SUM(d.lost_units_est), 0)                               AS lost_units_est,
       ROUND(SUM(d.lost_revenue_est), 0)                             AS lost_revenue_est,
       ROUND(100.0 * SUM(d.lost_revenue_est) / SUM(d.sales_value), 2) AS lost_revenue_pct_of_sales,
       RANK() OVER (ORDER BY SUM(d.is_stockout) * 1.0 / COUNT(*) DESC) AS worst_rank
FROM mart.inv_daily d
JOIN core.stores s ON s.store_id = d.store_id
GROUP BY s.store_id, s.store_name;

CREATE OR REPLACE VIEW mart.inv_by_category AS
SELECT c.category_name,
       ROUND(100.0 * SUM(d.is_stockout) / COUNT(*), 2)               AS stockout_rate_pct,
       ROUND(SUM(d.lost_revenue_est), 0)                             AS lost_revenue_est,
       ROUND(100.0 * SUM(d.lost_revenue_est) / SUM(d.sales_value), 2) AS lost_revenue_pct_of_sales
FROM mart.inv_daily d
JOIN core.categories c ON c.category_id = d.category_id
GROUP BY c.category_name;

CREATE OR REPLACE VIEW mart.inv_by_month AS
SELECT snapshot_month,
       ROUND(100.0 * SUM(is_stockout) / COUNT(*), 2)                 AS stockout_rate_pct,
       ROUND(SUM(lost_units_est), 0)                                 AS lost_units_est,
       ROUND(SUM(lost_revenue_est), 0)                               AS lost_revenue_est
FROM mart.inv_daily
GROUP BY snapshot_month;

CREATE OR REPLACE VIEW mart.inv_top_lost_skus AS
WITH sku AS (
    SELECT d.store_id, d.product_id,
           SUM(d.is_stockout)                AS stockout_days,
           ROUND(SUM(d.lost_revenue_est), 0) AS lost_revenue_est
    FROM mart.inv_daily d
    GROUP BY d.store_id, d.product_id
)
SELECT s.store_name, p.product_name, sku.stockout_days, sku.lost_revenue_est, sku.rnk
FROM (SELECT sku.*, RANK() OVER (ORDER BY lost_revenue_est DESC) AS rnk FROM sku) sku
JOIN core.stores s   ON s.store_id = sku.store_id
JOIN core.products p ON p.product_id = sku.product_id
WHERE sku.rnk <= 15;

CREATE OR REPLACE VIEW mart.inv_dead_stock AS
WITH last_60 AS (
    SELECT store_id, product_id, SUM(sold_qty) AS units_sold_60d
    FROM core.inventory_snapshots
    WHERE snapshot_date > DATE '2025-12-31' - INTERVAL '60' DAY
    GROUP BY store_id, product_id
),
year_end AS (
    SELECT store_id, product_id, closing_qty
    FROM core.inventory_snapshots
    WHERE snapshot_date = DATE '2025-12-31'
)
SELECT s.store_name,
       p.product_name,
       c.category_name,
       y.closing_qty                         AS units_on_hand,
       ROUND(y.closing_qty * p.unit_cost, 2) AS stock_value_at_cost
FROM year_end y
JOIN last_60 l         ON l.store_id = y.store_id AND l.product_id = y.product_id
JOIN core.stores s     ON s.store_id = y.store_id
JOIN core.products p   ON p.product_id = y.product_id
JOIN core.categories c ON c.category_id = p.category_id
WHERE l.units_sold_60d = 0
  AND y.closing_qty > 0;
