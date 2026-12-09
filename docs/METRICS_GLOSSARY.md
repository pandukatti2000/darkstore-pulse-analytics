# Metrics Glossary

> Single source of truth for metric definitions in DarkStore Pulse (synthetic data).
> Every analysis in `sql/2x_*.sql`, the dashboard, and the "Ask DarkStore" assistant
> use these definitions. If a definition changes, change it here and in the SQL together.

## Data rules that apply to every metric

| Rule | Why |
|---|---|
| Revenue metrics use **delivered orders only** (`core.orders.order_status = 'delivered'`) | Cancelled orders were never paid for. |
| Delivery-time / SLA metrics use only `core.deliveries.time_quality = 'valid'` | Excludes cancelled orders and corrupted timestamps (~0.7% of delivered orders; see CLEANING_REPORT.md). |
| Period = calendar 2025; timestamps are IST | — |
| Money in INR (Rs) | — |

## Business KPIs — `sql/21_business_kpis.sql`

| Metric | Definition | SQL / view |
|---|---|---|
| **GMV** (gross merchandise value) | `SUM(quantity × unit_price)` on delivered orders, **before discounts, excluding delivery fees**. Equal to `SUM(items_subtotal)` (validation check #8). | `mart.delivered_orders.gmv` |
| **Net revenue** | GMV − discounts − refunds + delivery fees. The dataset has no refunds (refunds = 0). Reported separately from GMV. | `mart.delivered_orders.net_revenue` |
| **AOV** (average order value) | GMV ÷ number of delivered orders | `mart.kpi_*.aov` |
| **Orders per day** | Delivered orders ÷ calendar days (company) or ÷ days the store was open (store) | `kpi_monthly.orders_per_day`, `kpi_store_scorecard.orders_per_open_day` |
| **Active customers** (month) | Distinct customers with ≥ 1 delivered order in the month | `kpi_monthly.active_customers` |
| **New customers** (month) | Customers whose first delivered order is in the month | `kpi_monthly.new_customers` |
| **Repeat rate** | % of ordering customers with ≥ 2 delivered orders in the period | `kpi_overall.repeat_rate_pct`, `kpi_store_scorecard.repeat_rate_pct` |
| **Ordered again within 30 days** (monthly) | For each customer's first delivered order in month M: % who placed another delivered order within 30 days. December is NULL (incomplete window). | `kpi_monthly.ordered_again_30d_pct` |
| **Cancel rate** | Cancelled orders ÷ all placed orders | `kpi_store_scorecard.cancel_rate_pct` |
| **MoM GMV growth** | (GMV this month − GMV last month) ÷ GMV last month, via `LAG` | `kpi_monthly.gmv_mom_growth_pct` |

## Delivery SLA — `sql/22_delivery_sla.sql`

| Metric | Definition |
|---|---|
| **Promise** | 10 minutes (`deliveries.promised_minutes`) |
| **Delivery time** | `delivered_ts − order_ts` (order placed → doorstep) |
| **On-time %** | % of valid deliveries with delivery time ≤ 10 minutes |
| **Pick/pack time** | `packed_ts − order_ts` |
| **Rider wait** | `picked_up_ts − packed_ts` |
| **Last mile** | `delivered_ts − picked_up_ts` (travel + handover) |
| **Bottleneck** | Stage with the largest gap between late and on-time deliveries |
| **Day type** | `heavy_rain` if `is_heavy_rain` (≥ 30 mm); `rain` if rainfall ≥ 2.5 mm (IMD rainy-day definition); else `dry` |
| **Monsoon months** | June–September |

## Customers — `sql/23_customer_cohorts.sql`, `sql/24_rfm_segmentation.sql`

| Metric | Definition |
|---|---|
| **Cohort** | Month of the customer's first delivered order |
| **Month number (k)** | Calendar months between cohort month and activity month (0 = cohort month) |
| **Retention % (k)** | Customers of the cohort with ≥ 1 delivered order in month k ÷ cohort size |
| **Order gap** | Days between a customer's consecutive delivered orders (`LAG`) |
| **Recency** | Days from last delivered order to 2025-12-31 |
| **Frequency** | Number of delivered orders |
| **Monetary** | GMV of delivered orders |
| **R / M score** | `NTILE(5)`, 5 = best |
| **F score** | Fixed thresholds: 1 order = 1, 2 = 2, 3–4 = 3, 5–9 = 4, 10+ = 5 |
| **Segments** | Champions (R≥4, F≥4) · Loyal (R≥3, F≥3) · New (R≥4, first order since 1 Nov) · Potential (R≥3) · At Risk (F≥3) · Hibernating (rest) — first match wins |

## Funnel — `sql/25_conversion_funnel.sql`

| Metric | Definition |
|---|---|
| **Stages** | session_start → product_view → add_to_cart → checkout → order_placed |
| **Session conversion** | Sessions reaching `order_placed` ÷ all sessions (order counted even if later cancelled) |
| **Step conversion** | Sessions reaching a stage ÷ sessions reaching the previous stage |
| **Drop-off** | 100 − step conversion |
| **First session** | The customer's earliest app session |

## A/B test — `sql/26_ab_test_free_delivery.sql`

| Item | Definition |
|---|---|
| **Experiment** | Free-delivery threshold Rs 199 (control) vs Rs 149 (treatment), 2025-07-07 to 2025-08-03 |
| **Unit** | Customer (randomisation unit = analysis unit) |
| **Exposed user** | Customer in `core.ab_assignments` (assigned at their first session in the window) |
| **Primary: conversion per exposed user** | % of exposed customers with ≥ 1 order from a session in the window |
| **Guardrail: AOV** | GMV ÷ delivered orders in the window |
| **Guardrail: delivery-fee revenue per user** | Total delivery fees (delivered orders) ÷ exposed users |
| **Guardrail: net revenue per user** | Total net revenue (delivered orders) ÷ exposed users, zeros included |
| **Test** | Two-sided, alpha = 0.05, 95% CI; two-proportion z-test (conversion), Welch z-test (means) |
| **SRM check** | Chi-square vs 50/50, 1 df, critical value 3.841 |
| **Ship rule** | No SRM AND conversion up significantly AND net revenue per user not down by more than 2% |

## Inventory — `sql/27_inventory_health.sql`

| Metric | Definition |
|---|---|
| **Stock-out day** | Store × product × day with `closing_qty = 0` |
| **Stock-out rate** | Stock-out days ÷ store-product-days observed |
| **Expected units** | Average daily units sold on in-stock days over the previous 28 days (same store × product) |
| **Lost units (estimate)** | On stock-out days: max(expected units − units sold, 0). A **lower bound**: captures only a fraction of true lost demand (see ANALYSIS_RESULTS.md). |
| **Lost revenue (estimate)** | Lost units × selling price |
| **Dead stock** | Store × product with stock on 31 Dec and zero units sold in the last 60 days; valued at unit cost |

## Store zones — `sql/28_store_zones.sql`

| Term | Definition |
|---|---|
| **km from centre** | Straight-line distance from MG Road (12.9757 N, 77.6056 E), equirectangular approximation, 1 decimal |
| **Bearing** | Compass direction from MG Road to the store, 0–360° (0 = north, 90 = east) |
| **Zone** | Computed, not hand-assigned: **Central** if within 4 km of MG Road; otherwise the 45° compass slice of the bearing: North, North-East, East, South-East, South, South-West, West, North-West. With 12 stores: Central = Indiranagar; North = Hebbal; North-West = Malleshwaram; East = Marathahalli, Whitefield; South-East = Koramangala, HSR Layout, Bellandur; South = BTM Layout, JP Nagar, Electronic City; South-West = Jayanagar. No store is North-East or West. |
| **Broad area** | "South Bengaluru" = South + South-East + South-West (same idea for North, East, West); the assistant says when it does this |
| **Zone-level rate** | Re-computed from the stores' counts (e.g. on-time deliveries ÷ deliveries across the zone's stores), never an average of the stores' percentages |
