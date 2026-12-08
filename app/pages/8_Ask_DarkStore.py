import os
import sys
import uuid

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from lib.data import ROOT
from lib.theme import SERIES
from lib.ui import chart, page_header

sys.path.insert(0, str(ROOT))            # so "assistant" (repo root package) is importable

page_header("Ask DarkStore", "Ask a question about the 2025 data in plain English.")

st.caption("A LangGraph assistant writes one SQL query, checks it (single SELECT on `core`/`mart` only), "
           "and runs it as a **read-only** database role with a 5-second timeout and a 200-row cap. "
           "The question and up to 30 result rows are sent to OpenAI to write the answer.")

missing = [v for v in ("OPENAI_API_KEY", "READONLY_DATABASE_URL") if not os.environ.get(v)]
if missing:
    import assistant.config  # noqa: F401  (loads .env into os.environ)
    missing = [v for v in missing if not os.environ.get(v)]
if missing:
    st.error(f"Set {', '.join(missing)} in .env to use the assistant (see .env.example and "
             "sql/03_readonly_role.sql).")
    st.stop()

from assistant.graph import ask, build_graph  # noqa: E402  (after the env check)


@st.cache_resource
def graph():
    return build_graph()                  # one in-memory checkpointer per server process


EXAMPLES = ["Which store has the worst on-time delivery rate?",
            "What was GMV in October 2025?",
            "Show monthly delivered orders for Koramangala",
            "What share of GMV comes from Champions?"]


def auto_chart(df: pd.DataFrame):
    """Pick a simple chart when the shape is obvious; otherwise show only the table."""
    if df.empty or len(df) < 2 or len(df.columns) < 2:
        return None
    numeric = [c for c in df.columns if pd.api.types.is_numeric_dtype(df[c]) and not c.endswith("_id")]
    if not numeric:
        return None
    y = numeric[0]
    time_cols = [c for c in df.columns if pd.api.types.is_datetime64_any_dtype(df[c])
                 or any(k in c.lower() for k in ("month", "date", "day", "week"))]
    if time_cols and time_cols[0] != y:
        x = time_cols[0]
        d = df.sort_values(x)
        fig = go.Figure(go.Scatter(x=d[x], y=d[y], mode="lines+markers", line_color=SERIES[0],
                                   hovertemplate=f"%{{x}}<br>{y}: %{{y:,}}<extra></extra>"))
        fig.update_layout(title=f"{y} by {x}", height=320, hovermode="x")
        fig.update_yaxes(rangemode="tozero")
        return fig
    labels = [c for c in df.columns if c not in numeric and df[c].dtype == object]
    if labels and len(df) <= 30:
        x = labels[0]
        d = df.sort_values(y)
        fig = go.Figure(go.Bar(x=d[y], y=d[x].astype(str), orientation="h", marker_color=SERIES[0],
                               hovertemplate=f"%{{y}}<br>{y}: %{{x:,}}<extra></extra>"))
        fig.update_layout(title=f"{y} by {x}", height=max(260, 28 * len(d) + 80))
        return fig
    return None


def render(result):
    with st.chat_message("assistant"):
        st.markdown(result["answer"])
        if result["sql"]:
            df = pd.DataFrame(result["rows"], columns=result["columns"])
            with st.expander("SQL"):
                st.code(result["sql"], language="sql")
                if result["notes"]:
                    st.caption(f"Assumption: {result['notes']}")
                st.caption(f"Steps: {' → '.join(result['steps'])} · {result['latency_s']} s · "
                           f"{result['usage']['llm_calls']} LLM calls · context: "
                           f"{', '.join(result['sources'][:3])}…")
            if not df.empty:
                fig = auto_chart(df)
                if fig is not None:
                    chart(fig)
                st.dataframe(df, hide_index=True, width="stretch")


if "thread_id" not in st.session_state:
    st.session_state.thread_id = str(uuid.uuid4())
    st.session_state.turns = []

left, right = st.columns([4, 1])
with right:
    if st.button("New conversation", width="stretch"):
        st.session_state.thread_id = str(uuid.uuid4())
        st.session_state.turns = []
        st.rerun()

for turn in st.session_state.turns:
    with st.chat_message("user"):
        st.markdown(turn["question"])
    render(turn)

clicked = None
if not st.session_state.turns:
    st.markdown("**Try:**")
    cols = st.columns(len(EXAMPLES))
    for c, q in zip(cols, EXAMPLES):
        if c.button(q, width="stretch"):
            clicked = q

question = st.chat_input("Ask about sales, deliveries, customers, the funnel, the A/B test or inventory") or clicked
if question:
    with st.chat_message("user"):
        st.markdown(question)
    with st.spinner("Thinking…"):
        try:
            result = ask(graph(), question, st.session_state.thread_id,
                         metadata={"source": "streamlit"})
        except Exception as e:                       # network/API problems: show, don't crash the page
            st.error(f"The assistant failed: {type(e).__name__}: {e}")
            st.stop()
    st.session_state.turns.append(result)
    render(result)
