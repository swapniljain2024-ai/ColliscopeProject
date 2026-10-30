"""Plotly helpers shared by the result pages."""
from __future__ import annotations

import plotly.graph_objects as go

from dashboard.data_loader import ALGO_COLOR, ALGO_LABEL, ALGO_ORDER

LAYOUT = dict(
    template="plotly_white",
    paper_bgcolor="rgba(0,0,0,0)",
    plot_bgcolor="rgba(255,255,255,0.6)",
    margin=dict(l=10, r=10, t=48, b=10),
    height=380,
    legend=dict(orientation="h", y=-0.22, font=dict(color="#0f172a", size=11)),
    font=dict(family="Inter, -apple-system, BlinkMacSystemFont, Segoe UI, Roboto, Helvetica, Arial, sans-serif", size=12, color="#0f172a"),
    xaxis=dict(gridcolor="#e2e8f0", linecolor="#cbd5e1", tickfont=dict(color="#334155", size=11)),
    yaxis=dict(gridcolor="#e2e8f0", linecolor="#cbd5e1", tickfont=dict(color="#334155", size=11)),
)


def grouped_bar(df, value, title, ytitle, group="algo", x="dataset", spread=True, scale=1.0, colors=None, labels=None):
    """Bars of ``value`` (a column, or a metric stem with _median/_min/_max columns) per x, grouped."""
    col = value + "_median" if value + "_median" in df.columns else value
    fig = go.Figure()
    order = [g for g in (ALGO_ORDER if group == "algo" else sorted(df[group].unique())) if g in set(df[group])]
    for g in order:
        d = df[df[group] == g].sort_values(x)
        err = None
        if spread and value + "_min" in df.columns:
            err = dict(type="data", symmetric=False, array=(d[value + "_max"] - d[col]) * scale,
                       arrayminus=(d[col] - d[value + "_min"]) * scale, thickness=1.2, width=2.5, color="#64748b")
        fig.add_bar(name=(labels or ALGO_LABEL).get(g, str(g)), x=d[x], y=d[col] * scale, error_y=err,
                    marker_color=(colors or ALGO_COLOR).get(g))
    fig.update_layout(title=title, yaxis_title=ytitle, barmode="group", **LAYOUT)
    return fig


def lines(df, xcol, value, title, xtitle, ytitle, scale=1.0):
    col = value + "_median" if value + "_median" in df.columns else value
    fig = go.Figure()
    for g in [a for a in ALGO_ORDER if a in set(df["algo"])]:
        d = df[df["algo"] == g].sort_values(xcol)
        fig.add_scatter(name=ALGO_LABEL[g], x=d[xcol], y=d[col] * scale, mode="lines+markers",
                        line=dict(color=ALGO_COLOR[g]))
    fig.update_layout(title=title, xaxis_title=xtitle, yaxis_title=ytitle, **LAYOUT)
    return fig


def caption(run_meta, df, what, aggregation="median of the measured repetitions; whiskers show min and max"):
    reps = sorted(set(int(r) for r in df["reps"])) if len(df) else []
    return ("%s. Datasets: %s. Repetitions: %s (+%s warm-up). Aggregation: %s. Build: %s, %s. Run: %s."
            % (what, ", ".join(sorted(set(df["dataset"]))) if len(df) else "-",
               "/".join(map(str, reps)) or "-", "/".join(str(int(w)) for w in sorted(set(df["warmup"]))) if len(df) else "-",
               aggregation, run_meta.get("compiler", "unknown compiler"), run_meta.get("build_flags", ""),
               run_meta.get("run_id", "-")))
