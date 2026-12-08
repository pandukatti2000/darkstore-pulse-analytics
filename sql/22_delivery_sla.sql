-- =====================================================================
-- File:      22_delivery_sla.sql
-- Business question: How often do we keep the 10-minute promise, and
--            where / when / why do we break it?
-- Approach:  On-time = (delivered_ts - order_ts) <= promised_minutes (10),
--            i.e. order-placed to doorstep, the customer's view of the promise.
--            Only deliveries with time_quality = 'valid' are used
--            (cancelled orders and corrupted timestamps excluded; see
--            docs/CLEANING_REPORT.md, ~0.7% of delivered orders).
--            Each delivery is split into stages to find the bottleneck:
--              pick/pack  = packed_ts    - order_ts
--              rider wait = picked_up_ts - packed_ts
--              last mile  = delivered_ts - picked_up_ts   (travel + handover)
--            Weather day type uses the IMD "rainy day" definition (>= 2.5 mm);
--            heavy rain uses the dataset's is_heavy_rain flag (>= 30 mm).
-- Output:    views
--              mart.sla_deliveries        one row per valid delivery (building block)
--              mart.sla_overall           1 row
--              mart.sla_by_store          12 rows, worst first
--              mart.sla_by_hour           24 rows
--              mart.sla_by_month_weather  month x day type
--              mart.sla_stage_by_store    12 rows: average stage minutes, on-time vs late
--              mart.sla_worst_cells       10 worst store x hour cells (>= 200 deliveries)
-- Caveats:   Median/p90 use PERCENTILE_CONT (PG-specific; MySQL 8 has no
--            equivalent aggregate - use window ROW_NUMBER over sorted minutes).
--            EXTRACT(EPOCH FROM interval) is PG-specific
--            (MySQL: TIMESTAMPDIFF(SECOND, a, b)).
-- =====================================================================

CREATE OR REPLACE VIEW mart.sla_deliveries AS
SELECT d.delivery_id,
       o.order_id,
       o.store_id,
       s.store_name,
       d.rider_id,
       o.order_ts,
       CAST(o.order_ts AS DATE)                                   AS order_date,
       CAST(DATE_TRUNC('month', o.order_ts) AS DATE)              AS order_month,   -- PG-specific
       EXTRACT(HOUR FROM o.order_ts)                              AS order_hour,
       EXTRACT(MONTH FROM o.order_ts) IN (6, 7, 8, 9)             AS is_monsoon_month,
       CASE WHEN w.is_heavy_rain       THEN 'heavy_rain'
            WHEN w.rainfall_mm >= 2.5  THEN 'rain'
            ELSE 'dry' END                                        AS day_type,
       d.distance_km,
       d.promised_minutes,
       EXTRACT(EPOCH FROM (d.packed_ts    - o.order_ts))    / 60  AS pick_pack_min,   -- PG-specific
       EXTRACT(EPOCH FROM (d.picked_up_ts - d.packed_ts))   / 60  AS rider_wait_min,
       EXTRACT(EPOCH FROM (d.delivered_ts - d.picked_up_ts)) / 60 AS last_mile_min,
       EXTRACT(EPOCH FROM (d.delivered_ts - o.order_ts))    / 60  AS total_min,
       CASE WHEN d.delivered_ts <= o.order_ts + d.promised_minutes * INTERVAL '1' MINUTE
            THEN 1 ELSE 0 END                                     AS is_on_time
FROM core.deliveries d
JOIN core.orders o        ON o.order_id = d.order_id
JOIN core.stores s        ON s.store_id = o.store_id
JOIN core.weather_daily w ON w.weather_date = CAST(o.order_ts AS DATE)
WHERE d.time_quality = 'valid';

CREATE OR REPLACE VIEW mart.sla_overall AS
SELECT COUNT(*)                                                               AS deliveries,
       ROUND(100.0 * AVG(is_on_time), 1)                                      AS on_time_pct,
       ROUND(CAST(PERCENTILE_CONT(0.5) WITHIN GROUP (ORDER BY total_min) AS NUMERIC), 2) AS median_min,
       ROUND(CAST(PERCENTILE_CONT(0.9) WITHIN GROUP (ORDER BY total_min) AS NUMERIC), 2) AS p90_min,
       ROUND(CAST(AVG(total_min) AS NUMERIC), 2)                              AS avg_min
FROM mart.sla_deliveries;

CREATE OR REPLACE VIEW mart.sla_by_store AS
SELECT store_id,
       store_name,
       COUNT(*)                                                               AS deliveries,
       ROUND(100.0 * AVG(is_on_time), 1)                                      AS on_time_pct,
       ROUND(CAST(PERCENTILE_CONT(0.5) WITHIN GROUP (ORDER BY total_min) AS NUMERIC), 2) AS median_min,
       ROUND(CAST(PERCENTILE_CONT(0.9) WITHIN GROUP (ORDER BY total_min) AS NUMERIC), 2) AS p90_min,
       ROUND(AVG(distance_km), 2)                                             AS avg_distance_km,
       RANK() OVER (ORDER BY AVG(is_on_time) ASC)                             AS worst_rank
FROM mart.sla_deliveries
GROUP BY store_id, store_name;

CREATE OR REPLACE VIEW mart.sla_by_hour AS
SELECT order_hour,
       COUNT(*)                                                               AS deliveries,
       ROUND(100.0 * AVG(is_on_time), 1)                                      AS on_time_pct,
       ROUND(CAST(PERCENTILE_CONT(0.5) WITHIN GROUP (ORDER BY total_min) AS NUMERIC), 2) AS median_min
FROM mart.sla_deliveries
GROUP BY order_hour;

CREATE OR REPLACE VIEW mart.sla_by_month_weather AS
SELECT order_month,
       is_monsoon_month,
       day_type,
       COUNT(DISTINCT order_date)                                             AS days,
       COUNT(*)                                                               AS deliveries,
       ROUND(100.0 * AVG(is_on_time), 1)                                      AS on_time_pct,
       ROUND(CAST(PERCENTILE_CONT(0.5) WITHIN GROUP (ORDER BY total_min) AS NUMERIC), 2) AS median_min
FROM mart.sla_deliveries
GROUP BY order_month, is_monsoon_month, day_type;

-- Which stage grows most when a delivery is late? Compare on-time vs late
-- deliveries stage by stage; the stage with the biggest gap is the bottleneck.
CREATE OR REPLACE VIEW mart.sla_stage_by_store AS
WITH stage AS (
    SELECT store_id, store_name,
           AVG(pick_pack_min)                                                AS pick_pack,
           AVG(rider_wait_min)                                               AS rider_wait,
           AVG(last_mile_min)                                                AS last_mile,
           AVG(CASE WHEN is_on_time = 0 THEN pick_pack_min  END)
             - AVG(CASE WHEN is_on_time = 1 THEN pick_pack_min  END)         AS pick_pack_gap,
           AVG(CASE WHEN is_on_time = 0 THEN rider_wait_min END)
             - AVG(CASE WHEN is_on_time = 1 THEN rider_wait_min END)         AS rider_wait_gap,
           AVG(CASE WHEN is_on_time = 0 THEN last_mile_min  END)
             - AVG(CASE WHEN is_on_time = 1 THEN last_mile_min  END)         AS last_mile_gap
    FROM mart.sla_deliveries
    GROUP BY store_id, store_name
)
SELECT store_id,
       store_name,
       ROUND(CAST(pick_pack  AS NUMERIC), 2)     AS avg_pick_pack_min,
       ROUND(CAST(rider_wait AS NUMERIC), 2)     AS avg_rider_wait_min,
       ROUND(CAST(last_mile  AS NUMERIC), 2)     AS avg_last_mile_min,
       ROUND(CAST(pick_pack_gap  AS NUMERIC), 2) AS late_minus_ontime_pick_pack,
       ROUND(CAST(rider_wait_gap AS NUMERIC), 2) AS late_minus_ontime_rider_wait,
       ROUND(CAST(last_mile_gap  AS NUMERIC), 2) AS late_minus_ontime_last_mile,
       CASE WHEN last_mile_gap >= pick_pack_gap AND last_mile_gap >= rider_wait_gap THEN 'last_mile'
            WHEN pick_pack_gap >= rider_wait_gap                                    THEN 'pick_pack'
            ELSE 'rider_wait' END                AS main_bottleneck
FROM stage;

CREATE OR REPLACE VIEW mart.sla_worst_cells AS
WITH cells AS (
    SELECT store_name, order_hour,
           COUNT(*)                              AS deliveries,
           ROUND(100.0 * AVG(is_on_time), 1)     AS on_time_pct
    FROM mart.sla_deliveries
    GROUP BY store_name, order_hour
    HAVING COUNT(*) >= 200          -- ignore thin cells (night hours, new stores)
)
SELECT *
FROM (SELECT cells.*, RANK() OVER (ORDER BY on_time_pct ASC) AS worst_rank FROM cells) r
WHERE worst_rank <= 10;
