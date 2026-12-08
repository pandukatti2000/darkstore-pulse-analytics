"""Small shared UI pieces so every page looks and behaves the same."""
import pandas as pd
import streamlit as st

from lib.theme import PLOTLY_CONFIG, STATUS

SYNTHETIC_NOTE = ("Synthetic data: DarkStore Pulse is a fictional company. Patterns were planted by a "
                  "seeded generator; these pages measure them.")


def page_header(title: str, question: str):
    st.set_page_config(page_title=f"{title} · DarkStore Pulse", layout="wide")
    st.title(title)
    st.markdown(f"**Business question:** {question}")
    st.caption(SYNTHETIC_NOTE)


def source(*items: str):
    """Name the SQL file and view behind a chart, so every number is traceable."""
    st.caption("Source: " + " · ".join(f"`{i}`" for i in items))


def chart(fig, data: pd.DataFrame | None = None, label: str = "Show data"):
    """Render a Plotly figure with the shared config, plus an optional table view."""
    st.plotly_chart(fig, width="stretch", config=PLOTLY_CONFIG)
    if data is not None:
        with st.expander(label):
            st.dataframe(data, width="stretch", hide_index=True)


def status_badge(state: str, text: str):
    """Status is never colour alone: icon + label + colour."""
    icon = {"good": "✔", "warning": "▲", "serious": "▲", "critical": "✖"}[state]
    st.markdown(
        f"<div style='border-left:4px solid {STATUS[state]};padding:10px 14px;background:#fff;"
        f"border-radius:4px;margin:4px 0 12px 0'><span style='color:{STATUS[state]};font-weight:700'>"
        f"{icon}</span>&nbsp; {text}</div>", unsafe_allow_html=True)
