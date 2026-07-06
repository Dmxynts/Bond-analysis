"""
债券市场比较 — 行情浏览、筛选与多券对比
"""
import dash
from dash import html, dcc, callback, Input, Output, State, dash_table
from dash.dash_table.Format import Format, Scheme
import dash_bootstrap_components as dbc
import plotly.graph_objects as go
import pandas as pd

from components import df_from_store

dash.register_page(__name__, path="/bond-compare")

_TYPE_COLORS = {
    "国债": "#1f77b4",
    "国开债": "#ff7f0e",
    "农发债": "#2ca02c",
    "进出口债": "#d62728",
    "同业存单": "#9467bd",
    "二级资本债": "#8c564b",
    "永续债": "#e377c2",
    "地方债": "#7f7f7f",
    "其他": "#bcbd22",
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

layout = html.Div([
    html.H1("债券市场比较", className="mb-4"),
    dcc.Store(id="bc-selected-ids"),

    # ── Filter row ──
    dbc.Card(dbc.CardBody([
        dbc.Row([
            dbc.Col([
                dbc.Label("债券类型", className="fw-bold small"),
                dcc.Dropdown(
                    id="bc-type-filter",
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
                    id="bc-yield-range", min=0, max=5, step=0.1,
                    value=[0, 5],
                    marks={i: str(i) for i in range(0, 6)},
                    tooltip={"placement": "bottom", "always_visible": False},
                ),
            ], width=4),
            dbc.Col([
                dbc.Label("净价范围", className="fw-bold small"),
                dcc.Dropdown(
                    id="bc-price-filter",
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
                dbc.Input(id="bc-search", placeholder="输入债券简称...",
                          type="text", debounce=True),
            ], width=3),
        ]),
    ]), className="shadow-sm mb-3"),

    # ── Result bar ──
    html.Div(id="bc-result-bar", className="mb-2 d-flex justify-content-between align-items-center"),

    # ── DataTable ──
    dcc.Loading(id="bc-table-loading", type="circle", children=[
        dash_table.DataTable(
            id="bc-bond-table",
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
            row_selectable="multi",
            selected_rows=[],
            page_action="native",
            editable=False,
        ),
    ]),

    html.Hr(className="my-4"),

    # ── Comparison area ──
    html.Div(id="bc-selection-header"),
    dcc.Loading(id="bc-compare-loading", type="circle", children=[
        html.Div(id="bc-compare-area"),
    ]),
])


# ── 回调: 筛选 + 填充表格 ──

@callback(
    Output("bc-bond-table", "data"),
    Output("bc-bond-table", "selected_rows"),
    Output("bc-result-bar", "children"),
    Input("shared-bond-spot-store", "data"),
    Input("bc-type-filter", "value"),
    Input("bc-yield-range", "value"),
    Input("bc-price-filter", "value"),
    Input("bc-search", "value"),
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

    result_bar = html.Div([
        html.Span(
            f"共 {len(filtered)} 只债券（筛选自 {len(df)} 只）",
            className="text-muted small",
        ),
    ])

    return filtered[display_cols].to_dict("records"), [], result_bar


# ── 回调: 追踪选择 ──

@callback(
    Output("bc-selected-ids", "data"),
    Input("bc-bond-table", "derived_virtual_selected_rows"),
    State("bc-bond-table", "derived_virtual_data"),
)
def _track_selection(selected_rows, virtual_data):
    if not selected_rows or not virtual_data:
        return []
    bonds = []
    for idx in selected_rows:
        if idx < len(virtual_data):
            bonds.append(virtual_data[idx])
    return bonds[:8]


# ── 回调: 渲染比较区域 ──

@callback(
    Output("bc-selection-header", "children"),
    Output("bc-compare-area", "children"),
    Input("bc-selected-ids", "data"),
)
def _render_comparison(selected_bonds):
    if not selected_bonds or len(selected_bonds) == 0:
        return (
            html.Div(),
            html.Div(
                html.Span(
                    "请在上方表格中选择需要比较的债券（最多 8 只）",
                    className="text-muted",
                ),
                className="text-center py-4",
            ),
        )

    n = len(selected_bonds)
    header = html.H5(f"已选中 {n} 只债券进行对比", className="mb-3")

    ncols = min(n, 4)
    cards = [_bond_compare_card(b) for b in selected_bonds]
    card_rows = []
    for i in range(0, len(cards), ncols):
        chunk = cards[i:i + ncols]
        card_rows.append(dbc.Row(
            [dbc.Col(c, width=12 // ncols) for c in chunk],
            className="mb-2 g-2",
        ))

    yield_chart = _yield_comparison_chart(selected_bonds)
    detail_table = _comparison_detail_table(selected_bonds)

    area = html.Div([
        html.Div(card_rows),
        html.H5("收益率对比", className="mb-2 mt-3"),
        dcc.Graph(figure=yield_chart, config={"displayModeBar": False}),
        html.Details([
            html.Summary("查看详细对比表格", className="fw-bold mt-2"),
            html.Div(detail_table, className="mt-2"),
        ]),
    ])

    return header, area


# ── 辅助函数 ──

def _bond_compare_card(bond: dict) -> dbc.Card:
    btype = bond.get("债券类型", "其他")
    color = _TYPE_COLORS.get(btype, "#bcbd22")
    chg = bond.get("涨跌", 0) or 0
    chg_color = "#198754" if chg >= 0 else "#dc3545"
    chg_sign = "+" if chg >= 0 else ""

    return dbc.Card(dbc.CardBody([
        html.Div([
            html.Strong(bond.get("债券简称", ""),
                        style={"fontSize": "0.95rem"}),
            html.Span(f" {btype}",
                      style={"fontSize": "0.7rem", "color": color,
                             "fontWeight": 600, "marginLeft": "4px"}),
        ]),
        html.Hr(style={"margin": "6px 0"}),
        html.Div([
            html.Span("收益率 ", className="text-muted", style={"fontSize": "0.7rem"}),
            html.Strong(f'{bond.get("最新收益率", 0):.2f}%',
                        style={"fontSize": "1.3rem", "color": "#0d6efd"}),
        ]),
        html.Div([
            html.Span("净价 ", className="text-muted", style={"fontSize": "0.7rem"}),
            html.Span(f'{bond.get("成交净价", 0):.2f}',
                      style={"fontSize": "1.0rem"}),
        ]),
        html.Div([
            html.Span("涨跌 ", className="text-muted", style={"fontSize": "0.7rem"}),
            html.Span(f'{chg_sign}{chg:.2f}',
                      style={"color": chg_color, "fontWeight": 600}),
        ]),
        html.Div([
            html.Span("加权收益率 ", className="text-muted", style={"fontSize": "0.7rem"}),
            html.Span(f'{bond.get("加权收益率", 0):.2f}%',
                      style={"fontSize": "0.9rem"}),
        ]),
    ]), className="shadow-sm h-100",
        style={"borderTop": f"3px solid {color}"})


def _yield_comparison_chart(bonds: list) -> go.Figure:
    df = pd.DataFrame(bonds)
    if df.empty:
        return go.Figure()
    df["color"] = df["债券类型"].map(_TYPE_COLORS).fillna("#bcbd22")
    df = df.sort_values("最新收益率", ascending=True)

    fig = go.Figure()
    fig.add_trace(go.Bar(
        x=df["最新收益率"],
        y=df["债券简称"],
        orientation="h",
        marker_color=df["color"],
        text=df["最新收益率"].round(2).astype(str) + "%",
        textposition="outside",
        hovertemplate="%{y}<br>收益率: %{x:.2f}%<br>类型: %{customdata}<extra></extra>",
        customdata=df["债券类型"],
    ))

    mean_y = df["最新收益率"].mean()
    fig.update_layout(
        title=dict(text="选中债券收益率对比", x=0.5, font=dict(size=14)),
        xaxis=dict(title="收益率 (%)", tickformat=".1f"),
        yaxis=dict(title="", automargin=True),
        template="plotly_white",
        hovermode="y unified",
        margin=dict(l=10, r=40, t=50, b=10),
        height=max(250, len(df) * 40 + 80),
    )
    fig.add_vline(x=mean_y, line_dash="dash", line_color="#6c757d",
                  annotation_text=f"均值 {mean_y:.2f}%",
                  annotation_font=dict(size=10))
    return fig


def _comparison_detail_table(bonds: list) -> dbc.Table:
    if not bonds:
        return html.Div()
    rows = []
    for b in bonds:
        chg = b.get("涨跌", 0) or 0
        chg_color = "#198754" if chg >= 0 else "#dc3545"
        chg_sign = "+" if chg >= 0 else ""
        rows.append(html.Tr([
            html.Td(b.get("债券简称", ""), className="fw-bold"),
            html.Td(b.get("债券类型", "")),
            html.Td(f'{b.get("最新收益率", 0):.2f}%'),
            html.Td(f'{b.get("成交净价", 0):.2f}'),
            html.Td(html.Span(f'{chg_sign}{chg:.2f}',
                              style={"color": chg_color})),
            html.Td(f'{b.get("加权收益率", 0):.2f}%'),
        ]))

    return dbc.Table(
        [html.Thead(html.Tr([
            html.Th("债券简称"), html.Th("类型"),
            html.Th("收益率"), html.Th("净价"),
            html.Th("涨跌"), html.Th("加权收益率"),
        ])),
         html.Tbody(rows)],
        bordered=True, hover=True, size="sm",
    )
