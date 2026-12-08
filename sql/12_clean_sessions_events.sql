-- =====================================================================
-- File:      12_clean_sessions_events.sql
-- Business question: Are app sessions and funnel events clean enough to
--            measure conversion (session -> view -> cart -> checkout -> order)?
-- Approach:  device_os: LOWER(TRIM()) collapses 'ANDROID', ' android', 'iOS'.
--            funnel_events: exact duplicates removed with ROW_NUMBER() — a
--            duplicated 'checkout' row would otherwise inflate stage counts.
-- Output:    core.app_sessions, core.funnel_events (+ dq_log rows).
-- Caveats:   None expected beyond the logged issues; the UNIQUE
--            (session_id, event_type) constraint guards against a session
--            being counted twice at the same stage.
-- =====================================================================

INSERT INTO core.dq_log (sql_file, table_name, issue, rows_affected, action_taken)
SELECT '12_clean_sessions_events', 'app_sessions', 'device_os casing / whitespace inconsistent',
       COUNT(*), 'standardised with LOWER(TRIM(device_os))'
FROM raw.app_sessions
WHERE device_os <> LOWER(TRIM(device_os));

INSERT INTO core.app_sessions
SELECT CAST(session_id AS BIGINT), CAST(customer_id AS INTEGER), CAST(store_id AS INTEGER),
       CAST(session_start_ts AS TIMESTAMP), LOWER(TRIM(device_os))
FROM raw.app_sessions;

INSERT INTO core.dq_log (sql_file, table_name, issue, rows_affected, action_taken)
SELECT '12_clean_sessions_events', 'funnel_events', 'exact duplicate rows',
       COUNT(*) - COUNT(DISTINCT event_id), 'kept one row per event_id (ROW_NUMBER)'
FROM raw.funnel_events;

INSERT INTO core.funnel_events
WITH dedup AS (
    SELECT e.*, ROW_NUMBER() OVER (PARTITION BY event_id ORDER BY event_ts) AS rn
    FROM raw.funnel_events e
)
SELECT CAST(event_id AS BIGINT), CAST(session_id AS BIGINT), event_type, CAST(event_ts AS TIMESTAMP)
FROM dedup
WHERE rn = 1;
