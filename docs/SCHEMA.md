# Schema, ERD and how the synthetic data is generated

> **The data is synthetic.** It comes from `data_generation/generate_data.py` (seed `2025`).
> Business patterns and data-quality problems are deliberately planted; the analyses
> measure them. Nothing here is real company data.

## Layers

| Schema | Built by | Contents |
|---|---|---|
| `raw`  | `sql/01_raw_tables.sql` + `data_generation/load_raw.py` | CSVs loaded verbatim. Every column `TEXT`, so bad values survive loading and can be counted. |
| `core` | `sql/02_core_tables.sql` (DDL) + `sql/11_*`–`15_*` cleaning + `19_*` checks | Typed, de-duplicated, standardised tables with PK / FK / CHECK constraints, plus audit tables `dq_log`, `validation_results`, `locality_alias`. See [CLEANING_REPORT.md](CLEANING_REPORT.md). |
| `mart` | `sql/9x_*` (Phase 4) | Views for the Streamlit dashboard. |

## ERD (`core` schema)

```mermaid
erDiagram
    STORES ||--o{ CUSTOMERS : "home store"
    STORES ||--o{ RIDERS : employs
    STORES ||--o{ APP_SESSIONS : serves
    STORES ||--o{ ORDERS : fulfils
    STORES ||--o{ INVENTORY_SNAPSHOTS : stocks
    CATEGORIES ||--o{ PRODUCTS : groups
    PRODUCTS ||--o{ ORDER_ITEMS : "sold as"
    PRODUCTS ||--o{ INVENTORY_SNAPSHOTS : "tracked in"
    CUSTOMERS ||--o{ APP_SESSIONS : opens
    CUSTOMERS ||--o{ ORDERS : places
    CUSTOMERS ||--o{ AB_ASSIGNMENTS : "assigned to"
    EXPERIMENTS ||--o{ AB_ASSIGNMENTS : has
    APP_SESSIONS ||--o{ FUNNEL_EVENTS : logs
    APP_SESSIONS ||--o| ORDERS : "converts to"
    ORDERS ||--|{ ORDER_ITEMS : contains
    ORDERS ||--|| DELIVERIES : "fulfilled by"
    RIDERS ||--o{ DELIVERIES : rides
    WEATHER_DAILY ||..o{ DELIVERIES : "joins on date"

    STORES {
        int store_id PK
        varchar store_code UK
        varchar locality
        date opened_date
        int area_sqft
    }
    CATEGORIES {
        int category_id PK
        varchar category_name UK
    }
    PRODUCTS {
        int product_id PK
        int category_id FK
        numeric mrp
        numeric selling_price
        numeric unit_cost
        boolean is_perishable
    }
    CUSTOMERS {
        int customer_id PK
        timestamp signup_ts
        varchar locality
        int home_store_id FK
        varchar acquisition_channel
    }
    RIDERS {
        int rider_id PK
        int store_id FK
        date joined_date
        date exit_date
        varchar vehicle_type
    }
    WEATHER_DAILY {
        date weather_date PK
        numeric rainfall_mm
        boolean is_heavy_rain
    }
    APP_SESSIONS {
        bigint session_id PK
        int customer_id FK
        int store_id FK
        timestamp session_start_ts
        varchar device_os
    }
    FUNNEL_EVENTS {
        bigint event_id PK
        bigint session_id FK
        varchar event_type
        timestamp event_ts
    }
    ORDERS {
        bigint order_id PK
        bigint session_id FK, UK
        int customer_id FK
        int store_id FK
        timestamp order_ts
        varchar order_status
        varchar payment_method
        numeric items_subtotal
        numeric delivery_fee
        numeric discount_amount
        numeric total_amount
    }
    ORDER_ITEMS {
        bigint order_item_id PK
        bigint order_id FK
        int product_id FK
        int quantity
        numeric unit_price
        numeric line_amount
    }
    DELIVERIES {
        bigint delivery_id PK
        bigint order_id FK, UK
        int rider_id FK
        int promised_minutes
        timestamp packed_ts
        timestamp picked_up_ts
        timestamp delivered_ts
        numeric distance_km
    }
    INVENTORY_SNAPSHOTS {
        date snapshot_date PK
        int store_id PK, FK
        int product_id PK, FK
        int opening_qty
        int received_qty
        int sold_qty
        int closing_qty
    }
    EXPERIMENTS {
        int experiment_id PK
        varchar experiment_name
        date start_date
        date end_date
        numeric control_threshold
        numeric treatment_threshold
    }
    AB_ASSIGNMENTS {
        int experiment_id PK, FK
        int customer_id PK, FK
        varchar variant
        timestamp assigned_ts
    }
```

## Grain of each table

| Table | One row per | Notes |
|---|---|---|
| stores | dark store | 12 stores; 6 open on 1 Jan 2025, the rest open Feb–Sep (staggered launches) |
| categories / products | category / SKU | 12 categories, 124 SKUs (6 are slow-moving "dud" SKUs) |
| customers | customer | signs up on first app session; `home_store_id` serves them |
| riders | rider stint | riders churn; pools are topped up monthly |
| weather_daily | calendar day | Bengaluru rainfall; heavy rain = ≥ 30 mm |
| app_sessions | app visit | every session belongs to one customer and one store |
| funnel_events | session × stage reached | `session_start → product_view → add_to_cart → checkout → order_placed` |
| orders | placed order | 1:1 with the session it came from; `delivered` or `cancelled` |
| order_items | order × product | quantities merged per product |
| deliveries | order | 1:1 with orders; promise = 10 min; timestamps NULL for cancelled orders; `time_quality` says whether the row is usable for SLA analysis |
| inventory_snapshots | store × product × day | only days the store was open; `opening + received − sold = closing` |
| experiments / ab_assignments | experiment / customer in experiment | customer-level randomisation |

## Money & derived fields

- `items_subtotal = Σ line_amount`, `line_amount = quantity × unit_price`
- `delivery_fee = ₹30` if `items_subtotal < free-delivery threshold` (₹199; ₹149 for treatment customers during the test)
- `total_amount = items_subtotal + delivery_fee − discount_amount`
- Discounts: first order 20% (cap ₹50); 8% of other orders get 10% off (cap ₹75)
- **GMV** in this project = `SUM(total_amount)` of delivered orders (defined formally in Phase 3)

## How the generator works (and what it plants)

The generator runs these steps in order, each a function in `generate_data.py`;
all knobs are in `config.py`.

1. **Calendar & weather.** Every hour of 2025 gets a demand weight =
   hour-of-day profile (evening peak 18–21h) × weekday profile (Sat/Sun +22–25%) ×
   month profile × festival multiplier (Sankranti, Ugadi, Ganesh Chaturthi, Dussehra,
   **Diwali ×1.9**, New Year's Eve). Rain probability and intensity peak in Jun–Oct.
2. **Stores, products, riders.** Store attributes control demand, delivery distance,
   picking speed, flood sensitivity and inventory discipline.
   *Planted weak spots:* Electronic City (low demand, long distances), Whitefield and
   Bellandur (flood-prone → slow in rain), Hebbal and Marathahalli (poor stock planning).
3. **Customers.** 24,000 sign-ups spread over stores and days: store demand × launch buzz
   after a store opens × company growth × festivals. Each customer gets a **hidden segment**
   (power / regular / occasional) controlling visit frequency, basket size and lifetime.
   Lifetime is exponential → **churn** emerges naturally. Segments are not exported;
   RFM must rediscover them.
4. **Sessions.** A time-varying Poisson process per customer between sign-up and churn,
   so visits land on evenings, weekends and festivals in proportion to demand.
5. **A/B test.** Customers active between 7 Jul and 3 Aug 2025 are randomised 50/50:
   control keeps the ₹199 free-delivery threshold, treatment gets ₹149.
6. **Funnel & carts.** Stage probabilities per session; basket lines drawn from that day's
   product mix (summer drinks/ice-cream, festive pooja items & sweets).
   Two mechanisms make the threshold matter:
   - **Basket padding:** carts up to ₹70 below the threshold add a cheap item 38% of the time.
   - **Fee abandonment:** if a ₹30 fee applies, checkout→order probability × 0.78.
7. **Inventory.** Daily order-up-to policy per store × SKU. Some replenishments arrive
   short (more often in badly run stores and during festivals). The forecast is an average
   of *sales*, not demand — after a stock-out it under-orders. Order lines exceeding stock
   are cut (**lost sales**); orders that lose every line disappear.
8. **Orders.** Fees, discounts, payment method, cancellations (higher on heavy-rain days).
9. **Deliveries.** Time = pick/pack (+ surge when the store-hour is busy) + wait for rider
   + travel (distance ÷ speed; speed falls at peak hours, in monsoon months, on rainy days,
   with flood-prone stores hit hardest, and for riders in their first 3 weeks) + handover
   + occasional incidents (gate/lift/address problems).
10. **Funnel events.** One row per stage reached, with realistic gaps between stages.
11. **Data-quality issues** are planted last (`dirty.py`) and every one is logged with its
    row count in `data/raw/generation_manifest.json`.

### Planted data-quality issues

| Table | Issue | How to detect |
|---|---|---|
| customers | locality spelled inconsistently (`HSR`, `H.S.R. Layout`, `Whitefeild`, …) | > 12 distinct localities |
| customers | missing `acquisition_channel` | `IS NULL` |
| customers / orders / order_items / funnel_events / inventory | exact duplicate rows | `GROUP BY key HAVING COUNT(*) > 1` |
| products | missing `unit_cost`; `mrp` and `selling_price` swapped | `IS NULL`; `selling_price > mrp` |
| app_sessions | `device_os` casing / whitespace (`ANDROID`, ` android`) | > 2 distinct values |
| orders | `order_ts` in `DD-MM-YYYY` format; epoch default `1970-01-01 05:30:00` | pattern match; `< '2025-01-01'` |
| orders | `payment_method` casing / whitespace; missing `total_amount` | distinct values; `IS NULL` |
| order_items | negative `quantity` (sign error); orphan rows | `quantity <= 0`; anti-join to orders |
| deliveries | missing `delivered_ts`; delivered before picked up; hours-long durations; unknown rider 9999 | null/ordering/duration checks; anti-join to riders |
| inventory_snapshots | negative `closing_qty` | `< 0`; recompute from the balance equation |

Exact counts are in `data/raw/generation_manifest.json`.

### Honest limitations of the synthetic data

- Scale is reduced (~112k orders/year across 12 stores ≈ 30–40 orders per store per day;
  real dark stores do far more). Rates and shapes matter here, not absolute volume.
- Customers only order from their home store; there is no cross-store behaviour.
- Late deliveries do not feed back into churn (in reality they likely would).
- A customer decides to order before learning an item is out of stock; real apps show
  stock earlier. Prices are constant through the year.
