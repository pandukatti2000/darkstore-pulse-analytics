import plotly.graph_objects as go
import streamlit as st

from lib.data import query
from lib.theme import MUTED, ORDINAL_BLUE, SERIES
from lib.ui import chart, page_header, source

page_header("Conversion Funnel", "Where do users drop off between opening the app and placing an order?")

overall = query("SELECT * FROM mart.funnel_overall ORDER BY stage_order")
labels = ["Session start", "Product view", "Add to cart", "Checkout", "Order placed"]
fig = go.Figure(go.Funnel(
    y=labels, x=overall.sessions, marker=dict(color=ORDINAL_BLUE, line=dict(width=2, color="#ffffff")),
    textinfo="value+percent initial",
    textfont=dict(color=["#0b0b0b", "#0b0b0b", "#ffffff", "#ffffff", "#ffffff"]),   # dark ink on light steps
    connector=dict(line=dict(color="#e7e7e7", width=1)),
    hovertemplate="%{y}<br>%{x:,} sessions<br>%{percentInitial:.1%} of all sessions"
                  "<br>%{percentPrevious:.1%} of previous stage<extra></extra>"))
fig.update_layout(title="Sessions reaching each stage (2025)", height=380)
chart(fig, overall)

worst = overall.dropna(subset=["step_drop_off_pct"]).sort_values("step_drop_off_pct").iloc[-1]
st.markdown(f"The biggest leak is **{worst.stage.replace('_', ' ')}**: {worst.step_drop_off_pct:.1f}% of "
            f"sessions that reached the previous stage stop here. Overall, "
            f"{overall.iloc[-1].pct_of_sessions:.1f}% of sessions end in an order.")
source("sql/25_conversion_funnel.sql → mart.funnel_overall")

st.subheader("Compare segments")
dim_label = {"Session type (first vs returning)": "session_type", "Device": "device_os",
             "Store": "store", "Month": "month"}
choice = st.radio("Break down by", list(dim_label), horizontal=True)
dim = dim_label[choice]
seg = query("SELECT * FROM mart.funnel_by_segment WHERE dimension = %s ORDER BY dim_value, stage_order", (dim,))
seg["dim_value"] = seg.dim_value.str.replace("DarkStore Pulse ", "")

conv = seg[seg.stage == "order_placed"].sort_values("pct_of_sessions")
company = overall.iloc[-1].pct_of_sessions
colors = [SERIES[0] if v >= company else MUTED for v in conv.pct_of_sessions]
fig = go.Figure(go.Bar(x=conv.pct_of_sessions, y=conv.dim_value, orientation="h", marker_color=colors,
                       customdata=conv.sessions,
                       hovertemplate="%{y}<br>%{x:.1f}% of sessions end in an order"
                                     "<br>%{customdata:,} orders<extra></extra>"))
fig.add_vline(x=company, line_width=1, line_color="#666666")
fig.update_layout(title=f"Session → order conversion by {choice.lower()} (gray = below overall)",
                  height=max(260, 34 * len(conv) + 100))
fig.update_xaxes(ticksuffix="%", rangemode="tozero")
chart(fig)

steps = seg.pivot(index="dim_value", columns="stage", values="step_conversion_pct")[
    ["product_view", "add_to_cart", "checkout", "order_placed"]]
steps.columns = ["start → view %", "view → cart %", "cart → checkout %", "checkout → order %"]
st.markdown("**Step conversion by segment** (each step as % of the previous stage)")
st.dataframe(steps, width="stretch")
if dim == "session_type":
    st.caption("First sessions convert about twice as well as returning ones: new users arrive with intent "
               "(and a first-order discount); returning users often browse.")
source("sql/25_conversion_funnel.sql → mart.funnel_by_segment")
