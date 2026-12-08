-- =====================================================================
-- File:      01_raw_tables.sql
-- Purpose:   Staging tables that mirror data/raw/*.csv column-for-column.
-- Approach:  Every column is TEXT on purpose. Raw data contains bad dates
--            (e.g. '14-03-2025 19:05:11'), blanks, negative quantities and
--            mixed-case labels. If we typed these columns, COPY would reject
--            rows and we would silently lose evidence of the problems.
--            Typing happens in the cleaning step (10_* files).
-- Caveats:   No keys or constraints here — duplicates and orphans are expected.
-- =====================================================================

CREATE TABLE raw.stores (
    store_id           TEXT,
    store_code         TEXT,
    store_name         TEXT,
    locality           TEXT,
    city               TEXT,
    opened_date        TEXT,
    area_sqft          TEXT,
    latitude           TEXT,
    longitude          TEXT
);

CREATE TABLE raw.categories (
    category_id        TEXT,
    category_name      TEXT
);

CREATE TABLE raw.products (
    product_id         TEXT,
    product_name       TEXT,
    category_id        TEXT,
    mrp                TEXT,
    selling_price      TEXT,
    unit_cost          TEXT,
    is_perishable      TEXT
);

CREATE TABLE raw.customers (
    customer_id         TEXT,
    signup_ts           TEXT,
    locality            TEXT,
    home_store_id       TEXT,
    acquisition_channel TEXT
);

CREATE TABLE raw.riders (
    rider_id           TEXT,
    store_id           TEXT,
    joined_date        TEXT,
    exit_date          TEXT,
    vehicle_type       TEXT
);

CREATE TABLE raw.weather_daily (
    weather_date       TEXT,
    rainfall_mm        TEXT,
    is_heavy_rain      TEXT
);

CREATE TABLE raw.app_sessions (
    session_id         TEXT,
    customer_id        TEXT,
    store_id           TEXT,
    session_start_ts   TEXT,
    device_os          TEXT
);

CREATE TABLE raw.funnel_events (
    event_id           TEXT,
    session_id         TEXT,
    event_type         TEXT,
    event_ts           TEXT
);

CREATE TABLE raw.orders (
    order_id           TEXT,
    session_id         TEXT,
    customer_id        TEXT,
    store_id           TEXT,
    order_ts           TEXT,
    order_status       TEXT,
    payment_method     TEXT,
    items_subtotal     TEXT,
    delivery_fee       TEXT,
    discount_amount    TEXT,
    total_amount       TEXT
);

CREATE TABLE raw.order_items (
    order_item_id      TEXT,
    order_id           TEXT,
    product_id         TEXT,
    quantity           TEXT,
    unit_price         TEXT,
    line_amount        TEXT
);

CREATE TABLE raw.deliveries (
    delivery_id        TEXT,
    order_id           TEXT,
    rider_id           TEXT,
    promised_minutes   TEXT,
    packed_ts          TEXT,
    picked_up_ts       TEXT,
    delivered_ts       TEXT,
    distance_km        TEXT
);

CREATE TABLE raw.inventory_snapshots (
    snapshot_date      TEXT,
    store_id           TEXT,
    product_id         TEXT,
    opening_qty        TEXT,
    received_qty       TEXT,
    sold_qty           TEXT,
    closing_qty        TEXT
);

CREATE TABLE raw.experiments (
    experiment_id        TEXT,
    experiment_name      TEXT,
    hypothesis           TEXT,
    start_date           TEXT,
    end_date             TEXT,
    control_threshold    TEXT,
    treatment_threshold  TEXT
);

CREATE TABLE raw.ab_assignments (
    experiment_id      TEXT,
    customer_id        TEXT,
    variant            TEXT,
    assigned_ts        TEXT
);
