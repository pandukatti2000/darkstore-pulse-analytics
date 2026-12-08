import plotly.graph_objects as go
import streamlit as st

from lib.data import query
from lib.theme import MUTED, SEQ_BLUE, SERIES, inr, num, pct
from lib.ui import chart, page_header, source

page_header("Business KPIs", "How fast are we growing, and which stores drive GMV and repeat business?")

monthly = query("SELECT * FROM mart.kpi_monthly ORDER BY order_month")
stores = query("SELECT * FROM mart.kpi_store_scorecard ORDER BY gmv_per_open_day DESC")

last, prev = monthly.iloc[-1], monthly.iloc[-2]
c = st.columns(4)
c[0].metric("December GMV", inr(last.gmv), f"{last.gmv_mom_growth_pct:+.1f}% vs Nov")
c[1].metric("December orders / day", f"{last.orders_per_day:,.0f}",
            f"{last.orders_per_day - prev.orders_per_day:+.0f} vs Nov")
c[2].metric("December AOV", f"₹{last.aov:,.0f}", f"{last.aov - prev.aov:+.0f} vs Nov")
c[3].metric("December active customers", num(last.active_customers),
            f"{int(last.active_customers - prev.active_customers):+,} vs Nov")

st.subheader("Monthly trend")
left, right = st.columns(2)
with left:
    fig = go.Figure(go.Bar(x=monthly.order_month, y=monthly.orders_per_day, marker_color=SERIES[0],
                           hovertemplate="%{x|%b}<br>%{y:.0f} orders/day<extra></extra>"))
    fig.update_layout(title="Delivered orders per day", height=320)
    fig.update_xaxes(dtick="M1", tickformat="%b")
    chart(fig)
with right:
    # Separate chart, not a second axis: AOV and orders have different scales.
    fig = go.Figure(go.Scatter(x=monthly.order_month, y=monthly.aov, mode="lines+markers",
                               line_color=SERIES[0],
                               hovertemplate="%{x|%b}<br>AOV ₹%{y:.0f}<extra></extra>"))
    fig.update_layout(title="Average order value (₹)", height=320, hovermode="x")
    fig.update_xaxes(dtick="M1", tickformat="%b")
    fig.update_yaxes(rangemode="tozero")
    chart(fig)

left, right = st.columns(2)
with left:
    fig = go.Figure()
    fig.add_bar(x=monthly.order_month, y=monthly.new_customers, name="New", marker_color=SERIES[0],
                hovertemplate="%{x|%b}<br>New: %{y:,}<extra></extra>")
    fig.add_bar(x=monthly.order_month, y=monthly.active_customers - monthly.new_customers,
                name="Returning", marker_color=SERIES[1],
                hovertemplate="%{x|%b}<br>Returning: %{y:,}<extra></extra>")
    fig.update_layout(title="Active customers: new vs returning", barmode="stack", height=320)
    fig.update_xaxes(dtick="M1", tickformat="%b")
    chart(fig)
with right:
    m = monthly.dropna(subset=["ordered_again_30d_pct"])
    fig = go.Figure(go.Scatter(x=m.order_month, y=m.ordered_again_30d_pct, mode="lines+markers",
                               line_color=SERIES[0],
                               hovertemplate="%{x|%b}<br>%{y:.1f}% ordered again within 30 days<extra></extra>"))
    fig.update_layout(title="Ordered again within 30 days (%)", height=320, hovermode="x")
    fig.update_xaxes(dtick="M1", tickformat="%b")
    fig.update_yaxes(range=[0, 100])
    chart(fig, monthly, "Show monthly table")
    st.caption("December omitted: an order after 1 Dec has no full 30-day window.")
source("sql/21_business_kpis.sql → mart.kpi_monthly")

st.subheader("Store scorecard")
st.markdown("Stores opened on different dates, so they are ranked on **GMV per open day**, not total GMV.")
avg = stores.gmv.sum() / stores.days_open.sum()
colors = [SERIES[0] if v >= avg else MUTED for v in stores.gmv_per_open_day]
fig = go.Figure(go.Bar(
    x=stores.gmv_per_open_day, y=stores.locality, orientation="h", marker_color=colors,
    customdata=stores[["days_open", "orders_per_open_day", "aov"]],
    hovertemplate="%{y}<br>₹%{x:,.0f} GMV per open day<br>open %{customdata[0]} days"
                  "<br>%{customdata[1]} orders/day · AOV ₹%{customdata[2]:.0f}<extra></extra>"))
fig.add_vline(x=avg, line_width=1, line_color="#666666")
fig.add_annotation(x=avg, y=1.02, yref="paper", text=f"store-day average ₹{avg:,.0f}", showarrow=False,
                   font=dict(color="#666666", size=11), xanchor="left")
fig.update_layout(title="GMV per open day (gray = below average)", height=420)
fig.update_yaxes(autorange="reversed")
chart(fig)
st.dataframe(
    stores[["gmv_per_day_rank", "store_name", "opened_date", "days_open", "delivered_orders",
            "orders_per_open_day", "gmv", "gmv_per_open_day", "aov", "repeat_rate_pct", "cancel_rate_pct"]],
    hide_index=True, width="stretch",
    column_config={"gmv": st.column_config.NumberColumn("GMV (₹)", format="%,.0f"),
                   "gmv_per_open_day": st.column_config.NumberColumn("GMV / open day (₹)", format="%,.0f"),
                   "aov": st.column_config.NumberColumn("AOV (₹)", format="%.0f")})
source("sql/21_business_kpis.sql → mart.kpi_store_scorecard")

st.subheader("GMV by store and month")
sm = query("SELECT store_name, order_month, gmv FROM mart.kpi_store_month")
sm["store_name"] = sm.store_name.str.replace("DarkStore Pulse ", "")
order = [s.replace("DarkStore Pulse ", "") for s in stores.store_name]
grid = sm.pivot(index="store_name", columns="order_month", values="gmv").reindex(order)
fig = go.Figure(go.Heatmap(
    z=grid.values / 1e5, x=grid.columns, y=grid.index, colorscale=SEQ_BLUE, xgap=2, ygap=2,
    colorbar=dict(title="₹ lakh", thickness=10),
    hovertemplate="%{y} · %{x|%b}<br>GMV ₹%{z:.1f} L<extra></extra>"))
fig.update_layout(title="Monthly GMV per store (blank = store not yet open)", height=460)
fig.update_xaxes(dtick="M1", tickformat="%b")
chart(fig, sm)
source("sql/21_business_kpis.sql → mart.kpi_store_month")
