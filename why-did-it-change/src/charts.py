"""Plotly chart builders for KPI waterfall bridges and segment breakdowns."""

import pandas as pd
import plotly.graph_objects as go

from src.decomposer import BridgeResult


def build_waterfall_chart(bridge: BridgeResult, unit: str = "₹") -> go.Figure:
    """Create a Plotly Waterfall chart (green = increase, red = decrease)."""
    labels = [bridge.period_a] + [d.name for d in bridge.drivers] + [bridge.period_b]
    measures = ["absolute"] + ["relative"] * len(bridge.drivers) + ["total"]
    values = [bridge.value_a] + [d.impact for d in bridge.drivers] + [bridge.value_b]

    text = [f"{unit}{bridge.value_a:,.1f}"]
    for d in bridge.drivers:
        sign = "+" if d.impact >= 0 else "-"
        text.append(f"{sign}{unit}{abs(d.impact):,.1f}")
    text.append(f"{unit}{bridge.value_b:,.1f}")

    fig = go.Figure(
        go.Waterfall(
            orientation="v",
            measure=measures,
            x=labels,
            y=values,
            text=text,
            textposition="outside",
            cliponaxis=False,
            connector={"line": {"color": "#94a3b8", "width": 1}},
            increasing={"marker": {"color": "#16a34a"}},
            decreasing={"marker": {"color": "#dc2626"}},
            totals={"marker": {"color": "#1e293b"}},
        )
    )
    fig.update_layout(
        title=f"{bridge.kpi}: {bridge.period_a} → {bridge.period_b} ({bridge.total_change:+,.2f} {unit})",
        yaxis_title=f"{bridge.kpi} ({unit})",
        xaxis=dict(type="category"),
        yaxis=dict(automargin=True),
        font=dict(family="DM Sans, system-ui, sans-serif"),
        showlegend=False,
        template="plotly_white",
        margin=dict(t=64, b=52, l=56, r=32),
        height=440,
    )
    return fig


def build_segment_delta_chart(seg_df: pd.DataFrame, kpi: str, unit: str = "pp") -> go.Figure:
    """Create a horizontal bar chart showing KPI change by segment (no forced waterfall)."""
    values = seg_df["Change"].astype(float)
    colors = ["#16a34a" if v >= 0 else "#dc2626" for v in values]

    # Add explicit horizontal range padding so outside text labels never clip.
    min_v = float(values.min())
    max_v = float(values.max())
    span = max(abs(max_v - min_v), abs(max_v), abs(min_v), 1.0)
    x_min = min(0.0, min_v - span * 0.28)
    x_max = max(0.0, max_v + span * 0.28)

    fig = go.Figure(
        go.Bar(
            x=values,
            y=seg_df["Segment"],
            orientation="h",
            marker_color=colors,
            text=[f"{v:+.2f} {unit}" for v in values],
            textposition="outside",
            cliponaxis=False,
        )
    )
    fig.update_layout(
        title=f"{kpi} Change by Segment ({unit})",
        xaxis_title=f"Change ({unit})",
        yaxis=dict(autorange="reversed", automargin=True),
        xaxis=dict(range=[x_min, x_max], automargin=True, zeroline=True, zerolinecolor="#94a3b8"),
        font=dict(family="DM Sans, system-ui, sans-serif"),
        template="plotly_white",
        margin=dict(t=60, b=44, l=115, r=44),
        height=max(300, 42 * len(seg_df) + 120),
    )
    return fig
