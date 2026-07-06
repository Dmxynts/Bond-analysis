"""
共享 UI 组件
"""
import plotly.graph_objects as go
from dash import html
import dash_bootstrap_components as dbc
import pandas as pd


def empty_figure(msg: str = "等待数据..."):
    """返回空图占位"""
    fig = go.Figure()
    fig.add_annotation(text=msg, x=0.5, y=0.5, showarrow=False, xref="paper", yref="paper")
    fig.update_layout(template="plotly_white", height=300)
    return fig


def metric_card(title: str, value: str, color: str | None = None) -> dbc.Card:
    """指标卡片"""
    style = {"border-left": f"4px solid {color}"} if color else {}
    return dbc.Card(
        dbc.CardBody([
            html.Small(title, className="text-muted", style={"font-size": "0.8rem"}),
            html.Div(value, className="fw-bold", style={"font-size": "1.1rem"}),
        ]),
        className="shadow-sm mb-2",
        style=style,
    )


def df_from_store(data) -> pd.DataFrame:
    """从 Store dict (orient=\"split\") 恢复 DataFrame"""
    if data is None:
        return pd.DataFrame()
    return pd.DataFrame(data["data"], columns=data["columns"], index=data.get("index"))
