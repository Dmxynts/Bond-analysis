"""
宏观数据 — CPI / PMI / M2 / LPR / DR 利率（深度版）
"""
import dash
from dash import html, dcc, callback, Input, Output
import dash_bootstrap_components as dbc
import pandas as pd
import plotly.graph_objects as go

from src.data_fetcher import fetch_macro_data, fetch_macro_history, fetch_lpr, fetch_dr, fetch_central_bank_balance
from components import df_from_store

dash.register_page(__name__, path="/macro")

layout = html.Div([
    html.H1("宏观经济数据", className="mb-4"),
    dcc.Store(id="macro-store"),
    dcc.Loading(id="macro-loading", children=[
        html.Div(id="macro-content"),
    ], type="circle"),
])


@callback(
    Output("macro-store", "data"),
    Input("shared-curve-store", "data"),
    Input("refresh-trigger", "data"),
)
def _load_macro(curve_json, _refresh):
    macro = fetch_macro_data()
    macro_hist = fetch_macro_history()
    lpr = fetch_lpr()
    dr = fetch_dr()
    cb = fetch_central_bank_balance()
    curve_df = df_from_store(curve_json) if curve_json else pd.DataFrame()
    return {
        "macro": macro.to_dict(orient="split"),
        "macro_hist": macro_hist.to_dict(orient="split"),
        "lpr": lpr.to_dict(orient="split"),
        "dr": dr.to_dict(orient="split"),
        "cb": cb.to_dict(orient="split"),
        "curve": curve_df.to_dict(orient="split"),
    }


# ── 微型走势图 ──

def _macro_sparkline(hist_df: pd.DataFrame, indicator: str, color: str = "#1f77b4") -> go.Figure:
    df = hist_df[hist_df["指标"] == indicator].copy()
    if df.empty:
        return go.Figure()
    df = df.sort_values("date")
    fig = go.Figure()
    fig.add_trace(go.Scatter(
        x=df["date"], y=df["值"],
        mode="lines", line=dict(color=color, width=1.5),
        fill="tozeroy", fillcolor=f"rgba{tuple(int(color.lstrip('#')[i:i+2], 16) for i in (0, 2, 4)) + (0.1,)}",
        hovertemplate="%{x|%Y-%m}<br>%{y:.2f}%<extra></extra>",
    ))
    fig.update_layout(
        margin=dict(l=0, r=0, t=2, b=2),
        paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
        height=60, showlegend=False,
        xaxis=dict(visible=False), yaxis=dict(visible=False, fixedrange=True),
        hovermode="x",
    )
    return fig


# ── 核心指标卡片（含走势图） ──

def _indicator_card_detailed(name: str, value: float, prev: float, unit: str,
                             vmin: float, vmax: float, sparkline_fig: go.Figure) -> dbc.Card:
    pct = (value - vmin) / (vmax - vmin) if vmax != vmin else 0.5
    pct = max(0, min(1, pct))
    delta = value - prev
    delta_str = f"{'+' if delta >= 0 else ''}{delta:.2f}{unit}"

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
            dcc.Graph(figure=sparkline_fig, config={"displayModeBar": False}),
            style={"margin": "4px 0"},
        ),
        html.Div(
            style={"height": "3px", "width": "100%", "background": "#f0f0f0",
                    "borderRadius": "2px", "overflow": "hidden"},
            children=[html.Div(style={"height": "100%", "width": f"{pct*100:.1f}%",
                                      "background": bar_color, "borderRadius": "2px"})],
        ),
        html.Div([
            html.Span(f"{vmin:.0f}{unit}", style={"fontSize": "0.65rem", "color": "#bbb"}),
            html.Span(f"{vmax:.0f}{unit}", style={"fontSize": "0.65rem", "color": "#bbb", "float": "right"}),
        ], style={"marginTop": "1px"}),
    ]), className="shadow-sm h-100")


# ── 分类详情表 ──

_TAB_COLORS = {
    "macro": "#d62728", "monetary": "#1f77b4", "spread": "#ff7f0e",
}


def _tab_card(title: str, body, tab_key: str) -> dbc.Card:
    """统一带左侧色条的 tab 内容卡片"""
    return dbc.Card(dbc.CardBody([
        html.H5(title, className="mb-3 fw-bold",
                style={"color": _TAB_COLORS.get(tab_key, "#333")}),
        body,
    ]), className="shadow-sm border-0",
        style={"borderLeft": f"4px solid {_TAB_COLORS.get(tab_key, '#dee2e6')}",
               "borderRadius": "0 6px 6px 0"})


def _category_table(title: str, indicators: list, macro_df: pd.DataFrame, tab_key: str = "inflation") -> dbc.Card:
    """一个指标分类的详情卡片。title 为空时不套外层 card（供嵌入使用）"""
    d_c = lambda v: "#198754" if v >= 0 else "#dc3545"
    rows = []
    for ind in indicators:
        row = macro_df[macro_df["指标"] == ind]
        if row.empty:
            continue
        r = row.iloc[0]
        delta = r["最新值"] - r["上期值"]
        arrow = "▲" if delta >= 0 else "▼"
        rows.append(html.Tr([
            html.Td(ind, className="fw-bold"),
            html.Td(f'{r["最新值"]:.2f}',
                    style={"fontWeight": 700, "fontSize": "1.05rem"}),
            html.Td(f'{r["上期值"]:.2f}', className="text-muted"),
            html.Td(html.Span(f'{arrow} {abs(delta):.2f}',
                              style={"color": d_c(delta), "fontWeight": 600})),
            html.Td(r["单位"], style={"fontSize": "0.8rem", "color": "#6c757d"}),
        ]))

    tbl = dbc.Table(
        [html.Thead(html.Tr([
            html.Th("指标", className="text-muted small fw-normal"),
            html.Th("最新值", className="text-muted small fw-normal"),
            html.Th("上期值", className="text-muted small fw-normal"),
            html.Th("变化", className="text-muted small fw-normal"),
            html.Th("单位", className="text-muted small fw-normal"),
        ])), html.Tbody(rows)],
        bordered=True, hover=True, size="sm",
        className="mb-0 align-middle",
    )
    if not title:
        return tbl
    return _tab_card(title, tbl, tab_key)


def _interpretation_text(indicator: str, value: float) -> str:
    texts = {
        "CPI": f"CPI {value:.1f}% — 连续在 0 附近运行，核心通胀偏弱，通缩压力未消",
        "PPI": f"PPI {value:.1f}% — 负值区间运行，工业品需求不足，企业盈利承压",
        "PMI": f"PMI {value:.1f} — {'重回扩张区间' if value >= 50 else '落入收缩区间'}，但需结合分项判断持续性",
        "M2同比": f"M2 {value:.1f}% — 流动性保持合理充裕，与名义 GDP 增速基本匹配",
        "社融存量同比": f"社融 {value:.1f}% — 信用扩张{'加快' if value > 9 else '平稳'}，宽信用效果待观察",
        "GDP当季同比": f"GDP {value:.1f}% — 全年增长目标压力{'较大' if value < 5 else '可控'}",
    }
    return texts.get(indicator, "")


# ── 主渲染 ──

@callback(
    Output("macro-content", "children"),
    Input("macro-store", "data"),
    prevent_initial_call=True,
)
def _render_macro(data):
    if data is None:
        return html.Div("加载中...")
    macro_df = df_from_store(data["macro"])
    hist_df = df_from_store(data["macro_hist"]) if data.get("macro_hist") else pd.DataFrame()
    lpr_df = df_from_store(data["lpr"])
    dr_df = df_from_store(data["dr"])

    # ═══════════════════════════════════════
    # 1. 核心指标卡片（带走势图）
    # ═══════════════════════════════════════
    main_indicators = [
        ("CPI", -2, 8, "#1f77b4"),
        ("PPI", -10, 10, "#ff7f0e"),
        ("PMI", 30, 60, "#2ca02c"),
        ("M2同比", 0, 20, "#d62728"),
        ("社融存量同比", 0, 20, "#9467bd"),
        ("GDP当季同比", -5, 15, "#1f77b4"),
    ]

    cards = []
    for col_nm, vmin, vmax, clr in main_indicators:
        row = macro_df[macro_df["指标"] == col_nm]
        if row.empty:
            continue
        r = row.iloc[0]
        spark = _macro_sparkline(hist_df, col_nm, clr)
        cards.append(dbc.Col(
            _indicator_card_detailed(col_nm, r["最新值"], r["上期值"], r["单位"], vmin, vmax, spark),
            width=4, className="mb-3",
        ))

    # ── 利率指标卡片（LPR / DR）──
    rate_indicators = [
        ("LPR1Y", 2, 5, "#ff7f0e"),
        ("LPR5Y", 2, 5, "#ff7f0e"),
        ("DR007", 1, 3, "#2ca02c"),
        ("DR001", 1, 3, "#2ca02c"),
    ]
    rate_cards = []
    for col_nm, vmin, vmax, clr in rate_indicators:
        row = macro_df[macro_df["指标"] == col_nm]
        if row.empty:
            continue
        r = row.iloc[0]
        spark = _macro_sparkline(hist_df, col_nm, clr)
        rate_cards.append(dbc.Col(
            _indicator_card_detailed(col_nm, r["最新值"], r["上期值"], r["单位"], vmin, vmax, spark),
            width=3, className="mb-3",
        ))

    # ═══════════════════════════════════════
    # 2. 分类详情（合并为单个 Tab）
    # ═══════════════════════════════════════

    # ── 宏观指标 ──
    lpr_cards = []
    for _, r in lpr_df.iterrows():
        lpr_cards.append(dbc.Col(
            dbc.Card(dbc.CardBody([
                html.Small(r["期限"], className="text-muted d-block",
                           style={"fontSize": "0.7rem"}),
                html.Div(f'{r["LPR"]}%', className="fw-bold",
                         style={"fontSize": "1.4rem"}),
            ]), className="shadow-sm text-center"),
            width=6,
        ))

    dr007_val = dr_df.loc[dr_df["品种"] == "DR007", "利率"].iloc[0] if not dr_df[dr_df["品种"] == "DR007"].empty else None
    dr001_val = dr_df.loc[dr_df["品种"] == "DR001", "利率"].iloc[0] if not dr_df[dr_df["品种"] == "DR001"].empty else None

    bar_colors = ["#198754" if r <= 1.8 else "#ffc107" if r <= 2.0 else "#dc3545" for r in dr_df["利率"]]
    dr_fig = go.Figure(data=[go.Bar(
        x=dr_df["品种"], y=dr_df["利率"],
        text=dr_df["利率"].round(2), textposition="outside", textfont=dict(size=10),
        marker_color=bar_colors,
    )])
    dr_fig.update_layout(
        title=dict(text="DR 各期限利率", x=0.5, font=dict(size=14)),
        xaxis=dict(title=""), yaxis=dict(title="利率 (%)", tickformat=".2f"),
        template="plotly_white", hovermode="x",
        margin=dict(l=10, r=10, t=30, b=20), height=240,
    )
    dr_fig.add_hline(y=2.0, line_dash="dash", line_color="#6c757d",
                     annotation_text="2%", annotation_font=dict(size=9))

    macro_monetary_content = _tab_card("宏观与货币", html.Div([
        html.H6("宏观指标", className="fw-bold", style={"color": _TAB_COLORS["macro"]}),
        _category_table("", [
            "CPI", "CPI食品", "CPI非食品", "PPI",
            "PMI", "PMI生产", "PMI新订单", "GDP当季同比",
        ], macro_df, "macro"),
        html.Hr(),
        html.H6("货币与信用", className="fw-bold mt-3", style={"color": _TAB_COLORS["monetary"]}),
        _category_table("", ["M2同比", "社融存量同比"], macro_df, "monetary"),
        html.Hr(),
        html.H6("利率市场", className="fw-bold mt-3", style={"color": _TAB_COLORS["monetary"]}),
        dbc.Row([
            dbc.Col([
                html.P("LPR 利率", className="fw-bold mb-2", style={"fontSize": "0.85rem"}),
                dbc.Row(lpr_cards, className="g-2"),
            ], width=5),
            dbc.Col([
                html.P("资金利率 (DR)", className="fw-bold mb-2", style={"fontSize": "0.85rem"}),
                dbc.Row([
                    dbc.Col(dbc.Card(dbc.CardBody([
                        html.Small("DR007（政策目标）", className="text-muted d-block", style={"fontSize": "0.7rem"}),
                        html.Div(f"{dr007_val:.2f}%" if dr007_val else "—", className="fw-bold",
                                 style={"fontSize": "1.4rem", "color": "#198754" if dr007_val and dr007_val <= 2.0 else "#dc3545"}),
                    ]), className="shadow-sm text-center h-100 border-0", style={"backgroundColor": "#f8f9fa"}), width=6),
                    dbc.Col(dbc.Card(dbc.CardBody([
                        html.Small("DR001（隔夜）", className="text-muted d-block", style={"fontSize": "0.7rem"}),
                        html.Div(f"{dr001_val:.2f}%" if dr001_val else "—", className="fw-bold", style={"fontSize": "1.4rem"}),
                    ]), className="shadow-sm text-center h-100 border-0", style={"backgroundColor": "#f8f9fa"}), width=6),
                ], className="g-2"),
                dcc.Graph(figure=dr_fig, config={"displayModeBar": False}, className="mt-2"),
            ], width=7),
        ]),
    ]), "macro")

    detail_content = macro_monetary_content

    # ═══════════════════════════════════════
    # 3. 指标解读
    # ═══════════════════════════════════════
    interpretations = []
    for col_nm, _, _, _ in main_indicators:
        row = macro_df[macro_df["指标"] == col_nm]
        if not row.empty:
            txt = _interpretation_text(col_nm, row.iloc[0]["最新值"])
            if txt:
                interpretations.append(html.P(txt, style={"fontSize": "0.9rem"}))

    # ═══════════════════════════════════════
    # 组装
    # ═══════════════════════════════════════
    return html.Div([
        dbc.Row(cards, className="mb-4"),
        dbc.Row(rate_cards, className="mb-4"),
        html.H5("分类详情", className="mb-3"),
        detail_content,
        html.Details([
            html.Summary("指标解读", className="fw-bold"),
            html.Div(interpretations, className="mt-2 text-muted"),
        ], className="mt-4"),
        html.Hr(className="my-4"),
        _render_central_bank(data),
    ])


# ═══════════════════════════════════════════════════════════════
# 央行资产负债表
# ═══════════════════════════════════════════════════════════════

def _cb_trend_chart(cb_df: pd.DataFrame) -> go.Figure:
    """总资产走势图（含主要资产项）"""
    df = cb_df.head(36).iloc[::-1].copy()
    df["统计时间"] = df["统计时间"].astype(str)
    fig = go.Figure()
    fig.add_trace(go.Scatter(
        x=df["统计时间"], y=df["总资产"], mode="lines+markers",
        name="总资产", line=dict(color="#1f77b4", width=2.5),
        marker=dict(size=5),
    ))
    fig.add_trace(go.Scatter(
        x=df["统计时间"], y=df["外汇"], mode="lines",
        name="外汇占款", line=dict(color="#ff7f0e", width=2),
    ))
    fig.add_trace(go.Scatter(
        x=df["统计时间"], y=df["对其他存款性公司债权"], mode="lines",
        name="对存款性公司债权(MLF/PSL)", line=dict(color="#2ca02c", width=2),
    ))
    fig.update_layout(
        title=dict(text="央行总资产与核心资产项", x=0.5, font=dict(size=14)),
        xaxis=dict(title="", tickangle=45), yaxis=dict(title="亿元"),
        hovermode="x unified", template="plotly_white",
        legend=dict(orientation="h", y=1.15),
        margin=dict(l=10, r=10, t=45, b=30), height=350,
    )
    return fig


def _cb_liquidity_chart(cb_df: pd.DataFrame) -> go.Figure:
    """储备货币与政府存款走势（流动性分析核心）"""
    df = cb_df.head(36).iloc[::-1].copy()
    df["统计时间"] = df["统计时间"].astype(str)
    fig = go.Figure()
    fig.add_trace(go.Scatter(
        x=df["统计时间"], y=df["储备货币"], mode="lines+markers",
        name="储备货币（基础货币）", line=dict(color="#1f77b4", width=2.5),
        marker=dict(size=5),
    ))
    fig.add_trace(go.Scatter(
        x=df["统计时间"], y=df["政府存款"], mode="lines",
        name="政府存款（财政存款）", line=dict(color="#dc3545", width=2),
    ))
    if "债券" in df.columns:
        fig.add_trace(go.Scatter(
            x=df["统计时间"], y=df["债券"], mode="lines",
            name="债券（央票）", line=dict(color="#9467bd", width=2),
        ))
    fig.update_layout(
        title=dict(text="储备货币 vs 政府存款（流动性分析）", x=0.5, font=dict(size=14)),
        xaxis=dict(title="", tickangle=45), yaxis=dict(title="亿元"),
        hovermode="x unified", template="plotly_white",
        legend=dict(orientation="h", y=1.15),
        margin=dict(l=10, r=10, t=45, b=30), height=350,
    )
    return fig


def _cb_latest_table(cb_df: pd.DataFrame) -> dbc.Table:
    """最新一期资产负债表"""
    latest = cb_df.iloc[0]
    period = latest["统计时间"]
    items = [
        ("资产", [
            ("总资产", "总资产"),
            ("国外资产", "国外资产"),
            ("  其中: 外汇占款", "外汇"),
            ("  货币黄金", "货币黄金"),
            ("对政府债权", "对政府债权"),
            ("对其他存款性公司债权", "对其他存款性公司债权"),
            ("对其他金融性公司债权", "对其他金融性公司债权"),
            ("其他资产", "其他资产"),
        ]),
        ("负债", [
            ("总负债", "总负债"),
            ("储备货币", "储备货币"),
            ("  发行货币", "发行货币"),
            ("  金融性公司存款", "金融性公司存款"),
            ("政府存款", "政府存款"),
            ("债券（央票）", "债券"),
            ("国外负债", "国外负债"),
            ("其他负债", "其他负债"),
        ]),
    ]
    rows = []
    for section, sub_items in items:
        children = [
            html.Td(section, className="fw-bold text-center",
                    style={"backgroundColor": "#f8f9fa"},
                    rowSpan=len(sub_items) if sub_items else 1),
        ]
        first_name, first_col = sub_items[0]
        children.append(html.Td(
            html.Span(first_name, style={"fontSize": "0.85rem"}),
            style={"borderRight": "none"},
        ))
        val = latest.get(first_col)
        children.append(html.Td(
            f"{val:,.2f}" if val is not None else "—",
            style={"textAlign": "right",
                   "fontWeight": 600 if section == "资产" else "normal",
                   "fontFamily": "monospace"},
        ))
        rows.append(html.Tr(children))
        for name, col in sub_items[1:]:
            val = latest.get(col)
            val_str = f"{val:,.2f}" if val is not None else "—"
            rows.append(html.Tr([
                html.Td(html.Span(name, style={"fontSize": "0.85rem"}),
                        style={"borderRight": "none"}),
                html.Td(val_str, style={"textAlign": "right",
                                        "fontWeight": 600 if section == "资产" else "normal",
                                        "fontFamily": "monospace"}),
            ]))
    return dbc.Table(
        [html.Thead(html.Tr([
            html.Th(""), html.Th("科目"), html.Th(f"金额（亿元）— {period}"),
        ])), html.Tbody(rows)],
        bordered=True, hover=True, size="sm",
        className="align-middle",
    )


def _render_central_bank(data):
    """渲染央行资产负债表模块"""
    cb_df = df_from_store(data.get("cb")) if data.get("cb") else pd.DataFrame()
    if cb_df.empty:
        return html.Div()

    return html.Div([
        html.H5("央行资产负债表", className="mb-3",
                style={"color": _TAB_COLORS["monetary"]}),
        html.P("数据来源：中国人民银行货币当局资产负债表（月度）",
               className="text-muted small"),
        dbc.Tabs([
            dbc.Tab([
                dbc.Row([
                    dbc.Col(dcc.Graph(figure=_cb_trend_chart(cb_df),
                                      config={"displayModeBar": False}), width=7),
                    dbc.Col(_cb_latest_table(cb_df), width=5),
                ]),
            ], label="总资产", tab_id="cb-total"),
            dbc.Tab([
                dcc.Graph(figure=_cb_liquidity_chart(cb_df),
                          config={"displayModeBar": False}),
            ], label="流动性分析", tab_id="cb-liquidity"),
        ], active_tab="cb-total"),
    ], className="mt-2")
