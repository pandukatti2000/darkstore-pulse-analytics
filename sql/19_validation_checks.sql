-- =====================================================================
-- File:      19_validation_checks.sql
-- Business question: After cleaning, is the core schema internally
--            consistent — can analysts trust it without re-checking?
-- Approach:  Each check is one query that counts violations (or a value)
--            and records expected vs actual in core.validation_results.
--            Constraints in 02_core_tables.sql already guarantee keys,
--            FKs, non-negative amounts and balanced inventory; these checks
--            cover cross-table business rules that constraints cannot express.
-- Output:    one row per check: check_id, check_name, expected, actual, passed
-- Caveats:   A passing check proves consistency, not truth: e.g. imputed
--            unit_cost is consistent but still an estimate.
-- =====================================================================

-- ---- standardisation -------------------------------------------------
INSERT INTO core.validation_results
SELECT 1, 'Distinct customer localities = number of stores', '12', CAST(n AS VARCHAR(50)), n = 12
FROM (SELECT COUNT(DISTINCT locality) AS n FROM core.customers) x;

INSERT INTO core.validation_results
SELECT 2, 'Customers whose locality differs from their home store locality', '0', CAST(n AS VARCHAR(50)), n = 0
FROM (SELECT COUNT(*) AS n
      FROM core.customers c JOIN core.stores s ON s.store_id = c.home_store_id
      WHERE c.locality <> s.locality) x;

INSERT INTO core.validation_results
SELECT 3, 'Distinct device_os values', '2', CAST(n AS VARCHAR(50)), n = 2
FROM (SELECT COUNT(DISTINCT device_os) AS n FROM core.app_sessions) x;

INSERT INTO core.validation_results
SELECT 4, 'Distinct payment_method values', '4', CAST(n AS VARCHAR(50)), n = 4
FROM (SELECT COUNT(DISTINCT payment_method) AS n FROM core.orders) x;

-- ---- orders ------------------------------------------------------------
INSERT INTO core.validation_results
SELECT 5, 'Orders with order_ts outside calendar 2025', '0', CAST(n AS VARCHAR(50)), n = 0
FROM (SELECT COUNT(*) AS n FROM core.orders
      WHERE order_ts < TIMESTAMP '2025-01-01 00:00:00'
         OR order_ts >= TIMESTAMP '2026-01-01 00:00:00') x;

INSERT INTO core.validation_results
SELECT 6, 'Orders whose order_ts differs from the order_placed funnel event', '0', CAST(n AS VARCHAR(50)), n = 0
FROM (SELECT COUNT(*) AS n
      FROM core.orders o
      LEFT JOIN core.funnel_events e
             ON e.session_id = o.session_id AND e.event_type = 'order_placed'
      WHERE e.event_ts IS NULL OR e.event_ts <> o.order_ts) x;

INSERT INTO core.validation_results
SELECT 7, 'order_placed events with no matching order', '0', CAST(n AS VARCHAR(50)), n = 0
FROM (SELECT COUNT(*) AS n
      FROM core.funnel_events e
      WHERE e.event_type = 'order_placed'
        AND NOT EXISTS (SELECT 1 FROM core.orders o WHERE o.session_id = e.session_id)) x;

INSERT INTO core.validation_results
SELECT 8, 'Orders whose items_subtotal <> SUM(order_items.line_amount)', '0', CAST(n AS VARCHAR(50)), n = 0
FROM (SELECT COUNT(*) AS n
      FROM core.orders o
      LEFT JOIN (SELECT order_id, SUM(line_amount) AS items_total
                 FROM core.order_items GROUP BY order_id) i ON i.order_id = o.order_id
      WHERE i.items_total IS NULL OR i.items_total <> o.items_subtotal) x;

INSERT INTO core.validation_results
SELECT 9, 'Orders whose total_amount <> subtotal + fee - discount', '0', CAST(n AS VARCHAR(50)), n = 0
FROM (SELECT COUNT(*) AS n FROM core.orders
      WHERE total_amount <> items_subtotal + delivery_fee - discount_amount) x;

INSERT INTO core.validation_results
SELECT 10, 'Order lines whose unit_price <> product selling_price', '0', CAST(n AS VARCHAR(50)), n = 0
FROM (SELECT COUNT(*) AS n
      FROM core.order_items oi JOIN core.products p ON p.product_id = oi.product_id
      WHERE oi.unit_price <> p.selling_price) x;

INSERT INTO core.validation_results
SELECT 11, 'Order lines whose line_amount <> quantity x unit_price', '0', CAST(n AS VARCHAR(50)), n = 0
FROM (SELECT COUNT(*) AS n FROM core.order_items
      WHERE line_amount <> quantity * unit_price) x;

-- ---- deliveries ----------------------------------------------------------
INSERT INTO core.validation_results
SELECT 12, 'Orders without exactly one delivery row', '0', CAST(n AS VARCHAR(50)), n = 0
FROM (SELECT COUNT(*) AS n FROM core.orders o
      WHERE NOT EXISTS (SELECT 1 FROM core.deliveries d WHERE d.order_id = o.order_id)) x;

INSERT INTO core.validation_results
SELECT 13, '% of delivered orders usable for SLA analysis (time_quality = valid)', '>= 99.0',
       CAST(pct AS VARCHAR(50)), pct >= 99.0
FROM (SELECT ROUND(100.0 * SUM(CASE WHEN d.time_quality = 'valid' THEN 1 ELSE 0 END) / COUNT(*), 2) AS pct
      FROM core.deliveries d JOIN core.orders o ON o.order_id = d.order_id
      WHERE o.order_status = 'delivered') x;

-- ---- funnel ----------------------------------------------------------------
-- A session that reached a stage must have reached every earlier stage.
INSERT INTO core.validation_results
SELECT 14, 'Sessions that skip a funnel stage', '0', CAST(n AS VARCHAR(50)), n = 0
FROM (
    WITH stages AS (
        SELECT session_id,
               MAX(CASE WHEN event_type = 'session_start' THEN 1 ELSE 0 END) AS s1,
               MAX(CASE WHEN event_type = 'product_view'  THEN 1 ELSE 0 END) AS s2,
               MAX(CASE WHEN event_type = 'add_to_cart'   THEN 1 ELSE 0 END) AS s3,
               MAX(CASE WHEN event_type = 'checkout'      THEN 1 ELSE 0 END) AS s4,
               MAX(CASE WHEN event_type = 'order_placed'  THEN 1 ELSE 0 END) AS s5
        FROM core.funnel_events
        GROUP BY session_id
    )
    SELECT COUNT(*) AS n FROM stages
    WHERE s2 > s1 OR s3 > s2 OR s4 > s3 OR s5 > s4
) x;

-- ---- inventory reconciliation -------------------------------------------
-- Units sold in the inventory table should equal units on order lines placed
-- that day at that store (cancelled orders included: stock was picked).
INSERT INTO core.validation_results
SELECT 15, 'Store-product-days where inventory sold_qty <> units on order lines', '0',
       CAST(n AS VARCHAR(50)), n = 0
FROM (
    WITH ordered AS (
        SELECT o.store_id, oi.product_id, CAST(o.order_ts AS DATE) AS order_date,
               SUM(oi.quantity) AS units
        FROM core.orders o JOIN core.order_items oi ON oi.order_id = o.order_id
        GROUP BY o.store_id, oi.product_id, CAST(o.order_ts AS DATE)
    )
    SELECT COUNT(*) AS n
    FROM core.inventory_snapshots i
    FULL OUTER JOIN ordered od
           ON od.store_id = i.store_id AND od.product_id = i.product_id
          AND od.order_date = i.snapshot_date
    WHERE COALESCE(i.sold_qty, 0) <> COALESCE(od.units, 0)
) x;

-- ---- experiment ------------------------------------------------------------
INSERT INTO core.validation_results
SELECT 16, 'A/B assignments outside the experiment window', '0', CAST(n AS VARCHAR(50)), n = 0
FROM (SELECT COUNT(*) AS n
      FROM core.ab_assignments a JOIN core.experiments e ON e.experiment_id = a.experiment_id
      WHERE CAST(a.assigned_ts AS DATE) NOT BETWEEN e.start_date AND e.end_date) x;

-- ---- result ------------------------------------------------------------------
SELECT check_id, check_name, expected, actual, passed
FROM core.validation_results
ORDER BY check_id;
