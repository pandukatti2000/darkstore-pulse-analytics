"""
Visual system for the dashboard: palette, Plotly template, number formats.

Palette = the validated reference instance from the dataviz method (light and dark columns):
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

# Dark mode: the same eight hues, stepped for a dark surface (reference palette, dark column).
SERIES_DARK = ["#338ced", "#e76624", "#00a888", "#d28e05", "#e24d8b", "#0aac23", "#9887ef", "#eb6263"]
DARK = dict(ink="#efefef", ink_2="#9c9c9c", grid="#303030", axis="#474747",
            surface="#0e1117")   # = the page background of Streamlit's built-in dark theme
LIGHT = dict(ink=INK, ink_2=INK_2, grid=GRID, axis=AXIS, surface=SURFACE)


def _template(c, series):
    """One Plotly template per mode, so charts match the page in light and dark."""
    return go.layout.Template(
        layout=dict(
            font=dict(family=FONT, color=c["ink"], size=13),
            paper_bgcolor=c["surface"],
            plot_bgcolor=c["surface"],
            colorway=series,
            margin=dict(l=8, r=16, t=48, b=8),
            title=dict(font=dict(size=15, color=c["ink"]), x=0, xanchor="left", y=0.97),
            xaxis=dict(automargin=True, showgrid=False, linecolor=c["axis"], ticks="", tickfont=dict(color=c["ink_2"]),
                       title=dict(font=dict(color=c["ink_2"], size=12)), zeroline=False),
            yaxis=dict(automargin=True, gridcolor=c["grid"], gridwidth=1, linecolor=c["axis"], showline=False,
                       ticks="",
                       tickfont=dict(color=c["ink_2"]), title=dict(font=dict(color=c["ink_2"], size=12)),
                       zeroline=False),
            legend=dict(orientation="h", yanchor="bottom", y=1.0, xanchor="right", x=1,
                        font=dict(color=c["ink_2"], size=12), title=None),
            hoverlabel=dict(bgcolor=c["surface"], bordercolor=c["axis"], font=dict(color=c["ink"], family=FONT)),
            bargap=0.25,
            barcornerradius=4,
        ),
        data=dict(
            scatter=[go.Scatter(line=dict(width=2), marker=dict(size=8))],
            bar=[go.Bar(marker=dict(line=dict(width=2, color=c["surface"])))],   # 2px surface gap
        ),
    )


pio.templates["darkstore"] = _template(LIGHT, SERIES)
pio.templates["darkstore_dark"] = _template(DARK, SERIES_DARK)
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
