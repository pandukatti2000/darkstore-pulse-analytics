"""Small shared UI pieces so every page looks and behaves the same."""
import json

import pandas as pd
import streamlit as st
import streamlit.components.v1 as components

from lib.theme import DARK, FONT, LIGHT, PLOTLY_CONFIG, STATUS

SYNTHETIC_NOTE = ("Synthetic data: DarkStore Pulse is a fictional company. Patterns were planted by a "
                  "seeded generator; these pages measure them.")


# URL slugs of the multipage app (file names without the number prefix); "" is Home.
PAGE_SLUGS = ["", "Business_KPIs", "Delivery_SLA", "Customers", "Funnel", "AB_Test", "Inventory",
              "Data_Quality", "Ask_DarkStore"]


THEME_COOKIE = "darkstore_theme"


def is_dark() -> bool:
    """True when the viewer chose dark mode with the sidebar toggle. The choice is kept in a cookie,
    which Streamlit passes to Python (st.context.cookies). st.context.theme is not used: in Streamlit
    1.51 it reports the system setting at page load, not the theme actually showing."""
    return st.context.cookies.get(THEME_COOKIE) == "dark"


def _switch_theme(to_dark: bool):
    st.session_state["_switch_theme"] = "dark" if to_dark else "light"


def theme_toggle():
    """Sidebar switch for light/dark mode.

    Streamlit has no Python API to change the theme. Its front end reads the saved choice from the
    browser's localStorage ("stActiveTheme-<url path>-v1") when a page loads. So the toggle writes that
    entry for every page's path (the choice then sticks across pages and visits), saves the choice in a
    cookie for Python (is_dark), and reloads:
    - dark:  Streamlit's built-in Dark theme (a saved custom theme is reset on load in Streamlit 1.51,
             the built-in one is kept);
    - light: the entry is removed, so the app's own light theme from .streamlit/config.toml applies.
    Charts follow either way: lib/theme.py has a dark Plotly template (see chart()).
    """
    dark = is_dark()
    st.sidebar.toggle("Dark mode", value=dark, key=f"dark_toggle_{dark}",
                      on_change=_switch_theme, args=(not dark,))
    target = st.session_state.pop("_switch_theme", None)
    if target:
        save = ("app.localStorage.setItem(key, JSON.stringify({name: 'Dark'}))" if target == "dark"
                else "app.localStorage.removeItem(key)")
        components.html(f"""<script>
          const app = window.parent, slugs = {json.dumps(PAGE_SLUGS)};
          const path = app.location.pathname;
          const here = slugs.find(s => s && path.endsWith("/" + s));
          const base = here ? path.slice(0, path.length - here.length) : (path.endsWith("/") ? path : path + "/");
          for (const s of slugs) {{
            for (const p of new Set([base + s, (base + s).replace(/[/]$/, "") || "/"])) {{
              const key = "stActiveTheme-" + p + "-v1";
              {save};
            }}
          }}
          app.document.cookie = "{THEME_COOKIE}={target}; path=/; max-age=31536000; SameSite=Lax";
          app.location.reload();
        </script>""", height=0)


def page_header(title: str, question: str):
    st.set_page_config(page_title=f"{title} · DarkStore Pulse", layout="wide")
    theme_toggle()
    st.title(title)
    st.markdown(f"**Business question:** {question}")
    st.caption(SYNTHETIC_NOTE)


def source(*items: str):
    """Name the SQL file and view behind a chart, so every number is traceable."""
    st.caption("Source: " + " · ".join(f"`{i}`" for i in items))


def chart(fig, data: pd.DataFrame | None = None, label: str = "Show data"):
    """Render a Plotly figure with the shared config, plus an optional table view.

    The template is set here, per figure, because Streamlit replaces Plotly's global default template
    when it loads, and because it depends on the light/dark mode of the viewer's browser."""
    dark = is_dark()
    c = DARK if dark else LIGHT
    fig.update_layout(template="darkstore_dark" if dark else "darkstore",
                      # Streamlit's front end fills these from its own default theme when they are not
                      # set on the figure itself, so the surface and ink are set here explicitly.
                      paper_bgcolor=c["surface"], plot_bgcolor=c["surface"],
                      font=dict(family=FONT, color=c["ink"]))
    if dark:
        # Pages draw a 2px "surface gap" around marks in white; on the dark surface it must be dark.
        fig.for_each_trace(lambda tr: tr.update(marker_line_color=DARK["surface"])
                           if getattr(getattr(tr, "marker", None), "line", None) is not None
                           and str(tr.marker.line.color).lower() in ("#ffffff", "#fff", "white") else None)
    st.plotly_chart(fig, width="stretch", config=PLOTLY_CONFIG, theme=None)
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
