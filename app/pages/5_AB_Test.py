import plotly.graph_objects as go
import streamlit as st

from lib.data import _conn
from lib.theme import MUTED, SERIES
from lib.ui import chart, page_header, source, status_badge

import ab_test_report as ab      # scripts/ab_test_report.py (on sys.path via lib.data)

page_header("A/B Test: Free-Delivery Threshold",
            "Should we lower the free-delivery threshold from ₹199 (control) to ₹149 (treatment)?")


@st.cache_data(ttl=600, show_spinner=False)
def load():
    with _conn().cursor() as cur:
        return ab.analyse(cur)


a = load()
srm, m, summary, exp = a["srm"], a["m"], a["summary"], a["exp"]
conv, net = m["conversion_rate"], m["net_revenue_per_user"]

st.markdown(f"**Design:** customer-level randomisation, 50/50, {exp['start_date']} → {exp['end_date']}. "
            "**Ship rule (agreed before looking):** no sample-ratio mismatch, conversion up significantly "
            "(two-sided, α = 0.05), and net revenue per user not down by more than 2%.")

if a["winner"]:
    status_badge("good", "<b>Decision: ship the ₹149 threshold.</b>")
else:
    status_badge("warning", f"<b>Decision: do not ship yet. Inconclusive on the primary metric.</b> "
                            f"Conversion +{100 * float(conv['diff']):.2f} pp, p = {conv['p_value']:.3f} "
                            f"(needs p &lt; 0.05). About {a['n_needed']:,} customers per arm needed; "
                            f"the test had ~{summary['control']['users']:,}.")

c = st.columns(4)
c[0].metric("Sample-ratio check", srm["srm_verdict"], f"χ² = {srm['chi_square']} (critical 3.841)",
            delta_color="off")
c[1].metric("Conversion (control → treatment)",
            f"{100 * float(conv['control_value']):.1f}% → {100 * float(conv['treatment_value']):.1f}%",
            f"{100 * float(conv['diff']):+.2f} pp · p = {conv['p_value']:.3f}", delta_color="off")
c[2].metric("Net revenue / user", f"₹{float(net['treatment_value']):.0f}",
            f"{float(net['rel_lift_pct']):+.1f}% vs control", delta_color="off")
c[3].metric("Delivery-fee revenue / user", f"₹{float(m['delivery_fee_revenue_per_user']['treatment_value']):.1f}",
            f"{float(m['delivery_fee_revenue_per_user']['rel_lift_pct']):+.0f}% vs control", delta_color="off")

st.subheader("Effect sizes with 95% confidence intervals")
st.markdown("Relative change vs control. A bar crossing **0** means we cannot rule out *no effect*.")
names = {"conversion_rate": "Conversion (primary)", "net_revenue_per_user": "Net revenue / user",
         "delivery_fee_revenue_per_user": "Delivery-fee revenue / user", "aov": "AOV"}
rows = list(reversed(a["rows"]))
y = [names[r["metric"]] for r in rows]
lift = [float(r["rel_lift_pct"]) for r in rows]
lo = [100 * float(r["ci95_low"]) / float(r["control_value"]) for r in rows]
hi = [100 * float(r["ci95_high"]) / float(r["control_value"]) for r in rows]
colors = [SERIES[0] if r["significant"] else MUTED for r in rows]
fig = go.Figure(go.Scatter(
    x=lift, y=y, mode="markers", marker=dict(size=11, color=colors, line=dict(width=2, color="#ffffff")),
    error_x=dict(type="data", symmetric=False, array=[h - l for h, l in zip(hi, lift)],
                 arrayminus=[l - lo_ for l, lo_ in zip(lift, lo)], color="#666666", thickness=2, width=6),
    customdata=[[r["p_value"], l_, h_] for r, l_, h_ in zip(rows, lo, hi)],
    hovertemplate="%{y}<br>change %{x:+.1f}%<br>95% CI [%{customdata[1]:+.1f}%, %{customdata[2]:+.1f}%]"
                  "<br>p = %{customdata[0]:.4f}<extra></extra>"))
fig.add_vline(x=0, line_width=1, line_color="#191919")
fig.add_vline(x=-2, line_width=1, line_color="#c2c2c2")
fig.add_annotation(x=-2, y=1.02, yref="paper", text="−2% guardrail", showarrow=False, xanchor="right",
                   font=dict(color="#666666", size=11))
fig.update_layout(title="Treatment vs control (blue = significant at α = 0.05, gray = not)", height=330)
fig.update_xaxes(ticksuffix="%", zeroline=False)
chart(fig)

table = [{"metric": names[r["metric"]], "role": r["role"], "control": float(r["control_value"]),
          "treatment": float(r["treatment_value"]), "diff": float(r["diff"]), "lift %": float(r["rel_lift_pct"]),
          "95% CI": f"[{float(r['ci95_low']):.4f}, {float(r['ci95_high']):.4f}]", "z": float(r["z"]),
          "p-value": round(r["p_value"], 4), "MDE (80% power)": round(r["mde_80"], 4),
          "observed power": round(r["observed_power"], 2)} for r in a["rows"]]
st.dataframe(table, hide_index=True, width="stretch")
st.caption("Conversion uses a two-proportion z-test (pooled SE for z, unpooled for the CI); the means use "
           "Welch's z. Observed power is shown on request but only restates the p-value; MDE is the "
           "planning number.")
source("sql/26_ab_test_free_delivery.sql → mart.ab_results", "scripts/ab_test_report.py (p-values, power)")

st.subheader("In plain words")
st.markdown(f"""
- **Statistical significance** asks whether the difference could be luck. A {100 * float(conv['diff']):.1f} pp
  lift this size appears by chance about {100 * conv['p_value']:.0f}% of the time when there is no real effect,
  so the 5% bar is not met.
- **Practical significance** asks whether it would matter if real. It would: net revenue per user did not fall
  ({float(net['rel_lift_pct']):+.1f}%). Fewer customers pay the ₹30 fee, but slightly more of them order.
- **Next step:** re-run with ~{a['n_needed']:,} customers per arm, keeping net revenue per user as the guardrail.
""")

st.subheader("Why the unit of analysis matters")
naive = a["naive"]
fig = go.Figure(go.Bar(
    x=[float(naive["naive_z"]), float(conv["z"])],
    y=["Per session (wrong unit)", "Per customer (randomisation unit)"], orientation="h",
    marker_color=[MUTED, SERIES[0]], width=0.5,
    hovertemplate="%{y}<br>z = %{x:.2f}<extra></extra>"))
fig.add_vline(x=1.96, line_width=1, line_color="#191919")
fig.add_annotation(x=1.96, y=1.04, yref="paper", text="significance line z = 1.96", showarrow=False,
                   xanchor="left", font=dict(color="#666666", size=11))
fig.update_layout(title="Same data, different unit: z-score for the conversion difference", height=260)
chart(fig)
st.markdown(f"Customers had ~{summary['control']['sessions'] / summary['control']['users']:.1f} sessions each in "
            "the window. Treating correlated sessions as independent shrinks the standard error, so the "
            f"session-level test says z = {float(naive['naive_z']):.2f} (p = {a['naive_p']:.4f}) and would have "
            "shipped the change. Per customer, the honest answer is *not yet*.")
source("sql/26_ab_test_free_delivery.sql → mart.ab_naive_session_level")
