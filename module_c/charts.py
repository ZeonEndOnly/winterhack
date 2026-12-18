"""Plotly chart helpers. Colours are fixed per segment so a segment looks the same on every page."""
from __future__ import annotations

import pandas as pd
import plotly.graph_objects as go

from contracts.windows import hhmm_to_slot, slot_to_hhmm

PALETTE = ["#2563eb", "#d97706", "#059669", "#7c3aed", "#db2777", "#0891b2", "#65a30d", "#dc2626"]
GREY = "#94a3b8"


def seg_color(segment_id: int) -> str:
    return PALETTE[int(segment_id) % len(PALETTE)]


def _hour_axis(fig: go.Figure, iv: int):
    spd = 24 * 60 // iv
    ticks = list(range(0, spd + 1, 60 // iv * 3))
    fig.update_xaxes(tickvals=ticks, ticktext=[slot_to_hhmm(t % spd, iv) if t < spd else "24:00" for t in ticks],
                     title="Time of day")
    fig.update_layout(margin=dict(l=10, r=10, t=40, b=10), hovermode="x unified",
                      legend=dict(orientation="h", y=-0.2), plot_bgcolor="white")
    fig.update_yaxes(gridcolor="#e2e8f0", title="kW")


def shade_window(fig: go.Figure, window, iv: int, label: str, color: str = "#fecaca"):
    spd = 24 * 60 // iv
    a, b = hhmm_to_slot(window[0], iv), hhmm_to_slot(window[1], iv)
    spans = [(a, b)] if b > a else [(a, spd), (0, b)]
    for i, (x0, x1) in enumerate(spans):
        fig.add_vrect(x0=x0, x1=x1, fillcolor=color, opacity=0.35, line_width=0,
                      annotation_text=label if i == 0 else None, annotation_position="top left")


def group_curve(curve: pd.DataFrame, title: str, iv: int, peak=None, color: str = "#1e293b") -> go.Figure:
    fig = go.Figure(go.Scatter(x=curve["slot"], y=curve["kw"], mode="lines", line=dict(color=color, width=2.5),
                               name="Load", hovertemplate="%{y:.1f} kW"))
    if peak:
        shade_window(fig, peak, iv, f"Peak {peak[0]}-{peak[1]}")
    fig.update_layout(title=title)
    _hour_axis(fig, iv)
    return fig


def segment_profiles(prof: pd.DataFrame, iv: int, metric: str = "mean_kw", band: bool = True) -> go.Figure:
    fig = go.Figure()
    for sid, g in prof.sort_values("slot").groupby("segment_id"):
        c = seg_color(sid)
        label = g["segment_label"].iat[0]
        if band and metric == "mean_kw":
            fig.add_trace(go.Scatter(x=pd.concat([g.slot, g.slot[::-1]]), y=pd.concat([g.p75_kw, g.p25_kw[::-1]]),
                                     fill="toself", fillcolor=c, opacity=0.15, line=dict(width=0),
                                     hoverinfo="skip", showlegend=False))
        fig.add_trace(go.Scatter(x=g["slot"], y=g[metric], mode="lines", name=label, line=dict(color=c, width=2.5),
                                 hovertemplate="%{y:.2f} kW"))
    _hour_axis(fig, iv)
    return fig


def sim_chart(baseline: pd.DataFrame, scenario: pd.DataFrame, iv: int, peak, dest) -> go.Figure:
    fig = go.Figure()
    fig.add_trace(go.Scatter(x=baseline["slot"], y=baseline["kw"], name="Today", line=dict(color=GREY, width=2, dash="dot")))
    fig.add_trace(go.Scatter(x=scenario["slot"], y=scenario["kw"], name="After shift", line=dict(color="#2563eb", width=3)))
    shade_window(fig, peak, iv, "Peak", "#fecaca")
    shade_window(fig, dest, iv, "Shift to", "#bbf7d0")
    _hour_axis(fig, iv)
    return fig


def bar(df: pd.DataFrame, x: str, y: str, color_by: str | None = None, title: str = "", fmt: str = ".1f") -> go.Figure:
    colors = [seg_color(v) for v in df[color_by]] if color_by else "#2563eb"
    fig = go.Figure(go.Bar(x=df[x], y=df[y], marker_color=colors, text=df[y].map(lambda v: f"{v:{fmt}}"),
                           textposition="outside"))
    fig.update_layout(title=title, margin=dict(l=10, r=10, t=40, b=10), plot_bgcolor="white", yaxis=dict(gridcolor="#e2e8f0"))
    return fig
