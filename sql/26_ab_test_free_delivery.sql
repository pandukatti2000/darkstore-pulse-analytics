-- =====================================================================
-- File:      26_ab_test_free_delivery.sql
-- Business question: Should we lower the free-delivery threshold from
--            Rs 199 (control) to Rs 149 (treatment)?
-- Approach:  Pre-agreed analysis plan (decided BEFORE looking at results):
--              Unit         : customer (randomisation unit = analysis unit)
--              Population   : every customer in core.ab_assignments, i.e.
--                             everyone exposed (assigned at their first app
--                             session inside the test window)
--              Window       : 2025-07-07 .. 2025-08-03 (from core.experiments)
--              Primary      : order conversion per exposed user
--                             = % of assigned customers who placed >= 1 order
--                               from a session inside the window
--              Guardrails   : AOV (per delivered order), delivery-fee revenue
--                             per user, net revenue per user
--              Test         : two-sided, alpha = 0.05, 95% CIs
--              Decision     : treatment wins only if conversion improves
--                             significantly AND net revenue per user does not
--                             drop by more than 2%
--              First        : sample-ratio-mismatch (SRM) check
--            SQL computes counts, means, variances, standard errors, z and
--            CIs. Postgres has no normal CDF, so p-values, observed power and
--            the decision are computed by scripts/ab_test_report.py (math.erf).
-- Output:    views
--              mart.ab_user_metrics     one row per assigned customer
--              mart.ab_srm              1 row: SRM chi-square check
--              mart.ab_variant_summary  2 rows (control, treatment)
--              mart.ab_results          1 row per metric: diff, CI, z
--              mart.ab_naive_session_level  WRONG-unit analysis, kept to show the pitfall
-- Caveats:   1) Customers have many sessions; using SESSIONS as the unit would
--               treat correlated visits of one person as independent and
--               overstate significance. That is why everything is per customer.
--            2) AOV is a ratio metric measured per order; its Welch test treats
--               orders as independent (approximation - a customer with many
--               orders counts more). Treated as a guardrail, not a decision metric.
--            3) A 4-week test captures the short-term effect only; habits
--               formed (or broken) after the test are not measured.
-- Portability: standard SQL except DATE + INTERVAL arithmetic (fine in MySQL)
--            and VAR_SAMP/SQRT (available in both).
-- =====================================================================


-- ---------------------------------------------------------------------
-- VIEW 1: one row per exposed customer with their outcomes in the window.
-- ---------------------------------------------------------------------
CREATE OR REPLACE VIEW mart.ab_user_metrics AS

-- STEP 1 -- the test window, read from core.experiments rather than hard-coded,
-- so the same SQL works for the next experiment. end_date is inclusive, so the
-- window is [start_date, end_date + 1 day).
WITH exp AS (
    SELECT experiment_id,
           CAST(start_date AS TIMESTAMP)                       AS window_start,
           CAST(end_date AS TIMESTAMP) + INTERVAL '1' DAY      AS window_end
    FROM core.experiments
    WHERE experiment_id = 1
),

-- STEP 2 -- sessions that happened inside the window. The threshold a customer
-- saw is decided per session, so we attribute an order to the test only if the
-- SESSION that produced it started inside the window.
window_sessions AS (
    SELECT s.session_id, s.customer_id
    FROM core.app_sessions s
    CROSS JOIN exp
    WHERE s.session_start_ts >= exp.window_start
      AND s.session_start_ts <  exp.window_end
),

-- STEP 3 -- orders from those sessions, with money split out.
-- placed_flag counts every order (conversion is a customer decision; a later
-- cancellation is an operations outcome). Revenue columns use delivered orders
-- only, consistent with the GMV definition.
window_orders AS (
    SELECT o.customer_id,
           1                                                                   AS placed_flag,
           CASE WHEN o.order_status = 'delivered' THEN 1 ELSE 0 END            AS delivered_flag,
           CASE WHEN o.order_status = 'delivered' THEN o.items_subtotal  ELSE 0 END AS gmv,
           CASE WHEN o.order_status = 'delivered' THEN o.delivery_fee    ELSE 0 END AS delivery_fee,
           CASE WHEN o.order_status = 'delivered' THEN o.discount_amount ELSE 0 END AS discount,
           CASE WHEN o.order_status = 'delivered'
                THEN o.items_subtotal - o.discount_amount + o.delivery_fee ELSE 0 END AS net_revenue
    FROM core.orders o
    JOIN window_sessions ws ON ws.session_id = o.session_id
),

-- STEP 4 -- session counts per customer (context only; not a test metric).
sessions_per_user AS (
    SELECT customer_id, COUNT(*) AS sessions
    FROM window_sessions
    GROUP BY customer_id
)

-- STEP 5 -- start from ab_assignments (LEFT JOIN), so customers who never ordered
-- stay in the denominator with zeros. Dropping them is the classic mistake that
-- turns "conversion per exposed user" into "conversion among buyers" (= 100%).
SELECT a.customer_id,
       a.variant,
       COALESCE(sp.sessions, 0)                                        AS sessions,
       COALESCE(SUM(wo.placed_flag), 0)                                AS orders_placed,
       COALESCE(SUM(wo.delivered_flag), 0)                             AS orders_delivered,
       CASE WHEN COALESCE(SUM(wo.placed_flag), 0) > 0 THEN 1 ELSE 0 END AS converted,
       COALESCE(SUM(wo.gmv), 0)                                        AS gmv,
       COALESCE(SUM(wo.delivery_fee), 0)                               AS delivery_fee_revenue,
       COALESCE(SUM(wo.discount), 0)                                   AS discounts,
       COALESCE(SUM(wo.net_revenue), 0)                                AS net_revenue
FROM core.ab_assignments a
LEFT JOIN window_orders wo     ON wo.customer_id = a.customer_id
LEFT JOIN sessions_per_user sp ON sp.customer_id = a.customer_id
WHERE a.experiment_id = 1
GROUP BY a.customer_id, a.variant, sp.sessions;


-- ---------------------------------------------------------------------
-- VIEW 2: Sample-ratio-mismatch check. Run this FIRST.
-- We designed a 50/50 split. If the observed split is far from 50/50, the
-- assignment or logging is broken (e.g. one variant's app crashed and lost
-- users) and NO metric from the test can be trusted.
-- Test: chi-square goodness of fit with 1 degree of freedom:
--   chi2 = sum over variants of (observed - expected)^2 / expected,
--   expected = total / 2.
-- At alpha = 0.05 and 1 df the critical value is 3.841: chi2 above it = SRM.
-- (Teams often use a stricter alpha like 0.001 for SRM: critical value 10.83.)
-- ---------------------------------------------------------------------
CREATE OR REPLACE VIEW mart.ab_srm AS
WITH counts AS (
    SELECT SUM(CASE WHEN variant = 'control'   THEN 1 ELSE 0 END) AS n_control,
           SUM(CASE WHEN variant = 'treatment' THEN 1 ELSE 0 END) AS n_treatment,
           COUNT(*)                                               AS n_total
    FROM core.ab_assignments
    WHERE experiment_id = 1
)
SELECT n_control,
       n_treatment,
       n_total,
       ROUND(100.0 * n_control / n_total, 2)                        AS pct_control,
       ROUND(CAST(  POWER(n_control   - n_total / 2.0, 2) / (n_total / 2.0)
                  + POWER(n_treatment - n_total / 2.0, 2) / (n_total / 2.0) AS NUMERIC), 4) AS chi_square,
       3.841                                                        AS critical_value_alpha_05,
       CASE WHEN POWER(n_control   - n_total / 2.0, 2) / (n_total / 2.0)
               + POWER(n_treatment - n_total / 2.0, 2) / (n_total / 2.0) > 3.841
            THEN 'SRM DETECTED - do not trust results' ELSE 'no SRM' END AS srm_verdict
FROM counts;


-- ---------------------------------------------------------------------
-- VIEW 3: per-variant summary statistics.
-- For a mean metric we need n, mean and sample variance (VAR_SAMP divides by
-- n - 1). For a 0/1 metric (converted), the mean IS the conversion rate p and
-- its variance is p(1 - p), so no VAR_SAMP is needed.
-- AOV is computed from delivered ORDERS, so it gets its own CTE.
-- ---------------------------------------------------------------------
CREATE OR REPLACE VIEW mart.ab_variant_summary AS
WITH users AS (
    SELECT variant,
           COUNT(*)                                       AS users,
           SUM(sessions)                                  AS sessions,
           SUM(converted)                                 AS converters,
           AVG(CAST(converted AS NUMERIC))                AS conversion_rate,
           SUM(orders_placed)                             AS orders_placed,
           AVG(net_revenue)                               AS net_rev_per_user,
           VAR_SAMP(net_revenue)                          AS net_rev_var,
           AVG(delivery_fee_revenue)                      AS fee_rev_per_user,
           VAR_SAMP(delivery_fee_revenue)                 AS fee_rev_var
    FROM mart.ab_user_metrics
    GROUP BY variant
),
-- re-derive the delivered orders of the window to get per-ORDER basket values
exp AS (
    SELECT CAST(start_date AS TIMESTAMP) AS ws, CAST(end_date AS TIMESTAMP) + INTERVAL '1' DAY AS we
    FROM core.experiments WHERE experiment_id = 1
),
orders_in_test AS (
    SELECT a.variant, o.items_subtotal
    FROM core.orders o
    JOIN core.app_sessions s   ON s.session_id = o.session_id
    JOIN core.ab_assignments a ON a.customer_id = o.customer_id AND a.experiment_id = 1
    CROSS JOIN exp
    WHERE o.order_status = 'delivered'
      AND s.session_start_ts >= exp.ws AND s.session_start_ts < exp.we
),
aov AS (
    SELECT variant,
           COUNT(*)                   AS delivered_orders,
           AVG(items_subtotal)        AS aov,
           VAR_SAMP(items_subtotal)   AS aov_var
    FROM orders_in_test
    GROUP BY variant
)
SELECT u.variant, u.users, u.sessions, u.converters, u.orders_placed,
       u.conversion_rate, u.net_rev_per_user, u.net_rev_var,
       u.fee_rev_per_user, u.fee_rev_var,
       a.delivered_orders, a.aov, a.aov_var
FROM users u
JOIN aov a ON a.variant = u.variant;


-- ---------------------------------------------------------------------
-- VIEW 4: treatment vs control, one row per metric.
--
-- Difference      d = treatment - control
-- Relative lift     = d / control
-- 95% CI            = d +/- 1.96 * SE_unpooled
--
-- Conversion (difference of two proportions):
--   SE_unpooled = sqrt( p_c(1-p_c)/n_c + p_t(1-p_t)/n_t )   -> used for the CI
--   SE_pooled   = sqrt( p(1-p) * (1/n_c + 1/n_t) ), p = all converters / all users
--                                                            -> used for the z-test,
--   because under H0 (no difference) both groups share one true rate p.
--   z = d / SE_pooled
--
-- Mean metrics (net revenue / user, fee revenue / user, AOV): Welch's test,
--   SE = sqrt( var_c/n_c + var_t/n_t ),  z = d / SE.
--   With thousands of users per arm the t distribution ~ normal, so z is used.
--   Welch (not Student) because it does not assume equal variances.
--
-- Reading the CI: if the 95% CI excludes 0, the difference is statistically
-- significant at alpha = 0.05 (two-sided). Equivalent to |z| > 1.96.
-- ---------------------------------------------------------------------
CREATE OR REPLACE VIEW mart.ab_results AS
WITH c AS (SELECT * FROM mart.ab_variant_summary WHERE variant = 'control'),
     t AS (SELECT * FROM mart.ab_variant_summary WHERE variant = 'treatment'),
metrics AS (
    -- PRIMARY: conversion per exposed user
    SELECT 1 AS metric_order, 'conversion_rate' AS metric, 'primary' AS role,
           c.users AS n_control, t.users AS n_treatment,
           c.conversion_rate AS control_value, t.conversion_rate AS treatment_value,
           SQRT(c.conversion_rate * (1 - c.conversion_rate) / c.users
              + t.conversion_rate * (1 - t.conversion_rate) / t.users)             AS se_unpooled,
           SQRT( ((c.converters + t.converters) * 1.0 / (c.users + t.users))
               * (1 - (c.converters + t.converters) * 1.0 / (c.users + t.users))
               * (1.0 / c.users + 1.0 / t.users))                                  AS se_test
    FROM c CROSS JOIN t
    UNION ALL
    -- GUARDRAIL: net revenue per exposed user
    SELECT 2, 'net_revenue_per_user', 'guardrail', c.users, t.users,
           c.net_rev_per_user, t.net_rev_per_user,
           SQRT(c.net_rev_var / c.users + t.net_rev_var / t.users),
           SQRT(c.net_rev_var / c.users + t.net_rev_var / t.users)
    FROM c CROSS JOIN t
    UNION ALL
    -- GUARDRAIL: delivery-fee revenue per exposed user
    SELECT 3, 'delivery_fee_revenue_per_user', 'guardrail', c.users, t.users,
           c.fee_rev_per_user, t.fee_rev_per_user,
           SQRT(c.fee_rev_var / c.users + t.fee_rev_var / t.users),
           SQRT(c.fee_rev_var / c.users + t.fee_rev_var / t.users)
    FROM c CROSS JOIN t
    UNION ALL
    -- GUARDRAIL: AOV (per delivered order)
    SELECT 4, 'aov', 'guardrail', c.delivered_orders, t.delivered_orders,
           c.aov, t.aov,
           SQRT(c.aov_var / c.delivered_orders + t.aov_var / t.delivered_orders),
           SQRT(c.aov_var / c.delivered_orders + t.aov_var / t.delivered_orders)
    FROM c CROSS JOIN t
)
SELECT metric_order,
       metric,
       role,
       n_control,
       n_treatment,
       ROUND(control_value, 4)                                            AS control_value,
       ROUND(treatment_value, 4)                                          AS treatment_value,
       ROUND(treatment_value - control_value, 4)                          AS diff,
       ROUND(100.0 * (treatment_value - control_value) / control_value, 2) AS rel_lift_pct,
       ROUND(CAST(se_unpooled AS NUMERIC), 6)                             AS se,
       ROUND(treatment_value - control_value - 1.96 * se_unpooled, 4)     AS ci95_low,
       ROUND(treatment_value - control_value + 1.96 * se_unpooled, 4)     AS ci95_high,
       ROUND(CAST((treatment_value - control_value) / se_test AS NUMERIC), 3) AS z
FROM metrics;


-- ---------------------------------------------------------------------
-- VIEW 5 (anti-pattern, for teaching): the SAME test analysed per SESSION.
-- Each customer contributes ~5 sessions in the window, and their sessions are
-- correlated (a heavy buyer converts in most of them). Treating 30k sessions
-- as 30k independent observations shrinks the standard error by roughly
-- sqrt(sessions per user), so z is inflated and a non-significant result can
-- look significant. Compare this z with the per-customer z in mart.ab_results.
-- ---------------------------------------------------------------------
CREATE OR REPLACE VIEW mart.ab_naive_session_level AS
WITH exp AS (
    SELECT CAST(start_date AS TIMESTAMP) AS ws, CAST(end_date AS TIMESTAMP) + INTERVAL '1' DAY AS we
    FROM core.experiments WHERE experiment_id = 1
),
sess AS (
    SELECT a.variant,
           CASE WHEN o.order_id IS NOT NULL THEN 1 ELSE 0 END AS converted
    FROM core.app_sessions s
    JOIN core.ab_assignments a ON a.customer_id = s.customer_id AND a.experiment_id = 1
    LEFT JOIN core.orders o    ON o.session_id = s.session_id
    CROSS JOIN exp
    WHERE s.session_start_ts >= exp.ws AND s.session_start_ts < exp.we
),
agg AS (
    SELECT SUM(CASE WHEN variant = 'control'   THEN 1 ELSE 0 END)         AS n_c,
           SUM(CASE WHEN variant = 'treatment' THEN 1 ELSE 0 END)         AS n_t,
           SUM(CASE WHEN variant = 'control'   THEN converted ELSE 0 END) AS x_c,
           SUM(CASE WHEN variant = 'treatment' THEN converted ELSE 0 END) AS x_t
    FROM sess
)
SELECT n_c AS sessions_control,
       n_t AS sessions_treatment,
       ROUND(x_c * 1.0 / n_c, 4) AS session_conv_control,
       ROUND(x_t * 1.0 / n_t, 4) AS session_conv_treatment,
       ROUND(CAST((x_t * 1.0 / n_t - x_c * 1.0 / n_c)
             / SQRT( ((x_c + x_t) * 1.0 / (n_c + n_t)) * (1 - (x_c + x_t) * 1.0 / (n_c + n_t))
                     * (1.0 / n_c + 1.0 / n_t)) AS NUMERIC), 3) AS naive_z
FROM agg;
