"""
Visual system for the dashboard: palette, Plotly template, number formats.

Palette = the validated reference instance from the dataviz method (light mode):
  - one series            -> SERIES[0] (blue)
  - several series        -> SERIES in fixed order, never cycled or re-ranked
  - magnitude (heatmaps)  -> SEQ_BLUE, one hue light -> dark
  - good / bad state      -> STATUS, always with an icon + text label
"""
import plotly.graph_objects as go
import plotly.io as pio

SERIES = ["#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac", "#008a17", "#6a4ce2", "#ec4647"]
SEQ_BLUE = ["#cce3fd", "#9dc8f7", "#6aabf1", "#338ced", "#2370cd", "#1757ac", "#0e3d7e"]
ORDINAL_BLUE = ["#84b9f3", "#519ced", "#257de0", "#1b64be", "#0f4a96"]   # 5 ordered steps (funnel)
STATUS = {"good": "#0aac23", "warning": "#fbb315", "serious": "#f18a59", "critical": "#dc3c3d"}
MUTED = "#c2c2c2"                      # de-emphasised marks (gray the rest)
INK, INK_2 = "#191919", "#666666"
GRID, AXIS, SURFACE = "#e7e7e7", "#c2c2c2", "#ffffff"
FONT = 'system-ui, -apple-system, "Segoe UI", sans-serif'

pio.templates["darkstore"] = go.layout.Template(
    layout=dict(
        font=dict(family=FONT, color=INK, size=13),
        paper_bgcolor=SURFACE,
        plot_bgcolor=SURFACE,
        colorway=SERIES,
        margin=dict(l=8, r=16, t=48, b=8),
        title=dict(font=dict(size=15, color=INK), x=0, xanchor="left", y=0.97),
        xaxis=dict(showgrid=False, linecolor=AXIS, ticks="", tickfont=dict(color=INK_2),
                   title=dict(font=dict(color=INK_2, size=12)), zeroline=False),
        yaxis=dict(gridcolor=GRID, gridwidth=1, linecolor=AXIS, showline=False, ticks="",
                   tickfont=dict(color=INK_2), title=dict(font=dict(color=INK_2, size=12)),
                   zeroline=False),
        legend=dict(orientation="h", yanchor="bottom", y=1.0, xanchor="right", x=1,
                    font=dict(color=INK_2, size=12), title=None),
        hoverlabel=dict(bgcolor=SURFACE, bordercolor=AXIS, font=dict(color=INK, family=FONT)),
        bargap=0.25,
        barcornerradius=4,
    ),
    data=dict(
        scatter=[go.Scatter(line=dict(width=2), marker=dict(size=8))],
        bar=[go.Bar(marker=dict(line=dict(width=2, color=SURFACE)))],   # 2px surface gap
    ),
)
pio.templates.default = "darkstore"

PLOTLY_CONFIG = {"displayModeBar": False, "responsive": True}


def inr(x: float, decimals: int = 2) -> str:
    """Indian-style money: Rs 3.58 Cr, Rs 12.4 L, Rs 9,153."""
    if x is None:
        return "-"
    x = float(x)
    if abs(x) >= 1e7:
        return f"₹{x / 1e7:.{decimals}f} Cr"
    if abs(x) >= 1e5:
        return f"₹{x / 1e5:.{decimals}f} L"
    return f"₹{x:,.0f}"


def num(x: float) -> str:
    return f"{float(x):,.0f}"


def pct(x: float, decimals: int = 1) -> str:
    return f"{float(x):.{decimals}f}%"
