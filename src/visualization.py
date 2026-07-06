"""
可视化模块
基于 Plotly 构建交互式图表
"""

import plotly.graph_objects as go
import plotly.express as px
from plotly.subplots import make_subplots
import pandas as pd
import numpy as np


def yield_curve_chart(
    df: pd.DataFrame,
    title: str = "债券收益率曲线",
    tenors_col: str = "期限",
    rate_cols: list | None = None,
    fill_under: bool = False,
    annotate_tenors: list | None = None,
) -> go.Figure:
    """收益率曲线图"""
    if rate_cols is None:
        rate_cols = [c for c in df.columns if "收益率" in c or "收益" in c or "率" in c]

    fig = go.Figure()
    colors = ["#1f77b4", "#ff7f0e", "#2ca02c", "#d62728", "#9467bd"]

    for i, col in enumerate(rate_cols):
        if col not in df.columns:
            continue
        trace = go.Scatter(
            x=df[tenors_col], y=df[col],
            mode="lines+markers",
            name=col,
            line=dict(color=colors[i % len(colors)], width=2.5),
            marker=dict(size=6),
        )
        if i == 0 and fill_under:
            trace.fill = "tozeroy"
            trace.fillcolor = f"rgba{tuple(int(colors[i][j:j+2], 16) for j in (1, 3, 5)) + (0.08,)}"
        fig.add_trace(trace)

    # 标注关键期限
    if annotate_tenors and len(rate_cols) > 0:
        gov_col = rate_cols[0]
        for t in annotate_tenors:
            row = df[df[tenors_col] == t]
            if row.empty:
                continue
            y_val = row[gov_col].values[0]
            fig.add_annotation(
                x=t, y=y_val,
                text=f"{y_val:.2f}%",
                showarrow=False,
                yshift=12,
                font=dict(size=11, color="#1f77b4", weight=600),
                bgcolor="rgba(255,255,255,0.85)",
                borderpad=2,
            )

    fig.update_layout(
        title=dict(text=title, x=0.5),
        xaxis=dict(title="期限", tickangle=45),
        yaxis=dict(title="收益率 (%)", tickformat=".2f", zeroline=False),
        hovermode="x unified",
        legend=dict(orientation="h", y=1.12),
        template="plotly_white",
        margin=dict(l=40, r=40, t=60, b=40),
    )
    return fig


def yield_curve_3d(history: pd.DataFrame) -> go.Figure:
    """收益率曲线 3D 动态图（时间 × 期限 × 收益率）"""
    fig = go.Figure(data=[go.Scatter3d(
        x=history["date"],
        y=history["期限"],
        z=history["收益率"],
        mode="markers",
        marker=dict(size=3, color=history["收益率"], colorscale="Viridis", showscale=True),
    )])
    fig.update_layout(
        title=dict(text="收益率曲线 3D 动态", x=0.5),
        scene=dict(
            xaxis_title="日期",
            yaxis_title="期限",
            zaxis_title="收益率 (%)",
        ),
        template="plotly_white",
        height=600,
    )
    return fig


def price_yield_curve(
    face_value: float = 100,
    coupon_rate: float = 0.03,
    years_to_maturity: float = 10,
    freq: int = 2,
) -> go.Figure:
    """价格-收益率关系图"""
    ytm_range = np.linspace(0.001, 0.10, 100)

    from .bond_calculations import price_from_ytm, modified_duration, convexity
    prices = [price_from_ytm(y, face_value, coupon_rate, years_to_maturity, freq) for y in ytm_range]

    base_ytm = coupon_rate
    base_price = price_from_ytm(base_ytm, face_value, coupon_rate, years_to_maturity, freq)

    fig = go.Figure()
    fig.add_trace(go.Scatter(
        x=ytm_range * 100,
        y=prices,
        mode="lines",
        name="价格-收益率",
        line=dict(color="#1f77b4", width=3),
    ))
    fig.add_trace(go.Scatter(
        x=[base_ytm * 100],
        y=[base_price],
        mode="markers",
        name=f"票面利率点 ({base_ytm*100:.2f}%)",
        marker=dict(color="red", size=12, symbol="star"),
    ))

    fig.update_layout(
        title=dict(text="价格-收益率关系 (凸性效应)", x=0.5),
        xaxis=dict(title="到期收益率 (%)", tickformat=".1f"),
        yaxis=dict(title="债券价格", tickformat=".2f"),
        template="plotly_white",
        hovermode="x",
        margin=dict(l=40, r=40, t=60, b=40),
    )
    return fig


def duration_convexity_chart(
    face_value: float = 100,
    coupon_rate: float = 0.03,
    years_to_maturity: float = 10,
    freq: int = 2,
) -> go.Figure:
    """久期与凸性随收益率变化图"""
    ytm_range = np.linspace(0.005, 0.10, 50)

    from .bond_calculations import macaulay_duration, convexity

    macs = [macaulay_duration(y, face_value, coupon_rate, years_to_maturity, freq) for y in ytm_range]
    convs = [convexity(y, face_value, coupon_rate, years_to_maturity, freq) for y in ytm_range]

    fig = make_subplots(specs=[[{"secondary_y": True}]])
    fig.add_trace(go.Scatter(
        x=ytm_range * 100, y=macs, mode="lines",
        name="麦考利久期 (年)", line=dict(color="#1f77b4", width=2.5),
    ), secondary_y=False)
    fig.add_trace(go.Scatter(
        x=ytm_range * 100, y=convs, mode="lines",
        name="凸性", line=dict(color="#ff7f0e", width=2.5),
    ), secondary_y=True)

    fig.update_layout(
        title=dict(text="久期与凸性 vs 收益率", x=0.5),
        template="plotly_white",
        hovermode="x unified",
        margin=dict(l=40, r=40, t=60, b=40),
    )
    fig.update_xaxes(title_text="到期收益率 (%)")
    fig.update_yaxes(title_text="久期 (年)", secondary_y=False)
    fig.update_yaxes(title_text="凸性", secondary_y=True)
    return fig


def spread_chart(df: pd.DataFrame, col_x: str, col_y: str, label: str) -> go.Figure:
    """利差走势图"""
    if df.empty or col_x not in df.columns or col_y not in df.columns:
        return go.Figure()

    fig = go.Figure()
    fig.add_trace(go.Scatter(
        x=df[col_x], y=df[col_y],
        mode="lines",
        name=label,
        fill="tozeroy",
        line=dict(color="#d62728", width=2),
    ))
    fig.update_layout(
        title=dict(text=label, x=0.5),
        xaxis=dict(title="时间"),
        yaxis=dict(title="利差 (bp)", tickformat=".0f"),
        template="plotly_white",
        hovermode="x",
        margin=dict(l=40, r=40, t=60, b=40),
    )
    return fig


def duration_bar_chart(bonds: list[dict]) -> go.Figure:
    """债券久期对比柱状图"""
    df = pd.DataFrame(bonds)
    fig = go.Figure()
    fig.add_trace(go.Bar(
        x=df["name"], y=df["duration"],
        marker_color=df.get("color", "#1f77b4"),
        text=df["duration"].round(2),
        textposition="outside",
    ))
    fig.update_layout(
        title=dict(text="债券久期对比", x=0.5),
        xaxis=dict(title="债券"),
        yaxis=dict(title="久期 (年)"),
        template="plotly_white",
        margin=dict(l=40, r=40, t=60, b=80),
    )
    return fig


def macro_gauge(value: float, title: str, min_v: float = -5, max_v: float = 15) -> go.Figure:
    """宏观经济指标仪表盘"""
    fig = go.Figure(go.Indicator(
        mode="gauge+number+delta",
        value=value,
        title=dict(text=title),
        delta=dict(reference=0),
        gauge=dict(
            axis=dict(range=[min_v, max_v], tickformat=".1f"),
            bar=dict(color="royalblue"),
            steps=[
                dict(range=[min_v, 0], color="lightcoral"),
                dict(range=[0, max_v * 0.5], color="lightgreen"),
                dict(range=[max_v * 0.5, max_v], color="gold"),
            ],
        ),
    ))
    fig.update_layout(
        height=250,
        margin=dict(l=30, r=30, t=40, b=20),
        template="plotly_white",
    )
    return fig
