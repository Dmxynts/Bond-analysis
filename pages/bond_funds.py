"""
债券基金分析 — 债基排行浏览、筛选与详情
"""
import dash
from dash import html, dcc, callback, Input, Output, State, dash_table
from dash.dash_table.Format import Format, Scheme
import dash_bootstrap_components as dbc
import plotly.graph_objects as go
import pandas as pd

from src.data_fetcher import fetch_bond_fund_rank, fetch_fund_nav_history, fetch_fund_overview
from components import df_from_store

dash.register_page(__name__, path="/bond-funds")

_FUND_TYPE_COLORS = {
    "债券型-长债": "#1f77b4",
    "债券型-中短债": "#2ca02c",
    "债券型-混合一级": "#ff7f0e",
    "债券型-混合二级": "#d62728",
    "债券型-信用债": "#9467bd",
    "债券型-利率债": "#17becf",
    "QDII-纯债": "#8c564b",
    "其他": "#bcbd22",
}

_TABLE_COLUMNS = [
    {"name": "基金代码", "id": "基金代码", "type": "text"},
    {"name": "基金简称", "id": "基金简称", "type": "text"},
    {"name": "基金类型", "id": "基金类型", "type": "text"},
    {"name": "单位净值", "id": "单位净值", "type": "numeric",
     "format": Format(precision=4, scheme=Scheme.fixed)},
    {"name": "日增长率", "id": "日增长率", "type": "numeric",
     "format": Format(precision=2, scheme=Scheme.fixed)},
    {"name": "近1月", "id": "近1月", "type": "numeric",
     "format": Format(precision=2, scheme=Scheme.fixed)},
    {"name": "近3月", "id": "近3月", "type": "numeric",
     "format": Format(precision=2, scheme=Scheme.fixed)},
    {"name": "近1年", "id": "近1年", "type": "numeric",
     "format": Format(precision=2, scheme=Scheme.fixed)},
    {"name": "近3年", "id": "近3年", "type": "numeric",
     "format": Format(precision=2, scheme=Scheme.fixed)},
    {"name": "手续费", "id": "手续费", "type": "text"},
]

layout = html.Div([
    html.H1("债券基金分析", className="mb-4"),
    dcc.Store(id="bf-fund-data"),
    dcc.Store(id="bf-selected-fund"),

    # ── Filter row ──
    dbc.Card(dbc.CardBody([
        dbc.Row([
            dbc.Col([
                dbc.Label("基金类型", className="fw-bold small"),
                dcc.Dropdown(
                    id="bf-type-filter",
                    options=[{"label": t, "value": t} for t in [
                        "债券型-长债", "债券型-中短债", "债券型-混合一级",
                        "债券型-混合二级", "债券型-信用债", "债券型-利率债",
                    ]],
                    multi=True, placeholder="全部类型",
                ),
            ], width=3),
            dbc.Col([
                dbc.Label("近1年收益率", className="fw-bold small"),
                dcc.RangeSlider(
                    id="bf-return-filter", min=-10, max=50, step=2,
                    value=[-10, 50],
                    marks={v: str(v) for v in range(-10, 51, 10)},
                    tooltip={"placement": "bottom", "always_visible": False},
                ),
            ], width=6),
            dbc.Col([
                dbc.Label("搜索", className="fw-bold small"),
                dbc.Input(id="bf-search", placeholder="输入基金代码或简称...",
                          type="text", debounce=True),
            ], width=3),
        ]),
    ]), className="shadow-sm mb-3"),

    # ── Result bar + DataTable ──
    html.Div(id="bf-result-bar", className="mb-2"),
    dcc.Loading(id="bf-table-loading", type="circle", children=[
        dash_table.DataTable(
            id="bf-fund-table",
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
                {"if": {"column_id": "基金简称"}, "textAlign": "left", "minWidth": "160px"},
                {"if": {"column_id": "基金代码"}, "textAlign": "left"},
                {"if": {"column_id": "基金类型"}, "textAlign": "center"},
                {"if": {"column_id": "手续费"}, "textAlign": "center"},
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
                # 日增长率正负颜色
                {
                    "if": {"column_id": "日增长率", "filter_query": "{日增长率} > 0"},
                    "color": "#198754",
                },
                {
                    "if": {"column_id": "日增长率", "filter_query": "{日增长率} < 0"},
                    "color": "#dc3545",
                },
            ],
            row_selectable="single",
            selected_rows=[],
            page_action="native",
            editable=False,
        ),
    ]),

    html.Hr(className="my-4"),

    # ── Fund detail section ──
    html.Div(id="bf-detail-header"),
    dcc.Loading(id="bf-detail-loading", type="circle", children=[
        html.Div(id="bf-detail-content"),
    ]),
])


# ── 回调: 加载基金数据 ──

@callback(
    Output("bf-fund-data", "data"),
    Input("bf-fund-data", "id"),
    Input("refresh-trigger", "data"),
)
def _load_fund_data(_, _refresh):
    df = fetch_bond_fund_rank()
    return df.to_dict(orient="split")


# ── 回调: 筛选 ──

@callback(
    Output("bf-fund-table", "data"),
    Output("bf-fund-table", "selected_rows"),
    Output("bf-result-bar", "children"),
    Input("bf-fund-data", "data"),
    Input("bf-type-filter", "value"),
    Input("bf-return-filter", "value"),
    Input("bf-search", "value"),
)
def _filter_funds(bond_json, types, return_range, search_text):
    if bond_json is None:
        return [], [], html.Span("加载中...", className="text-muted")

    df = df_from_store(bond_json)
    if df.empty:
        return [], [], html.Span("暂无数据", className="text-muted")

    mask = pd.Series(True, index=df.index)

    if types and len(types) > 0:
        mask &= df["基金类型"].isin(types)
    if return_range:
        lo, hi = return_range
        if "近1年" in df.columns:
            mask &= (df["近1年"] >= lo) & (df["近1年"] <= hi)
    if search_text:
        mask &= (df["基金简称"].str.contains(search_text, case=False, na=False) |
                 df["基金代码"].str.contains(search_text, case=False, na=False))

    filtered = df[mask]
    display_cols = ["基金代码", "基金简称", "基金类型", "单位净值", "日增长率",
                     "近1月", "近3月", "近1年", "近3年", "手续费"]

    result_bar = html.Div([
        html.Span(
            f"共 {len(filtered)} 只基金（筛选自 {len(df)} 只）",
            className="text-muted small",
        ),
    ])

    return filtered[display_cols].to_dict("records"), [], result_bar


# ── 回调: 选中基金 → 渲染详情 ──

@callback(
    Output("bf-detail-header", "children"),
    Output("bf-detail-content", "children"),
    Input("bf-fund-table", "derived_virtual_data"),
    Input("bf-fund-table", "derived_virtual_selected_rows"),
    State("bf-fund-data", "data"),
)
def _show_fund_detail(virtual_data, selected_rows, fund_data_json):
    if not selected_rows or not virtual_data:
        return (
            html.Div(),
            html.Div(
                html.Span("请在上方表格中点击一只基金查看详情",
                          className="text-muted"),
                className="text-center py-4",
            ),
        )

    idx = selected_rows[0]
    if idx >= len(virtual_data):
        return html.Div(), html.Div()
    fund = virtual_data[idx]

    name = fund.get("基金简称", "")
    code = fund.get("基金代码", "")
    ftype = fund.get("基金类型", "其他")

    header = html.H4(f"{name}（{code}）", className="mb-3")

    # 历史净值 + 风险指标
    nav_df = fetch_fund_nav_history(code)
    nav_fig = _nav_trend_chart(nav_df, name)
    risk_metrics = _compute_risk_metrics(nav_df)

    # 基金概况
    overview = fetch_fund_overview(code)

    # 同类排名（基于全量数据）
    full_df = df_from_store(fund_data_json) if fund_data_json else pd.DataFrame()
    rankings = _compute_rankings(fund, full_df)

    # 信息卡片（含基本信息、净值、费率、概况、风险指标）
    info_row = _fund_info_row(fund, overview, risk_metrics)

    # 排名卡片
    ranking_row = _rankings_row(rankings)

    # 阶段收益对比图（含同类均值基准）
    return_fig = _return_comparison_chart(fund, fund_data_json)

    content = html.Div([
        dbc.Row([
            dbc.Col([
                dcc.Graph(figure=nav_fig, config={"displayModeBar": False}),
                ranking_row,
                dcc.Graph(figure=return_fig, config={"displayModeBar": False}),
            ], width=8),
            dbc.Col(info_row, width=4),
        ], className="mb-3"),
    ])

    return header, content


# ── 辅助函数 ──

def _nav_trend_chart(nav_df: pd.DataFrame, name: str) -> go.Figure:
    """净值走势图（含日增长率柱状图）"""
    fig = go.Figure()

    if nav_df.empty:
        fig.add_annotation(text="暂无净值数据", x=0.5, y=0.5, showarrow=False,
                           xref="paper", yref="paper")
        fig.update_layout(template="plotly_white", height=300)
        return fig

    date_col = "净值日期" if "净值日期" in nav_df.columns else nav_df.columns[0]
    nav_col = "单位净值" if "单位净值" in nav_df.columns else nav_df.columns[1]

    nav_df[date_col] = pd.to_datetime(nav_df[date_col])

    fig.add_trace(go.Scatter(
        x=nav_df[date_col], y=nav_df[nav_col],
        mode="lines", name="单位净值",
        line=dict(color="#1f77b4", width=2),
        yaxis="y",
        hovertemplate="%{x|%Y-%m-%d}<br>净值: %{y:.4f}<extra></extra>",
    ))

    if "日增长率" in nav_df.columns:
        colors = ["#198754" if v >= 0 else "#dc3545" for v in nav_df["日增长率"]]
        fig.add_trace(go.Bar(
            x=nav_df[date_col], y=nav_df["日增长率"],
            name="日增长率", marker_color=colors,
            yaxis="y2", opacity=0.4,
            hovertemplate="%{x|%Y-%m-%d}<br>%{y:.2f}%<extra></extra>",
        ))

    fig.update_layout(
        title=dict(text=f"{name} 净值走势", x=0.5, font=dict(size=14)),
        xaxis=dict(title=""),
        yaxis=dict(title="单位净值", tickformat=".3f", domain=[0.05, 1]),
        yaxis2=dict(title="日增长率 (%)", overlaying="y", side="right",
                     tickformat=".1f", showgrid=False, domain=[0.05, 1]),
        template="plotly_white",
        hovermode="x unified",
        legend=dict(orientation="h", y=1.08),
        margin=dict(l=10, r=50, t=40, b=20),
        height=280,
    )
    return fig


def _fund_info_row(fund: dict, overview: dict | None = None,
                   risk_metrics: dict | None = None) -> html.Div:
    """基金信息卡片（含基本信息、净值、费率、概况、风险指标）"""
    ftype = fund.get("基金类型", "—")
    code = fund.get("基金代码", "—")
    nav = fund.get("单位净值", "—")
    acc_nav = fund.get("累计净值", "—")
    fee = fund.get("手续费", "—")

    items = [
        html.H6("基本信息", className="mb-3"),
        _info_item("基金代码", code),
        _info_item("基金类型", ftype),
        html.Hr(),
        html.H6("净值", className="mb-3"),
        _info_item("单位净值", f"{nav:.4f}" if isinstance(nav, (int, float)) else nav),
        _info_item("累计净值", f"{acc_nav:.4f}" if isinstance(acc_nav, (int, float)) else acc_nav),
        html.Hr(),
        html.H6("费率", className="mb-3"),
        _info_item("申购手续费", fee),
    ]

    # 基金概况
    if overview:
        items.append(html.Hr())
        items.append(html.H6("基金概况", className="mb-3"))
        val = overview.get("成立日期")
        if val is not None and str(val).strip():
            items.append(_info_item("成立日期", str(val)[:10]))
        val = overview.get("基金经理")
        if val is not None and str(val).strip():
            items.append(_info_item("基金经理", str(val)))
        val = overview.get("管理人")
        if val is not None and str(val).strip():
            items.append(_info_item("管理人", str(val)))
        for key in ("资产净值", "资产规模(万元)", "净资产规模", "资产规模"):
            val = overview.get(key)
            if val is not None and str(val).strip():
                items.append(_info_item("资产规模", str(val)))
                break

    # 风险指标
    if risk_metrics:
        items.append(html.Hr())
        items.append(html.H6("风险指标", className="mb-3"))
        for label in ("最大回撤", "年化波动率", "Calmar比率"):
            val = risk_metrics.get(label)
            if val and val != "—":
                items.append(_info_item(label, val))

    return html.Div([
        dbc.Card(dbc.CardBody(items), className="shadow-sm"),
    ])


def _info_item(label: str, value: str) -> html.Div:
    return html.Div([
        html.Span(label, className="text-muted", style={"fontSize": "0.75rem"}),
        html.Div(value, className="fw-bold", style={"fontSize": "1.0rem"}),
    ], className="mb-2")


def _return_comparison_chart(fund: dict, fund_data_json=None) -> go.Figure:
    """阶段收益表现 — 水平柱状图 + 同类均值散点标记"""
    periods = ["近1月", "近3月", "近6月", "近1年", "近2年", "近3年", "今年来"]
    vals = []
    labels = []
    for p in periods:
        v = fund.get(p)
        if v is not None and v != "":
            vals.append(float(v))
            labels.append(p)

    if not vals:
        return go.Figure()

    # 同类均值（相同基金类型）
    avg_vals = None
    fund_type = fund.get("基金类型")
    if fund_data_json and fund_type:
        full_df = df_from_store(fund_data_json)
        if not full_df.empty and fund_type in full_df["基金类型"].values:
            type_df = full_df[full_df["基金类型"] == fund_type]
            avg_vals = [type_df[p].mean() for p in labels]

    # 颜色：正绿负红
    bar_colors = ["#198754" if v >= 0 else "#dc3545" for v in vals]
    text_colors = ["#fff" if abs(v) > max(abs(vv) for vv in vals) * 0.15 else
                   ("#198754" if v >= 0 else "#dc3545") for v in vals]

    fig = go.Figure()

    # 基金收益柱状图（文字在柱内/外侧自适应）
    fig.add_trace(go.Bar(
        y=labels, x=vals, orientation="h",
        marker_color=bar_colors,
        marker_line=dict(width=1.5, color=bar_colors),
        text=[f"{v:+.2f}%" for v in vals],
        textposition="outside",
        textfont=dict(size=12, color=bar_colors, weight=600),
        cliponaxis=False,
        width=0.55,
        name=fund.get("基金简称", ""),
        hovertemplate="%{y}: %{x:+.2f}%<extra></extra>",
    ))

    # 同类均值菱形标记
    if avg_vals:
        fig.add_trace(go.Scatter(
            y=labels, x=avg_vals,
            mode="markers",
            marker=dict(
                size=12, symbol="diamond",
                color="rgba(108, 117, 125, 0.75)",
                line=dict(width=1.5, color="#495057"),
            ),
            name=f"{fund_type}均值",
            hovertemplate="%{y}<br>同类均值: %{x:+.2f}%<extra></extra>",
        ))

    fig.add_vline(x=0, line_color="#adb5bd", line_width=1)
    fig.update_layout(
        title=dict(text="阶段收益表现", x=0.5, font=dict(size=14)),
        xaxis=dict(title="收益率 (%)", tickformat=".1f", zeroline=False,
                   rangemode="tozero"),
        yaxis=dict(title="", automargin=True),
        template="plotly_white",
        hovermode="y unified",
        legend=dict(
            orientation="h", y=1.08,
            font=dict(size=10),
            bgcolor="rgba(255,255,255,0.8)",
        ),
        margin=dict(l=10, r=40, t=50, b=10),
        height=300,
    )
    return fig


def _compute_rankings(fund: dict, full_df: pd.DataFrame) -> dict:
    """计算基金在同类基金中的排名（各阶段收益排名）"""
    fund_type = fund.get("基金类型")
    if not fund_type or full_df.empty:
        return {}

    type_df = full_df[full_df["基金类型"] == fund_type]
    if type_df.empty:
        return {}

    total = len(type_df)
    rankings = {}
    for period in ("近1月", "近3月", "近1年", "近3年"):
        val = fund.get(period)
        if val is None or val == "" or period not in type_df.columns:
            continue
        try:
            val = float(val)
        except (ValueError, TypeError):
            continue
        rank = int((type_df[period].dropna().astype(float) > val).sum()) + 1
        pct = round(rank / total * 100, 1)
        rankings[period] = {"rank": rank, "total": total, "pct": pct}
    return rankings


def _compute_risk_metrics(nav_df: pd.DataFrame) -> dict:
    """从净值数据计算风险指标（最大回撤、年化波动率、Calmar比率）"""
    if nav_df.empty or "日增长率" not in nav_df.columns:
        return {}

    returns = nav_df["日增长率"].dropna().astype(float)
    if len(returns) < 5:
        return {}

    # 年化波动率
    daily_vol = returns.std()
    annual_vol = daily_vol * (252 ** 0.5)
    result = {"年化波动率": f"{annual_vol:.2f}%"}

    # 最大回撤
    nav_col = "单位净值" if "单位净值" in nav_df.columns else None
    if nav_col:
        nav_series = nav_df[nav_col].dropna().astype(float)
        running_max = nav_series.cummax()
        drawdown = (nav_series - running_max) / running_max
        max_dd = drawdown.min() * 100
        result["最大回撤"] = f"{max_dd:.2f}%"

        # Calmar 比率
        if max_dd < 0:
            total_return = nav_series.iloc[-1] / nav_series.iloc[0] - 1
            n_days = len(nav_series)
            if n_days > 0:
                ann_return = (1 + total_return) ** (252 / n_days) - 1
                calmar = ann_return / (abs(max_dd) / 100)
                result["Calmar比率"] = f"{calmar:.2f}"

    return result


def _rankings_row(rankings: dict) -> html.Div:
    """同类排名卡片行"""
    if not rankings:
        return html.Div()

    cards = []
    for period, info in rankings.items():
        r = info["rank"]
        total = info["total"]
        pct = info["pct"]

        if pct <= 10:
            color, tag = "success", f"Top {pct:.0f}%"
        elif pct <= 30:
            color, tag = "primary", f"Top {pct:.0f}%"
        elif pct <= 50:
            color, tag = "info", f"前{pct:.0f}%"
        else:
            color, tag = "secondary", f"后{pct:.0f}%"

        cards.append(dbc.Card(dbc.CardBody([
            html.Div(period, className="small text-muted"),
            html.Div(tag, className=f"fw-bold text-{color}",
                     style={"fontSize": "1.1rem"}),
            html.Small(f"{r} / {total}", className="text-muted"),
        ]), className="shadow-sm text-center"))

    cols = [dbc.Col(c, width=12 // len(rankings)) for c in cards]

    return html.Div([
        html.H6("同类排名", className="mb-1"),
        dbc.Row(cols, className="g-1"),
    ], className="mb-1")
