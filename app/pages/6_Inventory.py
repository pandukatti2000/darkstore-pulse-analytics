import json

import plotly.graph_objects as go
import streamlit as st

from lib.data import ROOT, query
from lib.theme import MUTED, SERIES, inr, pct
from lib.ui import chart, page_header, source

page_header("Inventory Health", "How often do products go out of stock, what does it cost, and how much cash "
                                "sits in dead stock?")

by_store = query("SELECT * FROM mart.inv_by_store ORDER BY stockout_rate_pct")
totals = query("""SELECT ROUND(100.0 * SUM(is_stockout) / COUNT(*), 2) AS stockout_rate_pct,
                         ROUND(SUM(lost_units_est), 0) AS lost_units, ROUND(SUM(lost_revenue_est), 0) AS lost_rev
                  FROM mart.inv_daily""").iloc[0]
dead = query("SELECT * FROM mart.inv_dead_stock ORDER BY stock_value_at_cost DESC")
true_lost = json.loads((ROOT / "data" / "raw" / "generation_manifest.json").read_text())[
    "lost_units_due_to_stockouts"]

c = st.columns(4)
c[0].metric("Stock-out rate", pct(totals.stockout_rate_pct, 2), "of store-SKU-days", delta_color="off")
c[1].metric("Estimated lost revenue", inr(totals.lost_rev), "lower bound", delta_color="off")
c[2].metric("Dead stock at cost", inr(dead.stock_value_at_cost.sum()), f"{len(dead)} store-SKUs",
            delta_color="off")
c[3].metric("Estimate captures", f"{100 * totals.lost_units / true_lost:.1f}%",
            f"{totals.lost_units:,.0f} of {true_lost:,} true lost units", delta_color="off")
st.caption("Lost sales cannot be observed: customers simply could not buy. The estimate (28-day in-stock "
           "average on stock-out days) is compared with the true lost units the generator recorded, which "
           "only synthetic data allows. It captures a small share because stock-outs happen on high-demand "
           "days and an end-of-day snapshot cannot see demand after the shelf empties. Treat it as a floor.")

st.subheader("Stock-outs by store")
avg = totals.stockout_rate_pct
colors = [SERIES[0] if v > avg else MUTED for v in by_store.stockout_rate_pct]
by_store["store"] = by_store.store_name.str.replace("DarkStore Pulse ", "")
fig = go.Figure(go.Bar(
    x=by_store.stockout_rate_pct, y=by_store.store, orientation="h", marker_color=colors,
    customdata=by_store[["stockout_days", "lost_revenue_est"]],
    hovertemplate="%{y}<br>%{x:.2f}% of store-SKU-days out of stock<br>%{customdata[0]:,} stock-out days"
                  "<br>est. lost revenue ₹%{customdata[1]:,.0f}<extra></extra>"))
fig.add_vline(x=avg, line_width=1, line_color="#666666")
fig.update_layout(title="Stock-out rate by store (blue = above overall rate)", height=420)
fig.update_xaxes(ticksuffix="%")
chart(fig, by_store.drop(columns=["store"]))
source("sql/27_inventory_health.sql → mart.inv_by_store")

left, right = st.columns(2)
with left:
    month = query("SELECT * FROM mart.inv_by_month ORDER BY snapshot_month")
    fig = go.Figure(go.Scatter(x=month.snapshot_month, y=month.stockout_rate_pct, mode="lines+markers",
                               line_color=SERIES[0],
                               hovertemplate="%{x|%b}<br>%{y:.2f}% stock-out rate<extra></extra>"))
    peak = month.loc[month.stockout_rate_pct.idxmax()]
    fig.add_annotation(x=peak.snapshot_month, y=peak.stockout_rate_pct, text="Diwali", showarrow=True,
                       arrowhead=0, ay=-30, font=dict(color="#666666", size=11))
    fig.update_layout(title="Stock-out rate by month", height=330, hovermode="x")
    fig.update_xaxes(dtick="M1", tickformat="%b")
    fig.update_yaxes(ticksuffix="%", rangemode="tozero")
    chart(fig, month)
    source("sql/27_inventory_health.sql → mart.inv_by_month")
with right:
    cat = query("SELECT * FROM mart.inv_by_category ORDER BY stockout_rate_pct")
    fig = go.Figure(go.Bar(x=cat.stockout_rate_pct, y=cat.category_name, orientation="h", marker_color=SERIES[0],
                           hovertemplate="%{y}<br>%{x:.2f}% stock-out rate<extra></extra>"))
    fig.update_layout(title="Stock-out rate by category", height=330)
    fig.update_xaxes(ticksuffix="%")
    chart(fig, cat)
    source("sql/27_inventory_health.sql → mart.inv_by_category")

st.subheader("Top SKUs by estimated lost revenue")
st.dataframe(query("SELECT * FROM mart.inv_top_lost_skus ORDER BY rnk"), hide_index=True,
             width="stretch")
source("sql/27_inventory_health.sql → mart.inv_top_lost_skus")

st.subheader("Dead stock")
st.markdown("Stock on hand on 31 Dec with **zero sales in the last 60 days**, valued at cost.")
by_sku = dead.groupby("product_name", as_index=False).agg(stores=("store_name", "count"),
                                                          value=("stock_value_at_cost", "sum"))
st.dataframe(by_sku.sort_values("value", ascending=False), hide_index=True, width="stretch",
             column_config={"value": st.column_config.NumberColumn("value at cost (₹)", format="%,.0f")})
with st.expander("All dead store-SKUs"):
    st.dataframe(dead, hide_index=True, width="stretch")
source("sql/27_inventory_health.sql → mart.inv_dead_stock")
