"""Small shared UI pieces so every page looks and behaves the same."""
import json

import pandas as pd
import streamlit as st
import streamlit.components.v1 as components

from lib.theme import PLOTLY_CONFIG, STATUS

SYNTHETIC_NOTE = ("Synthetic data: DarkStore Pulse is a fictional company. Patterns were planted by a "
                  "seeded generator; these pages measure them.")


# URL slugs of the multipage app (file names without the number prefix); "" is Home.
PAGE_SLUGS = ["", "Business_KPIs", "Delivery_SLA", "Customers", "Funnel", "AB_Test", "Inventory",
              "Data_Quality", "Ask_DarkStore"]

# A small HTML switch that runs in the browser. Streamlit has no Python API to change the theme, but its
# front end reads the saved choice from localStorage ("stActiveTheme-<url path>-v1") when a page loads;
# its own Settings menu (top-right) writes the same entry. The switch saves Streamlit's built-in "Dark"
# theme (or removes the entry, which brings back the app's light theme from .streamlit/config.toml) for
# every page's path, so the choice sticks across pages and visits, then reloads. Charts follow by
# themselves because st.plotly_chart applies Streamlit's chart theme for whichever theme is showing.
_THEME_SWITCH = """
<style>
  body { margin: 0; font: 14px "Source Sans", "Source Sans Pro", system-ui, sans-serif; }
  label { display: flex; align-items: center; gap: 10px; padding: 4px 2px; cursor: pointer; }
  input { appearance: none; width: 32px; height: 18px; border-radius: 9px; background: #a3a8b8;
          position: relative; cursor: pointer; margin: 0; transition: background .15s; }
  input::after { content: ""; position: absolute; top: 2px; left: 2px; width: 14px; height: 14px;
                 border-radius: 50%; background: #fff; transition: left .15s; }
  input:checked { background: #257de0; }
  input:checked::after { left: 16px; }
</style>
<label><input type="checkbox" id="dark" aria-label="Dark mode"> Dark mode</label>
<script>
  const app = window.parent, slugs = SLUGS, path = app.location.pathname;
  const here = slugs.find(s => s && path.endsWith("/" + s));
  const base = here ? path.slice(0, path.length - here.length) : (path.endsWith("/") ? path : path + "/");
  const keys = new Set();
  for (const s of slugs) {
    keys.add("stActiveTheme-" + (base + s) + "-v1");
    keys.add("stActiveTheme-" + ((base + s).replace(/[/]$/, "") || "/") + "-v1");
  }
  const saved = app.localStorage.getItem("stActiveTheme-" + path + "-v1") || "";
  const box = document.getElementById("dark");
  box.checked = JSON.parse(saved || "{}").name === "Dark";
  document.body.style.color = box.checked ? "#fafafa" : "#191919";
  box.onchange = () => {
    for (const k of keys) {
      if (box.checked) app.localStorage.setItem(k, JSON.stringify({name: "Dark"}));
      else app.localStorage.removeItem(k);
    }
    app.location.reload();
  };
</script>
"""


def theme_switch():
    with st.sidebar:
        components.html(_THEME_SWITCH.replace("SLUGS", json.dumps(PAGE_SLUGS)), height=34)


def page_header(title: str, question: str):
    st.set_page_config(page_title=f"{title} · DarkStore Pulse", layout="wide")
    theme_switch()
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
        f"<div style='border-left:4px solid {STATUS[state]};padding:10px 14px;background:rgba(127,127,127,0.08);"
        f"border-radius:4px;margin:4px 0 12px 0'><span style='color:{STATUS[state]};font-weight:700'>"
        f"{icon}</span>&nbsp; {text}</div>", unsafe_allow_html=True)
