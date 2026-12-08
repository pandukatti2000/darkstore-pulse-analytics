-- =====================================================================
-- File:      24_rfm_segmentation.sql
-- Business question: Who are our most valuable customers, and who is
--            slipping away and worth a win-back campaign?
-- Approach:  RFM as of the end of the data (analysis date 2025-12-31):
--              Recency   = days since last delivered order
--              Frequency = number of delivered orders
--              Monetary  = GMV of delivered orders
--            Scores 1-5 (5 = best):
--              R and M -> NTILE(5): both are continuous, so quintiles split
--                         customers into five equal-sized groups.
--              F       -> fixed business thresholds (1 / 2 / 3-4 / 5-9 / 10+).
--                         Why not NTILE? About a third of customers have exactly
--                         1 order; NTILE would put identical customers into
--                         different scores just to make the groups equal-sized.
--            Segments are assigned in priority order by a CASE expression.
-- Output:    views
--              mart.rfm_customers        one row per ordering customer
--              mart.rfm_segment_summary  one row per segment
-- Caveats:   Customers acquired late in the year cannot have high F; the
--            'New' segment catches them so they are not mislabelled as
--            low-value. Segment rules are a business choice, not a law.
-- Portability: date subtraction (PG) -> DATEDIFF in MySQL.
-- =====================================================================

CREATE OR REPLACE VIEW mart.rfm_customers AS
WITH base AS (
    SELECT customer_id,
           DATE '2025-12-31' - CAST(MAX(order_ts) AS DATE)   AS recency_days,     -- PG-specific
           COUNT(*)                                          AS frequency,
           SUM(gmv)                                          AS monetary,
           CAST(MIN(order_ts) AS DATE)                       AS first_order_date
    FROM mart.delivered_orders
    GROUP BY customer_id
),
scored AS (
    SELECT b.*,
           -- smaller recency is better, so order DESC: the most recent fifth gets 5
           NTILE(5) OVER (ORDER BY recency_days DESC)        AS r_score,
           CASE WHEN frequency >= 10 THEN 5
                WHEN frequency >= 5  THEN 4
                WHEN frequency >= 3  THEN 3
                WHEN frequency  = 2  THEN 2
                ELSE 1 END                                   AS f_score,
           NTILE(5) OVER (ORDER BY monetary ASC)             AS m_score
    FROM base b
)
SELECT s.*,
       CASE
         WHEN r_score >= 4 AND f_score >= 4                          THEN 'Champions'
         WHEN r_score >= 3 AND f_score >= 3                          THEN 'Loyal'
         WHEN r_score >= 4 AND first_order_date >= DATE '2025-11-01' THEN 'New'
         WHEN r_score >= 3                                           THEN 'Potential'
         WHEN f_score >= 3                                           THEN 'At Risk'
         ELSE 'Hibernating'
       END AS segment
FROM scored s;

CREATE OR REPLACE VIEW mart.rfm_segment_summary AS
SELECT segment,
       COUNT(*)                                                   AS customers,
       ROUND(100.0 * COUNT(*) / SUM(COUNT(*)) OVER (), 1)         AS pct_customers,
       ROUND(AVG(recency_days), 0)                                AS avg_recency_days,
       ROUND(AVG(frequency), 1)                                   AS avg_frequency,
       ROUND(AVG(monetary), 0)                                    AS avg_monetary,
       SUM(monetary)                                              AS gmv,
       ROUND(100.0 * SUM(monetary) / SUM(SUM(monetary)) OVER (), 1) AS pct_gmv
FROM mart.rfm_customers
GROUP BY segment;
