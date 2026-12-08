"""Interactive charts for Ask DarkStore answers.

The assistant may suggest a chart (type + columns) when the user asks for one; the page then draws it
with Plotly here, so the chart itself costs no extra API call. Every answer with 2+ rows also gets a
chart-type switch and axis pickers, which only re-draw the same rows in the browser session.
"""
import datetime as dt
from decimal import Decimal

import pandas as pd
import plotly.express as px

KINDS = ["Bar", "Line", "Area", "Pie", "Scatter"]
_TIME_WORDS = ("month", "date", "day", "week", "hour", "year")


def tidy(df: pd.DataFrame) -> pd.DataFrame:
    """Database rows arrive as Decimal / datetime.date objects; give pandas real numbers and dates."""
    df = df.copy()
    for c in df.columns:
        values = df[c].dropna()
        if values.empty or df[c].dtype != object:
            continue
        if all(isinstance(v, (Decimal, int, float)) and not isinstance(v, bool) for v in values):
            df[c] = pd.to_numeric(df[c], errors="coerce")
        elif all(isinstance(v, (dt.date, dt.datetime)) for v in values):
            df[c] = pd.to_datetime(df[c])
        elif any(w in c.lower() for w in _TIME_WORDS) and all(isinstance(v, str) for v in values):
            parsed = pd.to_datetime(df[c], errors="coerce", format="ISO8601")   # cached answers hold ISO text
            if parsed.notna().all():
                df[c] = parsed
    return df


def numeric_columns(df):
    return [c for c in df.columns if pd.api.types.is_numeric_dtype(df[c]) and not c.endswith("_id")]


def _is_time(df, c):
    return pd.api.types.is_datetime64_any_dtype(df[c]) or any(w in c.lower() for w in _TIME_WORDS)


def default_spec(df: pd.DataFrame, suggested: dict | None):
    """Chart to show first: the assistant's suggestion when it fits the result, else a simple guess.
    Returns None when the result has no sensible chart (one row, or no numbers)."""
    nums = numeric_columns(df)
    if len(df) < 2 or not nums:
        return None
    suggested = suggested or {}
    others = [c for c in df.columns if c not in nums]
    times = [c for c in df.columns if _is_time(df, c)]
    x = suggested.get("x") if suggested.get("x") in df.columns else (times or others or list(df.columns))[0]
    y_options = [c for c in nums if c != x] or nums
    y = suggested.get("y") if suggested.get("y") in y_options else y_options[0]
    color = suggested.get("color") if suggested.get("color") in df.columns and suggested.get("color") not in (x, y) else None
    kind = (suggested.get("kind") or "auto").capitalize()
    if kind not in KINDS:
        kind = "Line" if _is_time(df, x) else "Bar"
    return {"kind": kind, "x": x, "y": y, "color": color, "asked": suggested.get("kind") not in (None, "", "auto")}


def build(df: pd.DataFrame, kind: str, x: str, y: str, color: str | None = None, series=None):
    """One Plotly figure. `series` is the categorical palette (lib/theme.py): plotly express writes
    colours into the figure when it builds it, so they are passed in here. Background, fonts and grid
    come from Streamlit's chart theme, so they follow light/dark mode."""
    d = df.sort_values(x) if _is_time(df, x) else df.copy()
    if kind == "Pie" and pd.api.types.is_datetime64_any_dtype(d[x]):
        d[x] = d[x].dt.strftime("%b %Y")                       # "Jun 2025", not a timestamp
    seq = dict(color_discrete_sequence=series) if series else {}
    title = f"{y} by {x}" + (f" and {color}" if color else "")
    if kind == "Pie":
        fig = px.pie(d, names=x, values=y, hole=0.45, **seq)          # donut: the centre stays readable
        fig.update_traces(textposition="inside", textinfo="percent+label", sort=False)
    elif kind == "Line":
        fig = px.line(d, x=x, y=y, color=color, markers=True, **seq)
    elif kind == "Area":
        fig = px.area(d, x=x, y=y, color=color, **seq)
    elif kind == "Scatter":
        label = next((c for c in df.columns if c not in (x, y) and df[c].dtype == object), None)
        fig = px.scatter(d, x=x, y=y, color=color, hover_name=label, **seq)
    elif _is_time(df, x) or color or len(d) > 30:
        fig = px.bar(d, x=x, y=y, color=color, barmode="group", **seq)
    else:                                                       # categories: horizontal, biggest on top
        d = d.sort_values(y)
        fig = px.bar(d, x=y, y=x, orientation="h", **seq)
        fig.update_layout(height=max(260, 28 * len(d) + 80))
    fig.update_layout(title=title, hovermode="x unified" if kind in ("Line", "Area") else "closest")
    if kind in ("Line", "Area", "Bar"):
        fig.update_yaxes(rangemode="tozero")
    return fig
