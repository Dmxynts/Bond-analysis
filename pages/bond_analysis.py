"""
债券市场分析 — 行情浏览、单券定价与风险度量
"""
import dash
from dash import html, dcc, callback, Input, Output, State, dash_table
from dash.dash_table.Format import Format, Scheme
import dash_bootstrap_components as dbc
import plotly.graph_objects as go
import pandas as pd
import numpy as np
import re
from dash.exceptions import PreventUpdate

from src.bond_calculations import (
    price_from_ytm, calculate_ytm, macaulay_duration,
    modified_duration, convexity, dv01, price_change_approx,
)
from src.visualization import price_yield_curve, duration_convexity_chart
from components import df_from_store

dash.register_page(__name__, path="/bond-analysis")

# ── Constants ──

_TYPE_COLORS = {
    "国债": "#1f77b4", "国开债": "#ff7f0e", "农发债": "#2ca02c",
    "进出口债": "#d62728", "同业存单": "#9467bd", "二级资本债": "#8c564b",
    "永续债": "#e377c2", "地方债": "#7f7f7f", "其他": "#bcbd22",
}

_TABLE_COLUMNS = [
    {"name": "债券简称", "id": "债券简称", "type": "text"},
    {"name": "类型", "id": "债券类型", "type": "text"},
    {"name": "最新收益率", "id": "最新收益率", "type": "numeric",
     "format": Format(precision=2, scheme=Scheme.fixed)},
    {"name": "成交净价", "id": "成交净价", "type": "numeric",
     "format": Format(precision=2, scheme=Scheme.fixed)},
    {"name": "涨跌", "id": "涨跌", "type": "numeric",
     "format": Format(precision=2, scheme=Scheme.fixed)},
    {"name": "加权收益率", "id": "加权收益率", "type": "numeric",
     "format": Format(precision=2, scheme=Scheme.fixed)},
]


# ── Helpers ──

def metric_card(title: str, value: str, color: str | None = None) -> dbc.Card:
    style = {"border-left": f"4px solid {color}"} if color else {}
    return dbc.Card(dbc.CardBody([
        html.Small(title, className="text-muted d-block", style={"fontSize": "0.8rem"}),
        html.Strong(value, style={"fontSize": "1.1rem"}),
    ]), className="shadow-sm text-center mb-2", style=style)


def _find_bond_static(name: str, bond_json, spot_bond: dict | None = None) -> pd.Series | None:
    """在静态债券 store 中按简称查找，无匹配时从行情数据估算"""
    if not name:
        return None
    # 优先查找静态数据
    if bond_json is not None:
        bonds = df_from_store(bond_json)
        for col in ("债券名称", "债券简称"):
            if col in bonds.columns:
                match = bonds[bonds[col] == name]
                if not match.empty:
                    return match.iloc[0]
        for col in ("债券名称", "债券简称"):
            if col in bonds.columns:
                match = bonds[bonds[col].str.contains(name[:4], case=False, na=False)]
                if not match.empty:
                    return match.iloc[0]
    # 无匹配时从行情数据估算
    if spot_bond is None:
        return None
    return _estimate_bond_params(name, spot_bond)


def _estimate_bond_params(name: str, spot: dict) -> pd.Series:
    """从行情数据（＋简称编码推测）估算债券参数"""
    btype = spot.get("债券类型", "其他")
    ytm = float(spot.get("最新收益率", 2.5))

    m = re.match(r'(\d{2})', name)
    issue_year = int(m.group(1)) + 2000 if m else 2020
    age = 2026 - issue_year

    base_tenors = {
        "国债": 10, "国开债": 10, "农发债": 10, "进出口债": 10,
        "同业存单": 1, "二级资本债": 10, "永续债": 5, "地方债": 10,
    }
    remaining = max(0.5, base_tenors.get(btype, 5) - age)

    ratings = {
        "国债": "AAA", "国开债": "AAA", "农发债": "AAA", "进出口债": "AAA",
        "同业存单": "AA+", "二级资本债": "AA+", "永续债": "AA+", "地方债": "AAA",
    }

    return pd.Series({
        "债券代码": spot.get("债券简称", name),
        "债券类型": btype,
        "评级": ratings.get(btype, "AA"),
        "到期收益率": ytm,
        "票面利率": ytm,  # 近似：活跃券 YTM ≈ 票面
        "剩余期限": remaining,
        "付息频率": 2,
    })


def _sensitivity_table(ytm, face, coupon, maturity, freq) -> html.Div:
    """收益率变动敏感度全景表"""
    bp_range = list(range(-200, 201, 20))
    rows = []
    for bp in bp_range:
        r = price_change_approx(ytm, bp / 10000, face, coupon, maturity, freq)
        rows.append(html.Tr([
            html.Td(f"{bp}"),
            html.Td(f"{r['duration_pct']:.4f}"),
            html.Td(f"{r['convexity_pct']:.4f}"),
            html.Td(f"{r['approx_total_pct']:.4f}"),
            html.Td(f"{r['exact_change_pct']:.4f}"),
        ]))
    return dbc.Table(
        [html.Thead(html.Tr([
            html.Th("Δy (bp)"), html.Th("久期近似%"),
            html.Th("凸性修正%"), html.Th("近似合计%"),
            html.Th("精确变化%"),
        ])), html.Tbody(rows)],
        bordered=True, hover=True, size="sm",
    )


def _sensitivity_chart(ytm, face, coupon, maturity, freq) -> go.Figure:
    """价格变化近似 vs 精确对比图"""
    bp_range = list(range(-200, 201, 20))
    df = pd.DataFrame([
        {"bp": bp, **price_change_approx(ytm, bp / 10000, face, coupon, maturity, freq)}
        for bp in bp_range
    ])
    fig = go.Figure()
    fig.add_trace(go.Scatter(x=df["bp"], y=df["exact_change_pct"], mode="lines", name="精确变化"))
    fig.add_trace(go.Scatter(x=df["bp"], y=df["approx_total_pct"], mode="lines",
                             name="久期+凸性近似", line=dict(dash="dash")))
    fig.add_trace(go.Scatter(x=df["bp"], y=df["duration_pct"], mode="lines",
                             name="仅久期近似", line=dict(dash="dot")))
    fig.update_layout(
        title="价格变化近似 vs 精确值",
        xaxis_title="收益率变动 (bp)", yaxis_title="价格变化 (%)",
        template="plotly_white", hovermode="x unified",
        margin=dict(l=40, r=20, t=40, b=30), height=280,
    )
    return fig


# ── Layout ──

layout = html.Div([
    html.H1("债券市场分析", className="mb-4"),
    dcc.Store(id="ba-bond-params"),

    # ── Filter row ──
    dbc.Card(dbc.CardBody([
        dbc.Row([
            dbc.Col([
                dbc.Label("债券类型", className="fw-bold small"),
                dcc.Dropdown(
                    id="ba-type-filter",
                    options=[{"label": t, "value": t} for t in [
                        "国债", "国开债", "农发债", "进出口债",
                        "同业存单", "二级资本债", "永续债", "地方债",
                    ]],
                    multi=True, placeholder="全部类型",
                ),
            ], width=3),
            dbc.Col([
                dbc.Label("收益率范围 (%)", className="fw-bold small"),
                dcc.RangeSlider(
                    id="ba-yield-range", min=0, max=5, step=0.1,
                    value=[0, 5],
                    marks={i: str(i) for i in range(0, 6)},
                    tooltip={"placement": "bottom", "always_visible": False},
                ),
            ], width=4),
            dbc.Col([
                dbc.Label("净价范围", className="fw-bold small"),
                dcc.Dropdown(
                    id="ba-price-filter",
                    options=[
                        {"label": "全部", "value": "all"},
                        {"label": "< 100", "value": "lt100"},
                        {"label": "100 - 101", "value": "100-101"},
                        {"label": "101 - 102", "value": "101-102"},
                        {"label": "> 102", "value": "gt102"},
                    ],
                    value="all", clearable=False,
                ),
            ], width=2),
            dbc.Col([
                dbc.Label("搜索", className="fw-bold small"),
                dbc.Input(id="ba-search", placeholder="输入债券简称...",
                          type="text", debounce=True),
            ], width=3),
        ]),
    ]), className="shadow-sm mb-3"),

    # ── Result bar + DataTable ──
    html.Div(id="ba-result-bar", className="mb-2"),
    dcc.Loading(id="ba-table-loading", type="circle", children=[
        dash_table.DataTable(
            id="ba-bond-table",
            columns=_TABLE_COLUMNS,
            page_size=25,
            sort_action="native",
            style_table={"overflowX": "auto"},
            style_cell={
                "fontSize": "0.85rem",
                "padding": "6px 10px",
                "textAlign": "right",
                "fontFamily": "inherit",
            },
            style_cell_conditional=[
                {"if": {"column_id": "债券简称"}, "textAlign": "left"},
                {"if": {"column_id": "债券类型"}, "textAlign": "center"},
            ],
            style_header={
                "fontWeight": 600, "backgroundColor": "#f8f9fa",
                "borderBottom": "2px solid #dee2e6",
            },
            style_data_conditional=[
                {"if": {"row_index": "odd"}, "backgroundColor": "#f8f9fa"},
                {"if": {"state": "selected"},
                 "backgroundColor": "rgba(13, 110, 253, 0.08) !important",
                 "border": "1px solid #0d6efd"},
            ],
            row_selectable="single",
            selected_rows=[],
            page_action="native",
            editable=False,
        ),
    ]),

    html.Hr(className="my-4"),

    # ── Bond detail section ──
    html.Div(id="ba-detail-header"),
    dcc.Loading(id="ba-detail-loading", type="circle", children=[
        html.Div(id="ba-detail-content"),
    ]),
])


# ── 回调: 筛选 ──

@callback(
    Output("ba-bond-table", "data"),
    Output("ba-bond-table", "selected_rows"),
    Output("ba-result-bar", "children"),
    Input("shared-bond-spot-store", "data"),
    Input("ba-type-filter", "value"),
    Input("ba-yield-range", "value"),
    Input("ba-price-filter", "value"),
    Input("ba-search", "value"),
)
def _filter_bonds(bond_json, types, yield_range, price_range, search_text):
    if bond_json is None:
        return [], [], html.Span("加载中...", className="text-muted")

    df = df_from_store(bond_json)
    if df.empty:
        return [], [], html.Span("暂无数据", className="text-muted")

    mask = pd.Series(True, index=df.index)
    if types and len(types) > 0:
        mask &= df["债券类型"].isin(types)
    if yield_range:
        y_low, y_high = yield_range
        mask &= (df["最新收益率"] >= y_low) & (df["最新收益率"] <= y_high)
    if price_range and price_range != "all":
        if price_range == "lt100":
            mask &= df["成交净价"] < 100
        elif price_range == "100-101":
            mask &= (df["成交净价"] >= 100) & (df["成交净价"] <= 101)
        elif price_range == "101-102":
            mask &= (df["成交净价"] > 101) & (df["成交净价"] <= 102)
        elif price_range == "gt102":
            mask &= df["成交净价"] > 102
    if search_text:
        mask &= df["债券简称"].str.contains(search_text, case=False, na=False)

    filtered = df[mask]
    display_cols = ["债券简称", "债券类型", "最新收益率", "成交净价", "涨跌", "加权收益率"]

    result_bar = html.Span(
        f"共 {len(filtered)} 只债券（筛选自 {len(df)} 只）",
        className="text-muted small",
    )
    return filtered[display_cols].to_dict("records"), [], result_bar


# ── 回调: 选中债券 → 定价 + 风险详情 ──

@callback(
    Output("ba-detail-header", "children"),
    Output("ba-detail-content", "children"),
    Output("ba-bond-params", "data"),
    Input("ba-bond-table", "derived_virtual_data"),
    Input("ba-bond-table", "derived_virtual_selected_rows"),
    State("shared-bond-store", "data"),
)
def _show_bond_detail(virtual_data, selected_rows, static_bond_json):
    if not selected_rows or not virtual_data:
        return (
            html.Div(),
            html.Div(html.Span("请在上方表格中点击一只债券查看定价与风险分析",
                               className="text-muted"), className="text-center py-4"),
            {},
        )

    idx = selected_rows[0]
    if idx >= len(virtual_data):
        return html.Div(), html.Div(), {}
    bond = virtual_data[idx]
    name = bond.get("债券简称", "")

    # 查找静态数据（无匹配时从行情估算）
    static = _find_bond_static(name, static_bond_json, bond)
    if static is None:
        return html.Div(), html.Div(html.Span("无法获取该债券定价参数",
                                               className="text-muted"), className="text-center py-4"), {}

    code = static.get("债券代码", "—")
    btype = static.get("债券类型", bond.get("债券类型", "—"))
    rating = static.get("评级", "—")
    ytm_pct = float(static["到期收益率"])
    coupon_pct = float(static["票面利率"])
    maturity = float(static["剩余期限"])
    freq = int(static["付息频率"])
    face = 100.0

    ytm = ytm_pct / 100
    coupon = coupon_pct / 100

    header = html.H4(f"{name}（{code}）", className="mb-3")

    # ── 基本信息行 ──
    info_row = dbc.Row([
        dbc.Col(metric_card("债券代码", code), width=3),
        dbc.Col(metric_card("类型", btype), width=3),
        dbc.Col(metric_card("评级", rating), width=3),
        dbc.Col(metric_card("到期收益率", f"{ytm_pct:.2f}%"), width=3),
    ], className="mb-2")

    # ── 定价指标 ──
    price = price_from_ytm(ytm, face, coupon, maturity, freq)
    mac_d = macaulay_duration(ytm, face, coupon, maturity, freq)
    mod_d = modified_duration(ytm, face, coupon, maturity, freq)
    conv = convexity(ytm, face, coupon, maturity, freq)
    d01 = dv01(ytm, face, coupon, maturity, freq)

    pricing_row = html.Div([
        html.H5("定价指标", className="mb-2"),
        dbc.Row([
            dbc.Col(metric_card("净价", f"{price:.4f}"), width=2),
            dbc.Col(metric_card("麦考利久期", f"{mac_d:.2f} 年"), width=2),
            dbc.Col(metric_card("修正久期", f"{mod_d:.2f}"), width=2),
            dbc.Col(metric_card("凸性", f"{conv:.2f}"), width=2),
            dbc.Col(metric_card("DV01", f"{d01:.4f}"), width=2),
        ]),
    ], className="mb-3")

    # ── 图表 ──
    price_fig = price_yield_curve(face, coupon, maturity, freq)
    dur_fig = duration_convexity_chart(face, coupon, maturity, freq)

    chart_row = dbc.Row([
        dbc.Col(dcc.Graph(figure=price_fig, config={"displayModeBar": False}), width=6),
        dbc.Col(dcc.Graph(figure=dur_fig, config={"displayModeBar": False}), width=6),
    ], className="mb-3")

    # ── 风险分析 ──
    delta_slider = html.Div([
        html.H5("风险分析", className="mb-2"),
        dbc.Label("收益率变动 (bp)"),
        dcc.Slider(
            id="ba-risk-delta", min=-200, max=200, step=5, value=10,
            marks={v: str(v) for v in range(-200, 201, 50)},
        ),
    ], className="mb-3")

    delta_output = html.Div(id="ba-risk-delta-output")

    sens_table = _sensitivity_table(ytm, face, coupon, maturity, freq)
    sens_chart = _sensitivity_chart(ytm, face, coupon, maturity, freq)

    risk_section = html.Div([
        delta_slider,
        delta_output,
        html.Details([
            html.Summary("收益率变动敏感度全景", className="fw-bold mt-2"),
            html.Div(sens_table, className="mt-2"),
        ], className="mb-3"),
        dcc.Graph(figure=sens_chart, config={"displayModeBar": False}),
        html.Details([
            html.Summary("📖 指标说明", className="fw-bold"),
            html.Div([
                html.P("**修正久期** — 收益率变化1%时价格近似变化百分比"),
                html.P("**凸性** — 久期随收益率变化的速度，正凸性意味着收益率下跌时涨更多、上涨时跌更少"),
                html.P("**DV01** — 收益率变动1bp时的价格变化金额"),
                html.P("**价格-收益率关系** — 由于凸性，价格与收益率呈凸向原点的曲线关系"),
            ]),
        ], className="mt-3"),
    ])

    # 存储债券参数供滑条回调使用
    params = {
        "face": face, "coupon": coupon, "ytm": ytm,
        "maturity": maturity, "freq": freq,
    }

    content = html.Div([
        info_row,
        pricing_row,
        chart_row,
        risk_section,
    ])

    return header, content, params


# ── 滑条联动 ──

@callback(
    Output("ba-risk-delta-output", "children"),
    Input("ba-risk-delta", "value"),
    State("ba-bond-params", "data"),
)
def _delta_update(delta_bp, params):
    if not params:
        return ""
    face = params["face"]
    coupon = params["coupon"]
    ytm = params["ytm"]
    maturity = params["maturity"]
    freq = params["freq"]

    result = price_change_approx(ytm, delta_bp / 10000, face, coupon, maturity, freq)
    return dbc.Row([
        dbc.Col(metric_card("久期近似变化", f'{result["duration_pct"]:.4f}%'), width=3),
        dbc.Col(metric_card("凸性修正", f'{result["convexity_pct"]:.4f}%'), width=3),
        dbc.Col(metric_card("合计近似", f'{result["approx_total_pct"]:.4f}%'), width=3),
        dbc.Col(metric_card("精确变化", f'{result["exact_change_pct"]:.4f}%'), width=3),
    ])
