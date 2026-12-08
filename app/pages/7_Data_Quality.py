import plotly.graph_objects as go
import streamlit as st

from lib.data import query
from lib.theme import MUTED, SERIES
from lib.ui import chart, page_header, source, status_badge

page_header("Data Quality", "What was wrong with the raw data, what did we do about it, and can we trust "
                            "the cleaned tables?")

checks = query("SELECT * FROM core.validation_results ORDER BY check_id")
n_pass = int(checks.passed.sum())
if n_pass == len(checks):
    status_badge("good", f"<b>All {len(checks)} validation checks pass</b> on the cleaned core schema.")
else:
    status_badge("critical", f"<b>{len(checks) - n_pass} of {len(checks)} validation checks fail.</b>")

dq = query("SELECT * FROM core.dq_log WHERE rows_affected > 0 ORDER BY log_id")
st.subheader(f"{len(dq)} issues found and handled")
dq["label"] = dq.table_name + ": " + dq.issue
d = dq.sort_values("rows_affected")
fig = go.Figure(go.Bar(x=d.rows_affected, y=d.label, orientation="h", marker_color=SERIES[0],
                       customdata=d.action_taken,
                       hovertemplate="%{y}<br>%{x:,} rows<br>action: %{customdata}<extra></extra>"))
fig.update_layout(title="Rows affected per issue (log scale)", height=640)
fig.update_xaxes(type="log")
chart(fig)
st.dataframe(dq[["sql_file", "table_name", "issue", "rows_affected", "action_taken"]], hide_index=True,
             width="stretch")
source("sql/11_* … sql/15_* → core.dq_log")

st.subheader("Delivery records usable for SLA analysis")
tq = query("SELECT time_quality, COUNT(*) AS deliveries FROM core.deliveries GROUP BY 1 ORDER BY 2 DESC")
colors = [SERIES[0] if t == "valid" else MUTED for t in tq.time_quality]
fig = go.Figure(go.Bar(x=tq.time_quality, y=tq.deliveries, marker_color=colors,
                       hovertemplate="%{x}<br>%{y:,} deliveries<extra></extra>"))
fig.update_layout(title="deliveries.time_quality (bad timestamps are flagged, not deleted)", height=320)
fig.update_yaxes(type="log")
chart(fig, tq)
source("sql/14_clean_deliveries.sql → core.deliveries.time_quality")

st.subheader("Validation checks")
st.dataframe(checks, hide_index=True, width="stretch")
source("sql/19_validation_checks.sql → core.validation_results")
st.markdown("Full write-up, including planted-vs-detected counts and the judgment calls: "
            "`docs/CLEANING_REPORT.md`.")
