"""
首页看板 — 收益率曲线概览 + 宏观经济速览
"""
import dash
from dash import html, dcc, callback, Input, Output
import dash_bootstrap_components as dbc

from src.data_fetcher import fetch_macro_data
from src.yield_curve import curve_shape, term_spread
from src.visualization import yield_curve_chart
from components import df_from_store, metric_card

dash.register_page(__name__, path="/")

layout = html.Div([
    html.H1("债券市场首页看板", className="mb-4"),
    dcc.Loading(id="dash-loading", children=[
        html.Div(id="dash-content"),
    ], type="circle"),
])


def _shape_color(shape: str) -> str:
    if "倒挂" in shape:
        return "#dc3545"
    if "正常" in shape:
        return "#198754"
    return "#ffc107"


def _spread_color(val: float) -> str:
    return "#198754" if val > 0 else "#dc3545" if val < 0 else "#6c757d"


def _indicator_card(name: str, value: float, prev: float, unit: str, vmin: float, vmax: float) -> dbc.Card:
    """Bloomberg 风格紧凑指标卡片"""
    pct = (value - vmin) / (vmax - vmin) if vmax != vmin else 0.5
    pct = max(0, min(1, pct))
    delta = value - prev
    delta_str = f"{'+' if delta >= 0 else ''}{delta:.2f}{unit}"

    # 位置色：极端区红、边界区黄、中间区绿
    bar_color = "#198754"
    if pct < 0.15 or pct > 0.85:
        bar_color = "#dc3545"
    elif pct < 0.25 or pct > 0.75:
        bar_color = "#ffc107"

    return dbc.Card(dbc.CardBody([
        html.Div([
            html.Span(name, className="fw-bold", style={"fontSize": "0.85rem"}),
            html.Span(
                f"{value:.1f}{unit}",
                style={"float": "right", "fontSize": "1.4rem", "fontWeight": 700, "lineHeight": 1.2},
            ),
        ], style={"marginBottom": "2px"}),
        html.Div([
            html.Span(delta_str, style={"color": "#198754" if delta >= 0 else "#dc3545", "fontSize": "0.8rem"}),
            html.Span(" vs 上期", style={"color": "#999", "fontSize": "0.7rem", "marginLeft": "0.3rem"}),
        ]),
        html.Div(
            style={"height": "3px", "width": "100%", "background": "#f0f0f0", "borderRadius": "2px", "marginTop": "8px", "overflow": "hidden"},
            children=[html.Div(style={"height": "100%", "width": f"{pct*100:.1f}%", "background": bar_color, "borderRadius": "2px"})],
        ),
        html.Div([
            html.Span(f"{vmin:.0f}{unit}", style={"fontSize": "0.65rem", "color": "#bbb"}),
            html.Span(f"{vmax:.0f}{unit}", style={"fontSize": "0.65rem", "color": "#bbb", "float": "right"}),
        ], style={"marginTop": "1px"}),
    ]), className="shadow-sm h-100")


def _macro_detail_table(macro_df) -> dbc.Table:
    d_c = lambda v: "#198754" if v >= 0 else "#dc3545"
    return dbc.Table(
        [html.Thead(html.Tr([
            html.Th("指标"), html.Th("最新值"), html.Th("上期值"), html.Th("变化"), html.Th("单位"),
        ])),
         html.Tbody([
            html.Tr([
                html.Td(r["指标"]),
                html.Td(f'{r["最新值"]:.2f}'),
                html.Td(f'{r["上期值"]:.2f}'),
                html.Td(html.Span(f'{r["最新值"] - r["上期值"]:+.2f}', style={"color": d_c(r["最新值"] - r["上期值"]), "fontWeight": 600})),
                html.Td(r["单位"]),
            ])
            for _, r in macro_df.iterrows()
        ])],
        bordered=True, hover=True, size="sm",
    )




@callback(
    Output("dash-content", "children"),
    Input("shared-curve-store", "data"),
    Input("refresh-trigger", "data"),
)
def _render_dashboard(curve_json, _refresh):
    if curve_json is None:
        return html.Div("加载中...", className="text-center text-muted py-5")

    curve_df = df_from_store(curve_json)
    macro_df = fetch_macro_data()

    tenors = curve_df["期限"].tolist()
    gov_col = curve_df.columns[2]
    gov_rates = curve_df[gov_col].tolist()
    rate_dict = dict(zip(tenors, gov_rates))

    # ── 曲线形态 & 利差 ──
    shape = "—"
    spread_10_2 = 0.0
    spread_30_10 = 0.0
    if len(gov_rates) >= 3:
        shape = curve_shape(gov_rates[0], gov_rates[len(gov_rates)//2], gov_rates[-1])
        spread_10_2 = term_spread(rate_dict, "10Y", "2Y")
        spread_30_10 = term_spread(rate_dict, "30Y", "10Y")

    # ═══════════════════════════════════════
    # 1. KPI 概览行
    # ═══════════════════════════════════════
    kpi_row = dbc.Row([
        dbc.Col(metric_card("曲线形态", shape, _shape_color(shape)), width=3),
        dbc.Col(metric_card("10Y-2Y 利差", f"{spread_10_2:.2f}%", _spread_color(spread_10_2)), width=3),
        dbc.Col(metric_card("30Y-10Y 利差", f"{spread_30_10:.2f}%", _spread_color(spread_30_10)), width=3),
        dbc.Col(metric_card("数据期限", f"{len(tenors)} 个", "#0d6efd"), width=3),
    ], className="mb-4")

    # ═══════════════════════════════════════
    # 2. 曲线图 + 关键利率侧边栏
    # ═══════════════════════════════════════
    chart_fig = yield_curve_chart(
        curve_df,
        title=f"国债收益率曲线 — {shape}" if shape != "—" else "国债收益率曲线",
        fill_under=True,
        annotate_tenors=["2Y", "10Y", "30Y"],
    )

    key_tenors = ["1Y", "2Y", "3Y", "5Y", "10Y", "30Y"]
    rate_cards = []
    for t in key_tenors:
        if t in rate_dict:
            rate_cards.append(
                dbc.Col(metric_card(t, f"{rate_dict[t]:.2f}%", "#0d6efd"), width=6)
            )

    main_row = dbc.Row([
        dbc.Col([
            dcc.Graph(figure=chart_fig, config={"displayModeBar": False}),
        ], className="col-8"),
        dbc.Col([
            html.H5("关键期限利率", className="mb-3"),
            dbc.Row(rate_cards, className="g-1"),
            html.Hr(),
            html.H6("曲线形态", className="mt-3"),
            dbc.Alert(f"**{shape}**", color="info", className="py-2"),
            html.Small(
                "10Y-2Y 利差反映市场对经济前景的预期："
                "利差扩大=预期乐观，利差收窄或倒挂=预期悲观",
                className="text-muted d-block mt-2",
            ),
        ], className="col-4"),
    ], className="mb-4")

    # ═══════════════════════════════════════
    # 3. 宏观经济指标（紧凑卡片）
    # ═══════════════════════════════════════
    indicator_configs = [
        ("CPI", -2, 8),
        ("PPI", -10, 10),
        ("PMI", 30, 60),
        ("M2同比", 0, 20),
        ("社融存量同比", 0, 20),
        ("GDP当季同比", -5, 15),
    ]

    macro_cards = []
    for col_nm, vmin, vmax in indicator_configs:
        row = macro_df[macro_df["指标"] == col_nm]
        if not row.empty:
            r = row.iloc[0]
            macro_cards.append(dbc.Col(
                _indicator_card(
                    col_nm, r["最新值"], r["上期值"],
                    r["单位"], vmin, vmax,
                ),
                width=4, className="mb-3",
            ))

    macro_section = html.Div([
        html.H4("宏观经济指标", className="mb-3"),
        dbc.Row(macro_cards),
        html.Details([
            html.Summary("查看详细数值", className="fw-bold"),
            html.Div(_macro_detail_table(macro_df), className="mt-2"),
        ], className="mt-2"),
    ])

    return html.Div([kpi_row, main_row, macro_section])
