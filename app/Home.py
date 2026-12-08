"""
DarkStore Pulse dashboard — entry page.

Run from the repo root:
    streamlit run app/Home.py
"""
import plotly.graph_objects as go
import streamlit as st

from lib.data import query
from lib.theme import SERIES, inr, num, pct
from lib.ui import chart, page_header, source

page_header("DarkStore Pulse",
            "How is our Bengaluru quick-commerce business doing across growth, delivery, "
            "customers and stock?")

kpi = query("SELECT * FROM mart.kpi_overall").iloc[0]
sla = query("SELECT * FROM mart.sla_overall").iloc[0]
funnel = query("SELECT pct_of_sessions FROM mart.funnel_overall WHERE stage = 'order_placed'").iloc[0]

st.subheader("2025 at a glance")
c = st.columns(3) + st.columns(3)       # two rows of three: readable on narrow screens too
c[0].metric("GMV", inr(kpi.gmv))
c[1].metric("Delivered orders", num(kpi.delivered_orders))
c[2].metric("AOV", f"₹{kpi.aov:,.0f}")
c[3].metric("Repeat rate", pct(kpi.repeat_rate_pct))
c[4].metric("On-time (≤10 min)", pct(sla.on_time_pct))
c[5].metric("Session → order", pct(funnel.pct_of_sessions))
source("sql/21_business_kpis.sql → mart.kpi_overall", "sql/22_delivery_sla.sql → mart.sla_overall",
       "sql/25_conversion_funnel.sql → mart.funnel_overall")

monthly = query("SELECT order_month, gmv, delivered_orders FROM mart.kpi_monthly ORDER BY order_month")
fig = go.Figure(go.Bar(
    x=monthly.order_month, y=monthly.gmv / 1e5, marker_color=SERIES[0],
    hovertemplate="%{x|%b %Y}<br>GMV ₹%{y:.1f} L<extra></extra>"))
fig.update_layout(title="Monthly GMV (₹ lakh)", height=340, yaxis_title=None, xaxis_title=None)
fig.update_xaxes(dtick="M1", tickformat="%b")
chart(fig, monthly)
source("sql/21_business_kpis.sql → mart.kpi_monthly")

st.subheader("Pages")
st.markdown("""
| Page | Question it answers | SQL |
|---|---|---|
| **Business KPIs** | How fast are we growing, and which stores drive it? | `21_business_kpis.sql` |
| **Delivery SLA** | Where and when do we break the 10-minute promise? | `22_delivery_sla.sql` |
| **Customers** | Do customers come back, and who are the best ones? | `23_customer_cohorts.sql`, `24_rfm_segmentation.sql` |
| **Funnel** | Where do users drop off before ordering? | `25_conversion_funnel.sql` |
| **A/B Test** | Should the free-delivery threshold drop from ₹199 to ₹149? | `26_ab_test_free_delivery.sql` |
| **Inventory** | What do stock-outs cost us, and what stock is dead? | `27_inventory_health.sql` |
| **Data Quality** | What was wrong with the raw data, and can we trust core? | `11_*`–`19_*` |
""")
