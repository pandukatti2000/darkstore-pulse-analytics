-- =====================================================================
-- File:      25_conversion_funnel.sql
-- Business question: Where do users drop off between opening the app and
--            placing an order, and does it differ by store, device or for
--            first-time vs returning sessions?
-- Approach:  One row per session with a 0/1 flag per stage reached
--            (conditional aggregation over core.funnel_events). Stage counts
--            are then unpivoted into rows with UNION ALL, and LAG gives the
--            previous stage's count, so:
--              pct_of_sessions   = reached / sessions that started
--              step_conversion   = reached / reached previous stage
--              step_drop_off     = 100 - step_conversion
-- Output:    views
--              mart.funnel_sessions        one row per session (building block)
--              mart.funnel_overall         5 rows (one per stage)
--              mart.funnel_by_segment      5 rows per segment value for
--                                          dimension in (store, device_os, session_type)
--              mart.funnel_by_month        5 rows per month
-- Caveats:   A session counts as converting if it placed an order, even if
--            the order was later cancelled (cancellation is an ops outcome).
--            Validation check #14 guarantees no session skips a stage.
--            "First session" = the customer's very first app session.
-- =====================================================================

CREATE OR REPLACE VIEW mart.funnel_sessions AS
WITH flags AS (
    SELECT session_id,
           MAX(CASE WHEN event_type = 'session_start' THEN 1 ELSE 0 END) AS s1_start,
           MAX(CASE WHEN event_type = 'product_view'  THEN 1 ELSE 0 END) AS s2_view,
           MAX(CASE WHEN event_type = 'add_to_cart'   THEN 1 ELSE 0 END) AS s3_cart,
           MAX(CASE WHEN event_type = 'checkout'      THEN 1 ELSE 0 END) AS s4_checkout,
           MAX(CASE WHEN event_type = 'order_placed'  THEN 1 ELSE 0 END) AS s5_order
    FROM core.funnel_events
    GROUP BY session_id
)
SELECT s.session_id,
       s.customer_id,
       s.store_id,
       st.store_name,
       s.device_os,
       CAST(DATE_TRUNC('month', s.session_start_ts) AS DATE)                AS session_month,  -- PG-specific
       CASE WHEN ROW_NUMBER() OVER (PARTITION BY s.customer_id ORDER BY s.session_start_ts) = 1
            THEN 'first_session' ELSE 'returning_session' END               AS session_type,
       f.s1_start, f.s2_view, f.s3_cart, f.s4_checkout, f.s5_order
FROM core.app_sessions s
JOIN flags f        ON f.session_id = s.session_id
JOIN core.stores st ON st.store_id = s.store_id;

-- Unpivot helper: (dimension, value, stage) counts. Every breakdown below
-- reuses it, so the stage logic lives in exactly one place.
CREATE OR REPLACE VIEW mart.funnel_stage_counts AS
WITH dims AS (
    SELECT 'overall'      AS dimension, 'all'                 AS dim_value, f.* FROM mart.funnel_sessions f
    UNION ALL SELECT 'store',        store_name,                 f.* FROM mart.funnel_sessions f
    UNION ALL SELECT 'device_os',    device_os,                  f.* FROM mart.funnel_sessions f
    UNION ALL SELECT 'session_type', session_type,               f.* FROM mart.funnel_sessions f
    UNION ALL SELECT 'month',        CAST(session_month AS VARCHAR(10)), f.* FROM mart.funnel_sessions f
),
totals AS (
    SELECT dimension, dim_value,
           SUM(s1_start) AS c1, SUM(s2_view) AS c2, SUM(s3_cart) AS c3,
           SUM(s4_checkout) AS c4, SUM(s5_order) AS c5
    FROM dims
    GROUP BY dimension, dim_value
)
SELECT dimension, dim_value, 1 AS stage_order, 'session_start' AS stage, c1 AS sessions, c1 AS started FROM totals
UNION ALL SELECT dimension, dim_value, 2, 'product_view', c2, c1 FROM totals
UNION ALL SELECT dimension, dim_value, 3, 'add_to_cart',  c3, c1 FROM totals
UNION ALL SELECT dimension, dim_value, 4, 'checkout',     c4, c1 FROM totals
UNION ALL SELECT dimension, dim_value, 5, 'order_placed', c5, c1 FROM totals;

CREATE OR REPLACE VIEW mart.funnel_by_segment AS
SELECT dimension,
       dim_value,
       stage_order,
       stage,
       sessions,
       ROUND(100.0 * sessions / started, 1)                                       AS pct_of_sessions,
       ROUND(100.0 * sessions
             / LAG(sessions) OVER (PARTITION BY dimension, dim_value ORDER BY stage_order), 1)
                                                                                 AS step_conversion_pct,
       ROUND(100.0 - 100.0 * sessions
             / LAG(sessions) OVER (PARTITION BY dimension, dim_value ORDER BY stage_order), 1)
                                                                                 AS step_drop_off_pct
FROM mart.funnel_stage_counts;

CREATE OR REPLACE VIEW mart.funnel_overall AS
SELECT stage_order, stage, sessions, pct_of_sessions, step_conversion_pct, step_drop_off_pct
FROM mart.funnel_by_segment
WHERE dimension = 'overall';

CREATE OR REPLACE VIEW mart.funnel_by_month AS
SELECT CAST(dim_value AS DATE) AS session_month, stage_order, stage, sessions,
       pct_of_sessions, step_conversion_pct
FROM mart.funnel_by_segment
WHERE dimension = 'month';
