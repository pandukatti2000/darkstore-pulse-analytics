import plotly.graph_objects as go
import streamlit as st

from lib.data import query
from lib.theme import MUTED, SERIES, num, pct
from lib.ui import chart, page_header, source

page_header("Delivery SLA", "How often do we keep the 10-minute promise, and where, when and why do we break it?")

overall = query("SELECT * FROM mart.sla_overall").iloc[0]
c = st.columns(4)
c[0].metric("On-time (≤10 min)", pct(overall.on_time_pct))
c[1].metric("Median delivery", f"{overall.median_min:.1f} min")
c[2].metric("90th percentile", f"{overall.p90_min:.1f} min")
c[3].metric("Valid deliveries analysed", num(overall.deliveries))
st.caption("Only deliveries with time_quality = 'valid' (cancelled orders and corrupted timestamps excluded).")

st.subheader("By store")
by_store = query("SELECT * FROM mart.sla_by_store ORDER BY on_time_pct")
by_store["store"] = by_store.store_name.str.replace("DarkStore Pulse ", "")
colors = [SERIES[0] if v >= overall.on_time_pct else MUTED for v in by_store.on_time_pct]
fig = go.Figure(go.Bar(
    x=by_store.on_time_pct, y=by_store.store, orientation="h", marker_color=colors,
    customdata=by_store[["median_min", "p90_min", "avg_distance_km", "deliveries"]],
    hovertemplate="%{y}<br>On-time %{x:.1f}%<br>median %{customdata[0]:.1f} min · p90 %{customdata[1]:.1f} min"
                  "<br>avg distance %{customdata[2]:.2f} km · %{customdata[3]:,} deliveries<extra></extra>"))
fig.add_vline(x=overall.on_time_pct, line_width=1, line_color="#666666")
fig.add_annotation(x=overall.on_time_pct, y=1.02, yref="paper", showarrow=False, xanchor="left",
                   text=f"company {overall.on_time_pct:.1f}%", font=dict(color="#666666", size=11))
fig.update_layout(title="On-time % by store (gray = below company rate)", height=420)
fig.update_xaxes(range=[0, 100], ticksuffix="%")
chart(fig, by_store.drop(columns=["store"]))
source("sql/22_delivery_sla.sql → mart.sla_by_store")

left, right = st.columns(2)
with left:
    st.subheader("By hour of day")
    hour = query("SELECT * FROM mart.sla_by_hour ORDER BY order_hour")
    fig = go.Figure(go.Scatter(
        x=hour.order_hour, y=hour.on_time_pct, mode="lines+markers", line_color=SERIES[0],
        customdata=hour[["deliveries", "median_min"]],
        hovertemplate="%{x}:00<br>On-time %{y:.1f}%<br>%{customdata[0]:,} deliveries · "
                      "median %{customdata[1]:.1f} min<extra></extra>"))
    fig.update_layout(title="On-time % by order hour", height=340, hovermode="x")
    fig.update_xaxes(dtick=2, title="hour of day")
    fig.update_yaxes(range=[0, 100], ticksuffix="%")
    chart(fig, hour)
    source("sql/22_delivery_sla.sql → mart.sla_by_hour")
with right:
    st.subheader("By weather")
    wx = query("""SELECT day_type, SUM(deliveries) AS deliveries,
                         ROUND(SUM(deliveries * on_time_pct) / SUM(deliveries), 1) AS on_time_pct,
                         CASE WHEN is_monsoon_month THEN 'Monsoon (Jun–Sep)' ELSE 'Rest of year' END AS season
                  FROM mart.sla_by_month_weather
                  GROUP BY day_type, is_monsoon_month""")
    fig = go.Figure()
    for i, season in enumerate(["Rest of year", "Monsoon (Jun–Sep)"]):
        d = wx[wx.season == season].set_index("day_type").reindex(["dry", "rain", "heavy_rain"])
        fig.add_bar(x=["Dry", "Rain (≥2.5 mm)", "Heavy rain (≥30 mm)"], y=d.on_time_pct, name=season,
                    marker_color=SERIES[i], customdata=d.deliveries,
                    hovertemplate=season + "<br>%{x}: %{y:.1f}% on-time<br>%{customdata:,} deliveries<extra></extra>")
    fig.update_layout(title="On-time % by day type and season", barmode="group", height=340)
    fig.update_yaxes(range=[0, 100], ticksuffix="%")
    chart(fig, wx)
    source("sql/22_delivery_sla.sql → mart.sla_by_month_weather")

st.subheader("Where does the time go?")
stage = query("SELECT * FROM mart.sla_stage_by_store ORDER BY store_id")
stage["store"] = stage.store_name.str.replace("DarkStore Pulse ", "")
stage = stage.sort_values("avg_last_mile_min")
fig = go.Figure()
for i, (col, name) in enumerate([("avg_pick_pack_min", "Pick & pack"), ("avg_rider_wait_min", "Wait for rider"),
                                 ("avg_last_mile_min", "Last mile (travel + handover)")]):
    fig.add_bar(y=stage.store, x=stage[col], name=name, orientation="h", marker_color=SERIES[i],
                hovertemplate="%{y}<br>" + name + ": %{x:.2f} min<extra></extra>")
fig.add_vline(x=10, line_width=1, line_color="#666666")
fig.add_annotation(x=10, y=1.02, yref="paper", text="10-min promise", showarrow=False, xanchor="left",
                   font=dict(color="#666666", size=11))
fig.update_layout(title="Average minutes per stage", barmode="stack", height=440)
chart(fig, stage.drop(columns=["store"]))
lm = stage.late_minus_ontime_last_mile
other = stage[["late_minus_ontime_pick_pack", "late_minus_ontime_rider_wait"]].max().max()
n_last = (stage.main_bottleneck == "last_mile").sum()
st.markdown(f"The **last mile** is the main bottleneck at {n_last} of {len(stage)} stores: in late deliveries it "
            f"takes {lm.min():.1f}–{lm.max():.1f} min longer than in on-time ones, while picking and rider "
            f"wait add at most {other:.1f} min.")
source("sql/22_delivery_sla.sql → mart.sla_stage_by_store")

st.subheader("Worst store × hour cells")
worst = query("SELECT * FROM mart.sla_worst_cells ORDER BY worst_rank")
st.dataframe(worst, hide_index=True, width="stretch")
source("sql/22_delivery_sla.sql → mart.sla_worst_cells (cells with ≥ 200 deliveries)")
