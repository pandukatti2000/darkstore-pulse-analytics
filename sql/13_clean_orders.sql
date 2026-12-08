-- =====================================================================
-- File:      13_clean_orders.sql
-- Business question: Can we trust order timestamps, amounts and line items
--            enough to report GMV, AOV and orders per day?
-- Approach:  orders
--              - duplicates: ROW_NUMBER() per order_id, keep 1
--              - order_ts: detect format with LIKE patterns (portable SQL):
--                  'YYYY-MM-DD hh:mm:ss' -> CAST directly
--                  'DD-MM-YYYY hh:mm:ss' -> rebuild as ISO text with SUBSTRING, then CAST
--                  1970-01-01 (epoch default) -> recover from the session's
--                  'order_placed' funnel event, which records the same moment
--              - payment_method: UPPER(TRIM()) then map to 4 canonical labels
--              - missing total_amount: recompute subtotal + fee - discount
--            order_items
--              - duplicates: ROW_NUMBER() per order_item_id
--              - negative quantity: line_amount / unit_price gives the true qty
--              - orphans (order_id not in orders): dropped
-- Output:    core.orders, core.order_items (+ dq_log rows).
-- Caveats:   The epoch fix relies on funnel_events; 19_validation_checks.sql
--            confirms every order_ts equals its order_placed event time.
-- =====================================================================

-- ---------- orders: log problems -------------------------------------
INSERT INTO core.dq_log (sql_file, table_name, issue, rows_affected, action_taken)
SELECT '13_clean_orders', 'orders', 'exact duplicate rows',
       COUNT(*) - COUNT(DISTINCT order_id), 'kept one row per order_id (ROW_NUMBER)'
FROM raw.orders;

INSERT INTO core.dq_log (sql_file, table_name, issue, rows_affected, action_taken)
SELECT '13_clean_orders', 'orders', 'order_ts in DD-MM-YYYY format',
       COUNT(*), 'reordered to YYYY-MM-DD with SUBSTRING, then CAST'
FROM (SELECT DISTINCT * FROM raw.orders) o
WHERE o.order_ts LIKE '__-__-____ __:__:__';

INSERT INTO core.dq_log (sql_file, table_name, issue, rows_affected, action_taken)
SELECT '13_clean_orders', 'orders', 'order_ts is the Unix-epoch default (before 2025)',
       COUNT(*), 'replaced with the order_placed event time of the same session'
FROM (SELECT DISTINCT * FROM raw.orders) o
WHERE o.order_ts LIKE '____-__-__ __:__:__'
  AND o.order_ts < '2025-01-01';

INSERT INTO core.dq_log (sql_file, table_name, issue, rows_affected, action_taken)
SELECT '13_clean_orders', 'orders', 'payment_method casing / whitespace inconsistent',
       COUNT(*), 'UPPER(TRIM()) then mapped to UPI / Card / COD / Wallet'
FROM (SELECT DISTINCT * FROM raw.orders) o
WHERE o.payment_method NOT IN ('UPI', 'Card', 'COD', 'Wallet');

INSERT INTO core.dq_log (sql_file, table_name, issue, rows_affected, action_taken)
SELECT '13_clean_orders', 'orders', 'missing total_amount',
       COUNT(*), 'recomputed as items_subtotal + delivery_fee - discount_amount'
FROM (SELECT DISTINCT * FROM raw.orders) o
WHERE o.total_amount IS NULL;

-- ---------- orders: load ----------------------------------------------
INSERT INTO core.orders
WITH dedup AS (
    SELECT o.*, ROW_NUMBER() OVER (PARTITION BY order_id ORDER BY order_ts) AS rn
    FROM raw.orders o
),
parsed AS (
    SELECT d.*,
           CASE
             WHEN d.order_ts LIKE '____-__-__ __:__:__'
               THEN CAST(d.order_ts AS TIMESTAMP)
             WHEN d.order_ts LIKE '__-__-____ __:__:__'          -- DD-MM-YYYY hh:mm:ss
               THEN CAST(SUBSTRING(d.order_ts FROM 7 FOR 4) || '-' ||
                         SUBSTRING(d.order_ts FROM 4 FOR 2) || '-' ||
                         SUBSTRING(d.order_ts FROM 1 FOR 2) ||
                         SUBSTRING(d.order_ts FROM 11)       AS TIMESTAMP)
           END AS parsed_ts
    FROM dedup d
    WHERE d.rn = 1
),
order_placed AS (
    SELECT session_id, MIN(event_ts) AS placed_ts
    FROM core.funnel_events
    WHERE event_type = 'order_placed'
    GROUP BY session_id
)
SELECT CAST(p.order_id AS BIGINT),
       CAST(p.session_id AS BIGINT),
       CAST(p.customer_id AS INTEGER),
       CAST(p.store_id AS INTEGER),
       CASE WHEN p.parsed_ts < TIMESTAMP '2025-01-01 00:00:00' THEN op.placed_ts
            ELSE p.parsed_ts END                                   AS order_ts,
       p.order_status,
       CASE UPPER(TRIM(p.payment_method))
            WHEN 'UPI'    THEN 'UPI'
            WHEN 'CARD'   THEN 'Card'
            WHEN 'COD'    THEN 'COD'
            WHEN 'WALLET' THEN 'Wallet'
       END                                                         AS payment_method,  -- NOT NULL catches unknowns
       CAST(p.items_subtotal  AS NUMERIC(10,2)),
       CAST(p.delivery_fee    AS NUMERIC(10,2)),
       CAST(p.discount_amount AS NUMERIC(10,2)),
       COALESCE(CAST(p.total_amount AS NUMERIC(10,2)),
                CAST(p.items_subtotal AS NUMERIC(10,2)) + CAST(p.delivery_fee AS NUMERIC(10,2))
                - CAST(p.discount_amount AS NUMERIC(10,2)))        AS total_amount
FROM parsed p
LEFT JOIN order_placed op ON op.session_id = CAST(p.session_id AS BIGINT);

-- ---------- order_items: log problems ---------------------------------
INSERT INTO core.dq_log (sql_file, table_name, issue, rows_affected, action_taken)
SELECT '13_clean_orders', 'order_items', 'exact duplicate rows',
       COUNT(*) - COUNT(DISTINCT order_item_id), 'kept one row per order_item_id (ROW_NUMBER)'
FROM raw.order_items;

INSERT INTO core.dq_log (sql_file, table_name, issue, rows_affected, action_taken)
SELECT '13_clean_orders', 'order_items', 'quantity zero or negative',
       COUNT(*), 'quantity = line_amount / unit_price (line_amount is positive and consistent)'
FROM (SELECT DISTINCT * FROM raw.order_items) oi
WHERE CAST(oi.quantity AS INTEGER) <= 0;

INSERT INTO core.dq_log (sql_file, table_name, issue, rows_affected, action_taken)
SELECT '13_clean_orders', 'order_items', 'orphan rows (order_id not in orders)',
       COUNT(*), 'dropped: cannot be attributed to a store, customer or date'
FROM (SELECT DISTINCT * FROM raw.order_items) oi
WHERE NOT EXISTS (SELECT 1 FROM core.orders o WHERE o.order_id = CAST(oi.order_id AS BIGINT));

-- ---------- order_items: load -----------------------------------------
INSERT INTO core.order_items
WITH dedup AS (
    SELECT oi.*, ROW_NUMBER() OVER (PARTITION BY order_item_id ORDER BY order_id) AS rn
    FROM raw.order_items oi
)
SELECT CAST(d.order_item_id AS BIGINT),
       CAST(d.order_id AS BIGINT),
       CAST(d.product_id AS INTEGER),
       CASE WHEN CAST(d.quantity AS INTEGER) <= 0
            THEN CAST(ROUND(CAST(d.line_amount AS NUMERIC) / CAST(d.unit_price AS NUMERIC)) AS INTEGER)
            ELSE CAST(d.quantity AS INTEGER) END,
       CAST(d.unit_price  AS NUMERIC(10,2)),
       CAST(d.line_amount AS NUMERIC(10,2))
FROM dedup d
WHERE d.rn = 1
  AND EXISTS (SELECT 1 FROM core.orders o WHERE o.order_id = CAST(d.order_id AS BIGINT));
