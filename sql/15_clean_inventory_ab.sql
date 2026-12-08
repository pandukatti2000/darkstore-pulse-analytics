-- =====================================================================
-- File:      15_clean_inventory_ab.sql
-- Business question: Are daily stock snapshots consistent enough to measure
--            stock-outs and dead stock, and is the A/B assignment usable?
-- Approach:  inventory_snapshots
--              - duplicates: ROW_NUMBER() per (date, store, product)
--              - negative closing_qty: recompute from the stock balance
--                closing = opening + received - sold
--                (the CHECK constraint on core.inventory_snapshots then
--                 proves every row balances)
--            ab_assignments: typed; the PK (experiment_id, customer_id)
--            guarantees no customer sits in both variants.
-- Output:    core.inventory_snapshots, core.ab_assignments (+ dq_log rows).
-- Caveats:   Snapshots are end-of-day; a stock-out means closing_qty = 0,
--            not how many hours the item was unavailable.
-- =====================================================================

INSERT INTO core.dq_log (sql_file, table_name, issue, rows_affected, action_taken)
SELECT '15_clean_inventory_ab', 'inventory_snapshots', 'exact duplicate rows',
       COUNT(*) - (SELECT COUNT(*) FROM (SELECT DISTINCT snapshot_date, store_id, product_id
                                         FROM raw.inventory_snapshots) k),
       'kept one row per (snapshot_date, store_id, product_id) (ROW_NUMBER)'
FROM raw.inventory_snapshots;

INSERT INTO core.dq_log (sql_file, table_name, issue, rows_affected, action_taken)
SELECT '15_clean_inventory_ab', 'inventory_snapshots', 'negative closing_qty',
       COUNT(*), 'recomputed as opening_qty + received_qty - sold_qty'
FROM (SELECT DISTINCT * FROM raw.inventory_snapshots) i
WHERE CAST(i.closing_qty AS INTEGER) < 0;

INSERT INTO core.inventory_snapshots
WITH dedup AS (
    SELECT i.*,
           ROW_NUMBER() OVER (PARTITION BY snapshot_date, store_id, product_id
                              ORDER BY closing_qty) AS rn
    FROM raw.inventory_snapshots i
),
typed AS (
    SELECT CAST(snapshot_date AS DATE)    AS snapshot_date,
           CAST(store_id AS INTEGER)      AS store_id,
           CAST(product_id AS INTEGER)    AS product_id,
           CAST(opening_qty AS INTEGER)   AS opening_qty,
           CAST(received_qty AS INTEGER)  AS received_qty,
           CAST(sold_qty AS INTEGER)      AS sold_qty,
           CAST(closing_qty AS INTEGER)   AS closing_qty
    FROM dedup
    WHERE rn = 1
)
SELECT snapshot_date, store_id, product_id, opening_qty, received_qty, sold_qty,
       CASE WHEN closing_qty < 0 THEN opening_qty + received_qty - sold_qty
            ELSE closing_qty END
FROM typed;

INSERT INTO core.ab_assignments
SELECT CAST(experiment_id AS INTEGER), CAST(customer_id AS INTEGER), variant,
       CAST(assigned_ts AS TIMESTAMP)
FROM raw.ab_assignments;
