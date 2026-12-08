-- =====================================================================
-- File:      14_clean_deliveries.sql
-- Business question: Which delivery records can we use to measure the
--            10-minute SLA, and why are the others unusable?
-- Approach:  Keep every delivery (the order still happened and counts for
--            GMV), but classify its timestamps in time_quality:
--              not_delivered        order was cancelled (no delivered_ts by design)
--              missing_timestamp    delivered order but no delivered_ts (missed scan)
--              clock_skew           delivered_ts earlier than picked_up_ts
--              implausible_duration more than 120 minutes from order to door
--              valid                usable for SLA analysis
--            The 120-min cutoff comes from profiling: genuine durations
--            top out under 50 min; the corrupted ones start above 6 hours.
--            Unknown rider ids (not in core.riders) become NULL.
-- Output:    core.deliveries (+ dq_log rows).
-- Caveats:   SLA metrics must filter time_quality = 'valid'. Excluded rows
--            are ~0.7% of delivered orders, so bias is small, but we cannot
--            know whether missing-scan deliveries were faster or slower.
-- =====================================================================

INSERT INTO core.dq_log (sql_file, table_name, issue, rows_affected, action_taken)
SELECT '14_clean_deliveries', 'deliveries', 'rider_id not found in riders',
       COUNT(*), 'set rider_id to NULL (delivery kept)'
FROM raw.deliveries d
WHERE d.rider_id IS NOT NULL
  AND NOT EXISTS (SELECT 1 FROM core.riders r WHERE r.rider_id = CAST(d.rider_id AS INTEGER));

INSERT INTO core.deliveries
WITH typed AS (
    SELECT CAST(d.delivery_id AS BIGINT)        AS delivery_id,
           CAST(d.order_id AS BIGINT)           AS order_id,
           r.rider_id                           AS rider_id,      -- NULL if unknown
           CAST(d.promised_minutes AS INTEGER)  AS promised_minutes,
           CAST(d.packed_ts AS TIMESTAMP)       AS packed_ts,
           CAST(d.picked_up_ts AS TIMESTAMP)    AS picked_up_ts,
           CAST(d.delivered_ts AS TIMESTAMP)    AS delivered_ts,
           CAST(d.distance_km AS NUMERIC(5,2))  AS distance_km
    FROM raw.deliveries d
    LEFT JOIN core.riders r ON r.rider_id = CAST(d.rider_id AS INTEGER)
)
SELECT t.*,
       CASE
         WHEN o.order_status = 'cancelled'                              THEN 'not_delivered'
         WHEN t.delivered_ts IS NULL                                    THEN 'missing_timestamp'
         WHEN t.delivered_ts < t.picked_up_ts                           THEN 'clock_skew'
         WHEN t.delivered_ts > o.order_ts + INTERVAL '120' MINUTE       THEN 'implausible_duration'
         ELSE 'valid'
       END AS time_quality
FROM typed t
JOIN core.orders o ON o.order_id = t.order_id;

-- Log the classes that are data problems (cancellations are not).
INSERT INTO core.dq_log (sql_file, table_name, issue, rows_affected, action_taken)
SELECT '14_clean_deliveries', 'deliveries',
       CASE time_quality
         WHEN 'missing_timestamp'    THEN 'delivered order has no delivered_ts (missed scan)'
         WHEN 'clock_skew'           THEN 'delivered_ts earlier than picked_up_ts (clock skew)'
         WHEN 'implausible_duration' THEN 'order-to-door time above 120 minutes'
       END,
       COUNT(*),
       'kept row, flagged time_quality = ''' || time_quality || ''' (excluded from SLA metrics)'
FROM core.deliveries
WHERE time_quality IN ('missing_timestamp', 'clock_skew', 'implausible_duration')
GROUP BY time_quality;
