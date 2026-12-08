import plotly.graph_objects as go
import streamlit as st

from lib.data import query
from lib.theme import SEQ_BLUE, SERIES, num
from lib.ui import chart, page_header, source

page_header("Customers", "Do customers come back after their first order, and who are our most valuable customers?")

st.subheader("Monthly cohort retention")
st.markdown("Each row is the month of a customer's **first delivered order**. A cell shows the % of that cohort "
            "who ordered again in month *k*. Compare cohorts down a column (same *k*).")
ret = query("SELECT * FROM mart.cohort_retention ORDER BY cohort_month, month_number")
ret["cohort"] = ret.cohort_month.astype(str).str[:7]
grid = ret.pivot(index="cohort", columns="month_number", values="retention_pct")
sizes = ret.groupby("cohort").cohort_customers.first()
grid_k1 = grid.drop(columns=0)          # month 0 is 100% by definition; hiding it keeps the colour scale useful
text = grid_k1.map(lambda v: "" if v != v else f"{v:.0f}%")
fig = go.Figure(go.Heatmap(
    z=grid_k1.values, x=[f"M{k}" for k in grid_k1.columns],
    y=[f"{c}  (n={sizes[c]:,})" for c in grid_k1.index],
    colorscale=SEQ_BLUE, zmin=0, zmax=60, xgap=2, ygap=2, text=text.values, texttemplate="%{text}",
    textfont=dict(size=11), colorbar=dict(title="%", thickness=10),
    hovertemplate="%{y}<br>%{x}: %{z:.1f}% active<extra></extra>"))
fig.update_layout(title="Retention % by cohort and months since first order (M0 = 100%, hidden)", height=480)
fig.update_yaxes(autorange="reversed")
chart(fig, ret.drop(columns=["cohort"]))
source("sql/23_customer_cohorts.sql → mart.cohort_retention")

left, right = st.columns(2)
with left:
    k = st.select_slider("Compare cohorts at month", options=[1, 2, 3, 6], value=1)
    at_k = ret[ret.month_number == k]
    fig = go.Figure(go.Bar(x=at_k.cohort, y=at_k.retention_pct, marker_color=SERIES[0],
                           hovertemplate="%{x}<br>M" + str(k) + " retention %{y:.1f}%<extra></extra>"))
    fig.update_layout(title=f"Month-{k} retention by cohort", height=320)
    fig.update_yaxes(range=[0, 100], ticksuffix="%")
    chart(fig)
with right:
    gaps = query("SELECT * FROM mart.cohort_order_gaps ORDER BY cohort_month")
    st.markdown("**Time between orders** (by cohort)")
    st.dataframe(gaps, hide_index=True, width="stretch")
    st.caption("Later cohorts look faster only because they have had less time to show long gaps "
               "(right-censoring).")
    source("sql/23_customer_cohorts.sql → mart.cohort_order_gaps")

st.subheader("RFM segments")
seg = query("SELECT * FROM mart.rfm_segment_summary ORDER BY gmv DESC")
fig = go.Figure()
fig.add_bar(x=seg.segment, y=seg.pct_customers, name="% of customers", marker_color=SERIES[0],
            hovertemplate="%{x}<br>%{y:.1f}% of customers<extra></extra>")
fig.add_bar(x=seg.segment, y=seg.pct_gmv, name="% of GMV", marker_color=SERIES[1],
            hovertemplate="%{x}<br>%{y:.1f}% of GMV<extra></extra>")
fig.update_layout(title="Share of customers vs share of GMV", barmode="group", height=360)
fig.update_yaxes(ticksuffix="%")
chart(fig)
st.dataframe(seg, hide_index=True, width="stretch",
             column_config={"gmv": st.column_config.NumberColumn("GMV (₹)", format="%,.0f"),
                            "avg_monetary": st.column_config.NumberColumn("avg GMV / customer (₹)", format="%,.0f")})
champ = seg.set_index("segment").loc["Champions"]
risk = seg.set_index("segment").loc["At Risk"]
st.markdown(f"**Champions** are {champ.pct_customers:.1f}% of customers but {champ.pct_gmv:.1f}% of GMV. "
            f"**At Risk** customers ({num(risk.customers)}) used to order often (avg {risk.avg_frequency:.1f} "
            f"orders) but have been silent for ~{risk.avg_recency_days:.0f} days: the win-back target.")
st.caption("R and M scored with NTILE(5); F with fixed thresholds (1 / 2 / 3–4 / 5–9 / 10+) because many "
           "customers tie at one order. Rules in docs/METRICS_GLOSSARY.md.")
source("sql/24_rfm_segmentation.sql → mart.rfm_segment_summary")
