"""
债券定价计算 — YTM→价格 与 价格→YTM 双向计算
"""
import dash
from dash import html, dcc, callback, Input, Output, State
import dash_bootstrap_components as dbc
from dash.exceptions import PreventUpdate
import pandas as pd
import numpy as np

from src.bond_calculations import (
    price_from_ytm, calculate_ytm, macaulay_duration,
    modified_duration, convexity, dv01, price_change_approx, bond_summary,
)
from src.visualization import price_yield_curve, duration_convexity_chart
from components import df_from_store

dash.register_page(__name__, path="/pricing")


def metric_card(title, value):
    return dbc.Card(dbc.CardBody([
        html.Small(title, className="text-muted d-block", style={"fontSize": "0.8rem"}),
        html.Strong(value, style={"fontSize": "1.1rem"}),
    ]), className="shadow-sm text-center mb-2")


def _get_bond(bond_json, name):
    """从 JSON 恢复债券数据并查找"""
    if bond_json is None or not name:
        return None
    bonds = df_from_store(bond_json)
    match = bonds[bonds["债券名称"] == name]
    if match.empty:
        return None
    return match.iloc[0]


# ── 布局 ──
layout = html.Div([
    html.H1("💰 债券定价计算"),
    dbc.Tabs([
        # ═══ Tab 1: YTM → 价格 ═══
        dbc.Tab(label="YTM → 价格", tab_id="tab1", children=html.Div([
            html.H5("📌 快捷选择债券", className="mt-3"),
            dcc.Dropdown(id="p1-bond-dropdown", placeholder="选择一只具体债券"),
            html.Div(id="p1-bond-info", className="mb-2"),
            dcc.Loading(html.Div(id="p1-results"), type="circle"),
            dcc.Graph(id="p1-price-chart", config={"displayModeBar": False}),
            dcc.Graph(id="p1-dur-chart", config={"displayModeBar": False}),
            html.Hr(),
            html.H5("✏️ 手动输入"),
            dbc.Row([
                dbc.Col([dbc.Label("面值"), dbc.Input(id="p1-face", type="number", value=100, min=10, max=1000, step=10)]),
                dbc.Col([dbc.Label("票面利率 (%)"), dbc.Input(id="p1-coupon", type="number", value=3.0, min=0, max=20, step=0.1)]),
                dbc.Col([dbc.Label("YTM (%)"), dbc.Input(id="p1-ytm", type="number", value=2.8, min=0.01, max=50, step=0.05)]),
            ], className="mb-2"),
            dbc.Row([
                dbc.Col([dbc.Label("剩余期限 (年)"), dbc.Input(id="p1-maturity", type="number", value=10, min=0.1, max=50, step=0.5)]),
                dbc.Col([dbc.Label("年付息频率"), dcc.Dropdown(id="p1-freq", options=[1, 2, 4], value=2, clearable=False)]),
                dbc.Col([dbc.Button("计算", id="p1-calc-btn", color="primary", n_clicks=0, className="mt-4")]),
            ]),
        ], className="p-3")),

        # ═══ Tab 2: 价格 → YTM ═══
        dbc.Tab(label="价格 → YTM", tab_id="tab2", children=html.Div([
            html.H5("📌 快捷选择债券", className="mt-3"),
            dcc.Dropdown(id="p2-bond-dropdown", placeholder="选择一只具体债券"),
            html.Div(id="p2-bond-info", className="mb-2"),
            dcc.Loading(html.Div(id="p2-results"), type="circle"),
            html.Hr(),
            html.H5("✏️ 手动输入"),
            dbc.Row([
                dbc.Col([dbc.Label("面值"), dbc.Input(id="p2-face", type="number", value=100, min=10, max=1000, step=10)]),
                dbc.Col([dbc.Label("票面利率 (%)"), dbc.Input(id="p2-coupon", type="number", value=3.0, min=0, max=20, step=0.1)]),
                dbc.Col([dbc.Label("当前净价"), dbc.Input(id="p2-price", type="number", value=102.5, min=1, max=200, step=0.5)]),
            ], className="mb-2"),
            dbc.Row([
                dbc.Col([dbc.Label("剩余期限 (年)"), dbc.Input(id="p2-maturity", type="number", value=10, min=0.1, max=50, step=0.5)]),
                dbc.Col([dbc.Label("年付息频率"), dcc.Dropdown(id="p2-freq", options=[1, 2, 4], value=2, clearable=False)]),
                dbc.Col([dbc.Button("计算YTM", id="p2-calc-btn", color="primary", n_clicks=0, className="mt-4")]),
            ]),
        ], className="p-3")),
    ]),
])


# ══════════════════════════════════════════════════════════
# 回调用 — p1: YTM → 价格
# ══════════════════════════════════════════════════════════

# 1. 填充债券下拉选项 + 预选第一只
@callback(
    Output("p1-bond-dropdown", "options"),
    Output("p1-bond-dropdown", "value"),
    Input("shared-bond-store", "data"),
    Input("url", "pathname"),
)
def _p1_populate(store, _pathname):
    if store is None:
        return [], None
    bonds = df_from_store(store)
    names = bonds["债券名称"].tolist()
    return [{"label": n, "value": n} for n in names], names[0]


# 2. 债券选择 → 自动填入字段 + 计算结果
@callback(
    Output("p1-bond-info", "children"),
    Output("p1-face", "value"),
    Output("p1-coupon", "value"),
    Output("p1-ytm", "value"),
    Output("p1-maturity", "value"),
    Output("p1-freq", "value"),
    Output("p1-results", "children"),
    Output("p1-price-chart", "figure"),
    Output("p1-dur-chart", "figure"),
    Input("p1-bond-dropdown", "value"),
    State("shared-bond-store", "data"),
)
def _p1_on_bond_select(name, bond_json):
    if not name or bond_json is None:
        raise PreventUpdate
    bond = _get_bond(bond_json, name)
    if bond is None:
        raise PreventUpdate

    face = 100.0
    coupon_pct = float(bond["票面利率"])
    ytm_pct = float(bond["到期收益率"])
    maturity = float(bond["剩余期限"])
    freq = int(bond["付息频率"])

    ytm = ytm_pct / 100
    coupon = coupon_pct / 100

    info = bond_info_row(bond)
    results = all_risk_metrics(ytm, face, coupon, maturity, freq)
    price_fig = price_yield_curve(face, coupon, maturity, freq)
    dur_fig = duration_convexity_chart(face, coupon, maturity, freq)
    return info, face, coupon_pct, ytm_pct, maturity, freq, results, price_fig, dur_fig


# 3. 手动计算按钮
@callback(
    Output("p1-results", "children", allow_duplicate=True),
    Output("p1-price-chart", "figure", allow_duplicate=True),
    Output("p1-dur-chart", "figure", allow_duplicate=True),
    Input("p1-calc-btn", "n_clicks"),
    State("p1-face", "value"),
    State("p1-coupon", "value"),
    State("p1-ytm", "value"),
    State("p1-maturity", "value"),
    State("p1-freq", "value"),
    prevent_initial_call=True,
)
def _p1_manual(n, face, coupon, ytm, maturity, freq):
    face = float(face or 100)
    coupon = float(coupon or 3) / 100
    ytm = float(ytm or 2.8) / 100
    maturity = float(maturity or 10)
    freq = int(freq or 2)
    return (
        all_risk_metrics(ytm, face, coupon, maturity, freq),
        price_yield_curve(face, coupon, maturity, freq),
        duration_convexity_chart(face, coupon, maturity, freq),
    )


# ══════════════════════════════════════════════════════════
# 回调用 — p2: 价格 → YTM
# ══════════════════════════════════════════════════════════

# 1. 填充债券下拉选项 + 预选第一只
@callback(
    Output("p2-bond-dropdown", "options"),
    Output("p2-bond-dropdown", "value"),
    Input("shared-bond-store", "data"),
    Input("url", "pathname"),
)
def _p2_populate(store, _pathname):
    if store is None:
        return [], None
    bonds = df_from_store(store)
    names = bonds["债券名称"].tolist()
    return [{"label": n, "value": n} for n in names], names[0]


# 2. 债券选择 → 自动填入字段 + 计算 YTM
@callback(
    Output("p2-bond-info", "children"),
    Output("p2-face", "value"),
    Output("p2-coupon", "value"),
    Output("p2-price", "value"),
    Output("p2-maturity", "value"),
    Output("p2-freq", "value"),
    Output("p2-results", "children"),
    Input("p2-bond-dropdown", "value"),
    State("shared-bond-store", "data"),
)
def _p2_on_bond_select(name, bond_json):
    if not name or bond_json is None:
        raise PreventUpdate
    bond = _get_bond(bond_json, name)
    if bond is None:
        raise PreventUpdate

    face = 100.0
    coupon_pct = float(bond["票面利率"])
    price = float(bond.get("净价", 100))
    maturity = float(bond["剩余期限"])
    freq = int(bond["付息频率"])

    info = bond_info_row(bond)

    # 计算 YTM + 风险指标
    coupon = coupon_pct / 100
    ytm = calculate_ytm(price, face, coupon, maturity, freq)
    if np.isnan(ytm):
        results = dbc.Alert("YTM 计算不收敛", color="danger")
    else:
        results = all_risk_metrics(ytm, face, coupon, maturity, freq)
        # 额外显示 YTM
        results = html.Div([
            dbc.Row([dbc.Col(metric_card("到期收益率 (YTM)", f"{ytm*100:.4f}%"), width=12)]),
            results,
        ])

    return info, face, coupon_pct, price, maturity, freq, results


# 3. 手动计算 YTM 按钮
@callback(
    Output("p2-results", "children", allow_duplicate=True),
    Input("p2-calc-btn", "n_clicks"),
    State("p2-face", "value"),
    State("p2-coupon", "value"),
    State("p2-price", "value"),
    State("p2-maturity", "value"),
    State("p2-freq", "value"),
    prevent_initial_call=True,
)
def _p2_manual(n, face, coupon_pct, price, maturity, freq):
    face = float(face or 100)
    coupon = float(coupon_pct or 3) / 100
    price = float(price or 100)
    maturity = float(maturity or 10)
    freq = int(freq or 2)

    ytm = calculate_ytm(price, face, coupon, maturity, freq)
    if np.isnan(ytm):
        return dbc.Alert("YTM 计算不收敛，请检查输入", color="danger")

    results = all_risk_metrics(ytm, face, coupon, maturity, freq)
    ytm_badge = dbc.Row([dbc.Col(metric_card("到期收益率 (YTM)", f"{ytm*100:.4f}%"), width=12)])

    # 收益率变动敏感度表
    delta_opts = [-1.0, -0.5, -0.25, -0.1, 0.1, 0.25, 0.5, 1.0]
    sens_rows = []
    for d in delta_opts:
        chg = price_change_approx(ytm, d / 100, face, coupon, maturity, freq)
        sens_rows.append(html.Tr([
            html.Td(f"{d}"),
            html.Td(f"{chg['duration_pct']:.4f}"),
            html.Td(f"{chg['approx_total_pct']:.4f}"),
            html.Td(f"{chg['exact_change_pct']:.4f}"),
        ]))

    sens_tbl = html.Div([
        html.H5("收益率变动敏感度", className="mt-3"),
        dbc.Table(
            [html.Thead(html.Tr([
                html.Th("Δy (bp)"),
                html.Th("久期近似 (%)"),
                html.Th("+凸性修正 (%)"),
                html.Th("精确变化 (%)"),
            ])),
             html.Tbody(sens_rows)],
            bordered=True, hover=True, size="sm",
        ),
    ])

    return html.Div([ytm_badge, results, sens_tbl])


def bond_info_row(bond):
    return dbc.Row([
        dbc.Col(metric_card("债券代码", bond["债券代码"]), width=3),
        dbc.Col(metric_card("类型", bond["债券类型"]), width=3),
        dbc.Col(metric_card("评级", bond["评级"]), width=3),
        dbc.Col(metric_card("YTM", f'{bond["到期收益率"]:.2f}%'), width=3),
    ])


def all_risk_metrics(ytm, face, coupon, maturity, freq):
    price = price_from_ytm(ytm, face, coupon, maturity, freq)
    mac_d = macaulay_duration(ytm, face, coupon, maturity, freq)
    mod_d = modified_duration(ytm, face, coupon, maturity, freq)
    conv = convexity(ytm, face, coupon, maturity, freq)
    d01 = dv01(ytm, face, coupon, maturity, freq)
    return dbc.Row([
        dbc.Col(metric_card("净价", f"{price:.4f}"), width=2),
        dbc.Col(metric_card("麦考利久期", f"{mac_d:.4f} 年"), width=2),
        dbc.Col(metric_card("修正久期", f"{mod_d:.4f}"), width=2),
        dbc.Col(metric_card("凸性", f"{conv:.4f}"), width=2),
        dbc.Col(metric_card("DV01", f"{d01:.4f}"), width=2),
    ])
