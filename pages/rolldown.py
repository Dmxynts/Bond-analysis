"""
骑乘收益模拟 — 沿收益率曲线下滑策略
"""
import dash
from dash import html, dcc, callback, Input, Output, State
import dash_bootstrap_components as dbc
import pandas as pd
import numpy as np

from src.visualization import yield_curve_chart
from src.yield_curve import simulate_roll_down
from components import df_from_store

dash.register_page(__name__, path="/rolldown")

layout = html.Div([
    html.H1("📉 骑乘收益模拟"),
    html.P(
        "骑乘策略：买入剩余期限较长的债券，持有一段时间后卖出。"
        "随着剩余期限缩短，收益率沿曲线下行（正常形态），获得资本利得。",
    ),
    dcc.Store(id="rd-curve"),
    dcc.Store(id="rd-results"),
    dcc.Loading(id="rd-loading", children=[
        html.Div(id="rd-content"),
    ], type="circle"),
    # 控件放在内容区外，回调更新内容
    dbc.Spinner(html.Div(id="rd-chart-area")),
    dbc.Row([
        dbc.Col([
            dbc.Label("债券剩余期限"),
            dcc.Dropdown(
                id="rd-tenor",
                options=[{"label": f"{y}Y", "value": y} for y in [1, 2, 3, 5, 7, 10, 15, 20, 30]],
                value=10, clearable=False,
            ),
        ], width=4),
        dbc.Col([
            dbc.Label("持有期 (年)"),
            dcc.Slider(id="rd-horizon", min=0.5, max=5.0, step=0.5, value=1.0,
                       marks={i: f"{i}Y" for i in [0.5, 1, 2, 3, 4, 5]}),
        ], width=4),
        dbc.Col([
            dbc.Label("票面利率 (%)"),
            dbc.Input(id="rd-coupon", type="number", value=2.5, min=0, max=10, step=0.1),
        ], width=2),
        dbc.Col([
            dbc.Label("付息频率"),
            dcc.Dropdown(id="rd-freq", options=[1, 2, 4], value=2, clearable=False),
        ], width=2),
    ], className="mb-3"),
    dbc.Button("模拟骑乘收益", id="rd-btn", color="primary", n_clicks=0),
    html.Div(id="rd-output", className="mt-3"),
])


@callback(
    Output("rd-curve", "data"),
    Input("shared-curve-store", "data"),
)
def _load_rd_curve(data):
    return data


@callback(
    Output("rd-chart-area", "children"),
    Input("rd-curve", "data"),
)
def _show_curve(curve_json):
    if curve_json is None:
        return None
    curve_df = df_from_store(curve_json)
    return dcc.Graph(figure=yield_curve_chart(curve_df), config={"displayModeBar": False})


@callback(
    Output("rd-output", "children"),
    Input("rd-btn", "n_clicks"),
    State("rd-curve", "data"),
    State("rd-tenor", "value"),
    State("rd-horizon", "value"),
    State("rd-coupon", "value"),
    State("rd-freq", "value"),
    prevent_initial_call=True,
)
def _run_rolldown(n_clicks, curve_json, target_tenor, horizon, coupon_rate, freq):
    if curve_json is None:
        return dbc.Alert("数据未加载", color="warning")
    curve_df = df_from_store(curve_json)

    tenors_num = [1/12, 2/12, 0.25, 0.5, 0.75, 1, 2, 3, 5, 7, 10, 15, 20, 30]
    gov_col = curve_df.columns[2]
    valid = curve_df["期限"].tolist()
    gov_vals = curve_df[gov_col].tolist()

    tenors_for_interp = tenors_num[:len(valid)]
    rates_for_interp = [v / 100 for v in gov_vals]

    result = simulate_roll_down(
        tenors_for_interp, rates_for_interp,
        float(target_tenor), horizon,
        coupon_rate=coupon_rate / 100 if coupon_rate else 0.025,
        freq=int(freq) if freq else 2,
    )

    # 主结果
    main_row = dbc.Row([
        dbc.Col(metric_card("当前 YTM", f"{result['ytm_current_pct']:.4f}%"), width=2),
        dbc.Col(metric_card("骑乘后 YTM", f"{result['ytm_future_pct']:.4f}%"), width=2),
        dbc.Col(metric_card("当前价格", f"{result['price_now']:.4f}"), width=2),
        dbc.Col(metric_card("未来价格", f"{result['price_future']:.4f}"), width=2),
        dbc.Col(metric_card("利息收入", f"{result['coupon_income']:.4f}"), width=2),
        dbc.Col(metric_card("年化回报", f"{result['annualized_pct']:.4f}%"), width=2),
    ])

    # 不同持有期对比
    rows = []
    for h in [0.5, 1.0, 1.5, 2.0, 3.0]:
        r = simulate_roll_down(
            tenors_for_interp, rates_for_interp,
            float(target_tenor), h,
            coupon_rate=coupon_rate / 100 if coupon_rate else 0.025,
            freq=int(freq) if freq else 2,
        )
        rows.append(html.Tr([
            html.Td(f"{h}"),
            html.Td(f"{r['ytm_current_pct']:.4f}"),
            html.Td(f"{r['ytm_future_pct']:.4f}"),
            html.Td(f"{r['total_return_pct']:.4f}"),
            html.Td(f"{r['annualized_pct']:.4f}"),
        ]))

    tbl = html.Div([
        html.H5("不同持有期对比", className="mt-3"),
        dbc.Table(
            [html.Thead(html.Tr([
                html.Th("持有期 (年)"),
                html.Th("当前YTM (%)"),
                html.Th("骑乘后YTM (%)"),
                html.Th("总回报 (%)"),
                html.Th("年化回报 (%)"),
            ])),
             html.Tbody(rows)],
            bordered=True, hover=True, size="sm",
        ),
    ])

    return html.Div([main_row, tbl])


def metric_card(title, value):
    return dbc.Card(
        dbc.CardBody([
            html.Small(title, className="text-muted d-block", style={"fontSize": "0.8rem"}),
            html.Strong(value, style={"fontSize": "1.1rem"}),
        ]),
        className="shadow-sm text-center mb-2",
    )
