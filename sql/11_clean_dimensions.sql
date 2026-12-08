-- =====================================================================
-- File:      11_clean_dimensions.sql
-- Business question: Can we trust the master data (stores, products,
--            customers, riders, weather, experiments) that every analysis
--            joins to?
-- Approach:  For each table: (1) count each problem in raw and write it to
--            core.dq_log, (2) INSERT the fixed rows into core.
--            Duplicates   -> keep one row per key with ROW_NUMBER().
--            Localities   -> normalise text, then map via exact match,
--                            a reviewed alias list, or a "store name + suffix"
--                            prefix match (e.g. 'Koramangala 5th Block').
--            Swapped MRP  -> the larger value is MRP; order_items confirms the
--                            smaller value is what customers actually paid.
--            Missing cost -> category average cost-to-price ratio x price.
-- Output:    core.stores, categories, products, customers, riders,
--            weather_daily, experiments, locality_alias (+ dq_log rows).
-- Caveats:   Imputed unit_cost is an estimate (affects margin, not GMV).
--            Missing acquisition_channel becomes 'unknown' (not guessed).
-- =====================================================================

-- ---------- stores / categories (clean in source; just typed) --------
INSERT INTO core.stores
SELECT CAST(store_id AS INTEGER), store_code, store_name, locality, city,
       CAST(opened_date AS DATE), CAST(area_sqft AS INTEGER),
       CAST(latitude AS NUMERIC(8,5)), CAST(longitude AS NUMERIC(8,5))
FROM raw.stores;

INSERT INTO core.categories
SELECT CAST(category_id AS INTEGER), TRIM(category_name)
FROM raw.categories;

-- ---------- products --------------------------------------------------
INSERT INTO core.dq_log (sql_file, table_name, issue, rows_affected, action_taken)
SELECT '11_clean_dimensions', 'products', 'selling_price greater than mrp (values swapped)',
       COUNT(*), 'swapped back: mrp = larger value, selling_price = smaller (matches order_items.unit_price)'
FROM raw.products
WHERE CAST(selling_price AS NUMERIC) > CAST(mrp AS NUMERIC);

INSERT INTO core.dq_log (sql_file, table_name, issue, rows_affected, action_taken)
SELECT '11_clean_dimensions', 'products', 'missing unit_cost',
       COUNT(*), 'imputed = selling_price x category average (unit_cost / selling_price)'
FROM raw.products
WHERE unit_cost IS NULL;

INSERT INTO core.products
WITH typed AS (
    SELECT CAST(product_id AS INTEGER)    AS product_id,
           product_name,
           CAST(category_id AS INTEGER)   AS category_id,
           CAST(mrp AS NUMERIC(10,2))           AS raw_mrp,
           CAST(selling_price AS NUMERIC(10,2)) AS raw_price,
           CAST(unit_cost AS NUMERIC(10,2))     AS unit_cost,
           CAST(is_perishable AS BOOLEAN)       AS is_perishable
    FROM raw.products
),
fixed AS (
    SELECT product_id, product_name, category_id, unit_cost, is_perishable,
           CASE WHEN raw_price > raw_mrp THEN raw_price ELSE raw_mrp   END AS mrp,
           CASE WHEN raw_price > raw_mrp THEN raw_mrp   ELSE raw_price END AS selling_price
    FROM typed
),
category_cost_ratio AS (            -- rows with a known cost only
    SELECT category_id, AVG(unit_cost / selling_price) AS cost_ratio
    FROM fixed
    WHERE unit_cost IS NOT NULL
    GROUP BY category_id
)
SELECT f.product_id, f.product_name, f.category_id, f.mrp, f.selling_price,
       COALESCE(f.unit_cost, ROUND(f.selling_price * r.cost_ratio, 2)) AS unit_cost,
       f.is_perishable
FROM fixed f
JOIN category_cost_ratio r ON r.category_id = f.category_id;

-- ---------- locality alias list (reviewed by hand) ---------------------
-- Keys are already normalised: lower-case, '.' removed, '-' replaced by space.
INSERT INTO core.locality_alias (alias_key, locality) VALUES
    ('koramangla',       'Koramangala'),
    ('hsr',              'HSR Layout'),
    ('btm',              'BTM Layout'),
    ('btm 2nd stage',    'BTM Layout'),
    ('belandur',         'Bellandur'),
    ('indira nagar',     'Indiranagar'),
    ('jaya nagar',       'Jayanagar'),
    ('marathalli',       'Marathahalli'),
    ('marthahalli',      'Marathahalli'),
    ('white field',      'Whitefield'),
    ('whitefeild',       'Whitefield'),
    ('malleswaram',      'Malleshwaram'),
    ('electronics city', 'Electronic City'),
    ('e city',           'Electronic City'),
    ('hebbala',          'Hebbal');

-- ---------- customers -------------------------------------------------
INSERT INTO core.dq_log (sql_file, table_name, issue, rows_affected, action_taken)
SELECT '11_clean_dimensions', 'customers', 'exact duplicate rows',
       COUNT(*) - COUNT(DISTINCT customer_id), 'kept one row per customer_id (ROW_NUMBER)'
FROM raw.customers;

INSERT INTO core.dq_log (sql_file, table_name, issue, rows_affected, action_taken)
SELECT '11_clean_dimensions', 'customers', 'locality not in standard spelling',
       COUNT(*), 'mapped to store locality via exact / alias / prefix match'
FROM (SELECT DISTINCT * FROM raw.customers) c
WHERE c.locality NOT IN (SELECT locality FROM core.stores);

INSERT INTO core.dq_log (sql_file, table_name, issue, rows_affected, action_taken)
SELECT '11_clean_dimensions', 'customers', 'missing acquisition_channel',
       COUNT(*), 'set to ''unknown'' (not imputed: channel cannot be inferred)'
FROM (SELECT DISTINCT * FROM raw.customers) c
WHERE c.acquisition_channel IS NULL OR TRIM(c.acquisition_channel) = '';

INSERT INTO core.customers
WITH dedup AS (
    SELECT c.*,
           ROW_NUMBER() OVER (PARTITION BY customer_id ORDER BY signup_ts) AS rn
    FROM raw.customers c
),
normalised AS (
    SELECT d.*,
           LOWER(TRIM(REPLACE(REPLACE(d.locality, '.', ''), '-', ' '))) AS loc_key
    FROM dedup d
    WHERE rn = 1
),
canon AS (
    SELECT locality, LOWER(locality) AS loc_key FROM core.stores
)
SELECT CAST(n.customer_id AS INTEGER),
       CAST(n.signup_ts AS TIMESTAMP),
       COALESCE(exact.locality, alias.locality, prefix.locality, home.locality) AS locality,
       CAST(n.home_store_id AS INTEGER),
       COALESCE(NULLIF(TRIM(n.acquisition_channel), ''), 'unknown')
FROM normalised n
LEFT JOIN canon               exact  ON exact.loc_key  = n.loc_key
LEFT JOIN core.locality_alias alias  ON alias.alias_key = n.loc_key
LEFT JOIN canon               prefix ON n.loc_key LIKE prefix.loc_key || ' %'   -- 'jp nagar 6th phase'
JOIN core.stores              home   ON home.store_id = CAST(n.home_store_id AS INTEGER);

-- Safety net: how many customers needed the home-store fallback (should be 0;
-- if not, extend the alias list above).
INSERT INTO core.dq_log (sql_file, table_name, issue, rows_affected, action_taken)
WITH canon AS (SELECT LOWER(locality) AS loc_key FROM core.stores),
keys AS (
    SELECT DISTINCT customer_id, LOWER(TRIM(REPLACE(REPLACE(locality, '.', ''), '-', ' '))) AS loc_key
    FROM raw.customers
)
SELECT '11_clean_dimensions', 'customers', 'locality not resolvable by any rule',
       COUNT(*), 'fell back to home store locality'
FROM keys k
WHERE k.loc_key NOT IN (SELECT loc_key FROM canon)
  AND k.loc_key NOT IN (SELECT alias_key FROM core.locality_alias)
  AND NOT EXISTS (SELECT 1 FROM canon c WHERE k.loc_key LIKE c.loc_key || ' %');

-- ---------- riders, weather, experiments (typed only) ------------------
INSERT INTO core.riders
SELECT CAST(rider_id AS INTEGER), CAST(store_id AS INTEGER),
       CAST(joined_date AS DATE), CAST(exit_date AS DATE), vehicle_type
FROM raw.riders;

INSERT INTO core.weather_daily
SELECT CAST(weather_date AS DATE), CAST(rainfall_mm AS NUMERIC(6,1)), CAST(is_heavy_rain AS BOOLEAN)
FROM raw.weather_daily;

INSERT INTO core.experiments
SELECT CAST(experiment_id AS INTEGER), experiment_name, hypothesis,
       CAST(start_date AS DATE), CAST(end_date AS DATE),
       CAST(control_threshold AS NUMERIC(10,2)), CAST(treatment_threshold AS NUMERIC(10,2))
FROM raw.experiments;
