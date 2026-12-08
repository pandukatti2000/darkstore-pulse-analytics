-- =====================================================================
-- File:      02_core_tables.sql
-- Purpose:   Typed, constrained target tables for cleaned data.
-- Approach:  Star-ish OLTP model: dimensions (stores, categories, products,
--            customers, riders, weather_daily, experiments) and facts
--            (app_sessions, funnel_events, orders, order_items, deliveries,
--            inventory_snapshots, ab_assignments).
--            PK/FK/CHECK constraints act as the final validation gate: if the
--            cleaning SQL misses something, the INSERT fails loudly.
-- Caveats:   Tables are empty until the 1x_* cleaning files run.
--            This file drops and recreates schema core, so re-running it
--            (via scripts/run_sql.py --all-cleaning) rebuilds everything.
--            Standard SQL types only (ports to MySQL with minor edits:
--            BOOLEAN -> TINYINT(1), GENERATED ... AS IDENTITY -> AUTO_INCREMENT).
-- =====================================================================

DROP SCHEMA IF EXISTS core CASCADE;   -- CASCADE also drops dependent mart views
CREATE SCHEMA core;

-- ---------- Audit / reference ---------------------------------------

-- One row per data-quality issue found during cleaning (filled by 1x_* files).
CREATE TABLE core.dq_log (
    log_id         INTEGER      GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    sql_file       VARCHAR(40)  NOT NULL,
    table_name     VARCHAR(40)  NOT NULL,
    issue          VARCHAR(200) NOT NULL,
    rows_affected  INTEGER      NOT NULL,
    action_taken   VARCHAR(300) NOT NULL
);

-- Known misspellings / short forms of localities, after normalisation
-- (lower-case, '.' removed, '-' -> space). Filled in 11_clean_dimensions.sql.
CREATE TABLE core.locality_alias (
    alias_key  VARCHAR(60) PRIMARY KEY,
    locality   VARCHAR(50) NOT NULL
);

-- One row per automated check in 19_validation_checks.sql.
CREATE TABLE core.validation_results (
    check_id    INTEGER      PRIMARY KEY,
    check_name  VARCHAR(200) NOT NULL,
    expected    VARCHAR(50)  NOT NULL,
    actual      VARCHAR(50)  NOT NULL,
    passed      BOOLEAN      NOT NULL
);

-- ---------- Dimensions ----------------------------------------------

CREATE TABLE core.stores (
    store_id      INTEGER      PRIMARY KEY,
    store_code    VARCHAR(20)  NOT NULL UNIQUE,
    store_name    VARCHAR(100) NOT NULL,
    locality      VARCHAR(50)  NOT NULL,
    city          VARCHAR(50)  NOT NULL,
    opened_date   DATE         NOT NULL,
    area_sqft     INTEGER      NOT NULL CHECK (area_sqft > 0),
    latitude      NUMERIC(8,5),
    longitude     NUMERIC(8,5)
);

CREATE TABLE core.categories (
    category_id   INTEGER      PRIMARY KEY,
    category_name VARCHAR(50)  NOT NULL UNIQUE
);

CREATE TABLE core.products (
    product_id     INTEGER       PRIMARY KEY,
    product_name   VARCHAR(100)  NOT NULL,
    category_id    INTEGER       NOT NULL REFERENCES core.categories(category_id),
    mrp            NUMERIC(10,2) NOT NULL CHECK (mrp > 0),
    selling_price  NUMERIC(10,2) NOT NULL CHECK (selling_price > 0),
    unit_cost      NUMERIC(10,2) NOT NULL CHECK (unit_cost > 0),
    is_perishable  BOOLEAN       NOT NULL,
    CHECK (selling_price <= mrp)
);

CREATE TABLE core.customers (
    customer_id         INTEGER     PRIMARY KEY,
    signup_ts           TIMESTAMP   NOT NULL,
    locality            VARCHAR(50) NOT NULL,   -- standardised to stores.locality spelling
    home_store_id       INTEGER     NOT NULL REFERENCES core.stores(store_id),
    acquisition_channel VARCHAR(30) NOT NULL    -- 'unknown' when missing in source
);

CREATE TABLE core.riders (
    rider_id      INTEGER     PRIMARY KEY,
    store_id      INTEGER     NOT NULL REFERENCES core.stores(store_id),
    joined_date   DATE        NOT NULL,
    exit_date     DATE,                         -- NULL = still active at end of 2025
    vehicle_type  VARCHAR(20) NOT NULL,
    CHECK (exit_date IS NULL OR exit_date >= joined_date)
);

CREATE TABLE core.weather_daily (
    weather_date  DATE         PRIMARY KEY,
    rainfall_mm   NUMERIC(6,1) NOT NULL CHECK (rainfall_mm >= 0),
    is_heavy_rain BOOLEAN      NOT NULL
);

CREATE TABLE core.experiments (
    experiment_id        INTEGER      PRIMARY KEY,
    experiment_name      VARCHAR(100) NOT NULL,
    hypothesis           VARCHAR(500) NOT NULL,
    start_date           DATE         NOT NULL,
    end_date             DATE         NOT NULL,
    control_threshold    NUMERIC(10,2) NOT NULL,
    treatment_threshold  NUMERIC(10,2) NOT NULL,
    CHECK (end_date >= start_date)
);

-- ---------- Facts ----------------------------------------------------

CREATE TABLE core.app_sessions (
    session_id        BIGINT      PRIMARY KEY,
    customer_id       INTEGER     NOT NULL REFERENCES core.customers(customer_id),
    store_id          INTEGER     NOT NULL REFERENCES core.stores(store_id),
    session_start_ts  TIMESTAMP   NOT NULL,
    device_os         VARCHAR(10) NOT NULL
);

CREATE TABLE core.funnel_events (
    event_id    BIGINT      PRIMARY KEY,
    session_id  BIGINT      NOT NULL REFERENCES core.app_sessions(session_id),
    event_type  VARCHAR(20) NOT NULL CHECK (event_type IN
                ('session_start','product_view','add_to_cart','checkout','order_placed')),
    event_ts    TIMESTAMP   NOT NULL,
    UNIQUE (session_id, event_type)            -- one row per stage reached
);

CREATE TABLE core.orders (
    order_id         BIGINT        PRIMARY KEY,
    session_id       BIGINT        NOT NULL UNIQUE REFERENCES core.app_sessions(session_id),
    customer_id      INTEGER       NOT NULL REFERENCES core.customers(customer_id),
    store_id         INTEGER       NOT NULL REFERENCES core.stores(store_id),
    order_ts         TIMESTAMP     NOT NULL,
    order_status     VARCHAR(12)   NOT NULL CHECK (order_status IN ('delivered','cancelled')),
    payment_method   VARCHAR(10)   NOT NULL,
    items_subtotal   NUMERIC(10,2) NOT NULL CHECK (items_subtotal > 0),
    delivery_fee     NUMERIC(10,2) NOT NULL CHECK (delivery_fee >= 0),
    discount_amount  NUMERIC(10,2) NOT NULL CHECK (discount_amount >= 0),
    total_amount     NUMERIC(10,2) NOT NULL CHECK (total_amount >= 0)
);

CREATE TABLE core.order_items (
    order_item_id  BIGINT        PRIMARY KEY,
    order_id       BIGINT        NOT NULL REFERENCES core.orders(order_id),
    product_id     INTEGER       NOT NULL REFERENCES core.products(product_id),
    quantity       INTEGER       NOT NULL CHECK (quantity > 0),
    unit_price     NUMERIC(10,2) NOT NULL CHECK (unit_price > 0),
    line_amount    NUMERIC(10,2) NOT NULL CHECK (line_amount > 0),
    UNIQUE (order_id, product_id)
);

CREATE TABLE core.deliveries (
    delivery_id       BIGINT       PRIMARY KEY,
    order_id          BIGINT       NOT NULL UNIQUE REFERENCES core.orders(order_id),
    rider_id          INTEGER      REFERENCES core.riders(rider_id),  -- NULL if cancelled, or rider unknown in source
    promised_minutes  INTEGER      NOT NULL CHECK (promised_minutes > 0),
    packed_ts         TIMESTAMP,
    picked_up_ts      TIMESTAMP,
    delivered_ts      TIMESTAMP,                                     -- NULL for cancelled orders
    distance_km       NUMERIC(5,2) NOT NULL CHECK (distance_km > 0),
    -- Can this row be used for delivery-time / SLA analysis?
    --   valid | not_delivered (cancelled) | missing_timestamp | clock_skew | implausible_duration
    -- Bad timestamps are flagged, not deleted: the order still happened and still counts for GMV.
    time_quality      VARCHAR(25)  NOT NULL CHECK (time_quality IN
                      ('valid','not_delivered','missing_timestamp','clock_skew','implausible_duration')),
    CHECK (time_quality <> 'valid'
           OR (delivered_ts IS NOT NULL AND delivered_ts >= picked_up_ts AND picked_up_ts >= packed_ts))
);

CREATE TABLE core.inventory_snapshots (
    snapshot_date  DATE    NOT NULL,
    store_id       INTEGER NOT NULL REFERENCES core.stores(store_id),
    product_id     INTEGER NOT NULL REFERENCES core.products(product_id),
    opening_qty    INTEGER NOT NULL CHECK (opening_qty  >= 0),
    received_qty   INTEGER NOT NULL CHECK (received_qty >= 0),
    sold_qty       INTEGER NOT NULL CHECK (sold_qty     >= 0),
    closing_qty    INTEGER NOT NULL CHECK (closing_qty  >= 0),
    PRIMARY KEY (snapshot_date, store_id, product_id),
    CHECK (opening_qty + received_qty - sold_qty = closing_qty)    -- stock must balance
);

CREATE TABLE core.ab_assignments (
    experiment_id  INTEGER     NOT NULL REFERENCES core.experiments(experiment_id),
    customer_id    INTEGER     NOT NULL REFERENCES core.customers(customer_id),
    variant        VARCHAR(10) NOT NULL CHECK (variant IN ('control','treatment')),
    assigned_ts    TIMESTAMP   NOT NULL,
    PRIMARY KEY (experiment_id, customer_id)
);
