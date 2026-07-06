"""
收益率曲线分析 — 曲线展示、历史走势叠加、品种对比、Nelson-Siegel 模型
"""
import dash
from dash import html, dcc, callback, Input, Output
import dash_bootstrap_components as dbc
import pandas as pd
import numpy as np
import plotly.graph_objects as go

from src.yield_curve import (
    term_spread, credit_spread,
    nelson_siegel_params, nelson_siegel_rate,
)
from src.visualization import yield_curve_chart
from src.data_fetcher import fetch_yield_curve_history
from components import df_from_store

dash.register_page(__name__, path="/yield-curve")

layout = html.Div([
    html.H1("收益率曲线分析", className="mb-4"),
    dcc.Store(id="yc-data"),
    dcc.Store(id="yc-history"),
    dbc.Card([
        dbc.CardBody([
            dbc.Row([
                dbc.Col([
                    dbc.Switch(id="yc-show-history", label="显示历史走势", value=False),
                ], width="auto"),
                dbc.Col([
                    html.Div(id="yc-slider-wrapper", children=[
                        dbc.Label("回溯期数", className="me-2"),
                        dcc.Slider(
                            id="yc-num-periods", min=1, max=24, step=1, value=6,
                            marks={1: "1", 6: "6", 12: "12", 18: "18", 24: "24"},
                        ),
                    ], style={"display": "none"}),
                ], width=6),
            ], className="align-items-center"),
        ], className="py-2"),
    ], className="shadow-sm mb-4"),
    dcc.Loading(id="yc-loading", children=[
        html.Div(id="yc-content"),
    ], type="circle"),
])


# ── 数据加载回调 ──

@callback(
    Output("yc-data", "data"),
    Input("shared-curve-store", "data"),
    Input("refresh-trigger", "data"),
)
def _load_yc(data, _refresh):
    return data


@callback(
    Output("yc-history", "data"),
    Input("shared-curve-store", "data"),
    Input("refresh-trigger", "data"),
)
def _load_history(_, _refresh):
    df = fetch_yield_curve_history()
    return df.to_dict(orient="split")


@callback(
    Output("yc-slider-wrapper", "style"),
    Input("yc-show-history", "value"),
)
def _toggle_slider(show):
    return {"display": "block" if show else "none"}


# ── 图表函数 ──

def _build_overlay_fig(curve_df, history_df, gov_col, num_periods) -> go.Figure:
    """历史曲线叠加图：半透明渐变历史曲线 + 当前曲线"""
    tenors = curve_df["期限"].tolist()
    tenor_order = pd.CategoricalDtype(categories=tenors, ordered=True)
    dates = sorted(history_df["date"].unique())[-num_periods:]
    n = len(dates)

    fig = go.Figure()
    for i, d in enumerate(dates):
        df_day = history_df[history_df["date"] == d].copy()
        df_day["期限"] = df_day["期限"].astype(tenor_order)
        df_day = df_day.sort_values("期限")
        ratio = (i + 1) / n
        alpha = 0.06 + 0.45 * ratio
        date_label = str(pd.Timestamp(d).date())
        fig.add_trace(go.Scatter(
            x=df_day["期限"], y=df_day["收益率"],
            mode="lines",
            line=dict(color=f"rgba(31,119,180,{alpha:.2f})", width=1),
            showlegend=False,
            hovertemplate=f"{date_label}<br>%{{y:.2f}}%<extra></extra>",
        ))

    # 当前国债
    fig.add_trace(go.Scatter(
        x=curve_df["期限"], y=curve_df[gov_col],
        mode="lines+markers", name=gov_col,
        line=dict(color="#1f77b4", width=3), marker=dict(size=7),
    ))

    cls = {"国开债收益率": "#ff7f0e", "AAA企业债收益率": "#2ca02c"}
    for col in curve_df.columns[3:]:
        if col in curve_df.columns:
            fig.add_trace(go.Scatter(
                x=curve_df["期限"], y=curve_df[col],
                mode="lines+markers", name=col,
                line=dict(color=cls.get(col, "#d62728"), width=2),
                marker=dict(size=5),
            ))

    fig.update_layout(
        title=dict(text="收益率曲线历史走势", x=0.5, font=dict(size=14)),
        xaxis=dict(title="", tickangle=45),
        yaxis=dict(title="收益率 (%)", tickformat=".2f"),
        hovermode="x unified",
        legend=dict(orientation="h", y=1.12),
        template="plotly_white",
        margin=dict(l=40, r=40, t=60, b=40),
    )
    return fig


def _credit_spread_chart(tenors, corp_rates, gov_rates) -> go.Figure:
    """信用利差柱状图"""
    spreads = []
    valid_x, valid_c, valid_g = [], [], []
    for t, c, g in zip(tenors, corp_rates, gov_rates):
        if c is not None and g is not None and not (isinstance(c, float) and pd.isna(c)):
            sp = (c - g) * 100
            spreads.append(sp)
            valid_x.append(t)
            valid_c.append(c)
            valid_g.append(g)
    if not spreads:
        return go.Figure()
    max_s = max(spreads)
    norm = [s / max_s for s in spreads]
    colors = [f"rgba(25, 135, 84, {0.3 + 0.6 * n:.2f})" if n < 0.5
              else f"rgba(220, 53, 69, {0.3 + 0.6 * (n - 0.5) * 2:.2f})"
              for n in norm]
    fig = go.Figure()
    fig.add_trace(go.Bar(
        x=valid_x, y=spreads, marker_color=colors,
        text=[f"{s:.0f}" for s in spreads],
        textposition="outside", textfont=dict(size=9),
    ))
    fig.add_hline(y=50, line_dash="dash", line_color="#6c757d", annotation_text="50bp 参考线")
    fig.update_layout(
        title=dict(text="信用利差 (AAA企业债 - 国债)", x=0.5, font=dict(size=14)),
        xaxis=dict(title=""), yaxis=dict(title="利差 (bp)"),
        template="plotly_white", margin=dict(l=10, r=10, t=40, b=30),
        height=280,
    )
    return fig


def _tenor_timeseries(history_df, tenor="10Y", label="10Y 国债收益率") -> go.Figure:
    """特定期限收益率走势图"""
    df = history_df[history_df["期限"] == tenor].copy()
    if df.empty:
        return go.Figure()
    df["date"] = pd.to_datetime(df["date"])
    df = df.sort_values("date")

    # 简单移动平均线（12期）
    df["ma12"] = df["收益率"].rolling(12, min_periods=3).mean()

    fig = go.Figure()
    fig.add_trace(go.Scatter(
        x=df["date"], y=df["收益率"],
        mode="lines", name=label,
        line=dict(color="#1f77b4", width=2),
    ))
    fig.add_trace(go.Scatter(
        x=df["date"], y=df["ma12"],
        mode="lines", name="12期移动平均",
        line=dict(color="#adb5bd", width=1.5, dash="dash"),
    ))
    fig.update_layout(
        title=dict(text=f"{tenor} 国债收益率走势", x=0.5, font=dict(size=14)),
        xaxis=dict(title=""),
        yaxis=dict(title="收益率 (%)", tickformat=".2f"),
        hovermode="x unified",
        legend=dict(orientation="h", y=1.12),
        template="plotly_white",
        margin=dict(l=40, r=40, t=50, b=40),
        height=300,
    )
    return fig


def _ns_fit_chart(tenors, actual, fitted) -> go.Figure:
    """NS 拟合对比图"""
    fig = go.Figure()
    fig.add_trace(go.Scatter(
        x=tenors, y=actual, mode="markers", name="实际收益率",
        marker=dict(size=10, color="#1f77b4", symbol="circle"),
    ))
    fig.add_trace(go.Scatter(
        x=tenors, y=fitted, mode="lines+markers", name="NS 拟合",
        line=dict(color="#d62728", width=3), marker=dict(size=6, symbol="diamond"),
    ))
    fig.update_layout(
        title=dict(text="Nelson-Siegel 拟合对比", x=0.5, font=dict(size=14)),
        xaxis=dict(title="", tickangle=45),
        yaxis=dict(title="收益率 (%)", tickformat=".2f"),
        hovermode="x unified", template="plotly_white",
        margin=dict(l=10, r=10, t=40, b=30), height=280,
    )
    return fig


# ── 利差分析函数 ──

def _term_spread_df(history_df, short="2Y", long="10Y") -> pd.DataFrame:
    """计算历史期限利差序列"""
    df_short = history_df[history_df["期限"] == short][["date", "收益率"]].copy()
    df_long = history_df[history_df["期限"] == long][["date", "收益率"]].copy()
    if df_short.empty or df_long.empty:
        return pd.DataFrame()
    df_short.columns = ["date", "s"]
    df_long.columns = ["date", "l"]
    merged = pd.merge(df_short, df_long, on="date")
    merged["date"] = pd.to_datetime(merged["date"])
    merged = merged.sort_values("date")
    merged["spread"] = merged["l"] - merged["s"]
    return merged


def _spread_sparkline(hist_df, short, long, color) -> go.Figure:
    """期限利差微型走势图"""
    df = _term_spread_df(hist_df, short, long)
    if df.empty:
        return go.Figure()
    fig = go.Figure()
    fig.add_trace(go.Scatter(
        x=df["date"], y=df["spread"],
        mode="lines", line=dict(color=color, width=1.5),
        fill="tozeroy", fillcolor=f"rgba{tuple(int(color.lstrip('#')[i:i+2], 16) for i in (0, 2, 4)) + (0.08,)}",
        hovertemplate="%{x|%Y-%m}<br>%{y:.2f}%<extra></extra>",
    ))
    fig.update_layout(
        margin=dict(l=0, r=0, t=2, b=2),
        paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
        height=50, showlegend=False,
        xaxis=dict(visible=False), yaxis=dict(visible=False, fixedrange=True),
        hovermode="x",
    )
    return fig


def _spread_kpi_col(title: str, value: float, color: str, sparkline: go.Figure, note: str) -> dbc.Col:
    """利差 KPI + 走势图 + 解读"""
    return dbc.Col(dbc.Card(dbc.CardBody([
        html.Div([
            html.Span(title, className="fw-bold", style={"fontSize": "0.85rem"}),
            html.Span(
                f"{value:.2f}%",
                style={"float": "right", "fontSize": "1.4rem", "fontWeight": 700, "color": color},
            ),
        ]),
        html.Div(dcc.Graph(figure=sparkline, config={"displayModeBar": False}), style={"margin": "2px 0"}),
        html.Small(note, style={"fontSize": "0.75rem", "color": "#6c757d"}),
    ]), className="shadow-sm h-100"), width=4)


# ── 主渲染回调 ──

@callback(
    Output("yc-content", "children"),
    Input("yc-data", "data"),
    Input("yc-history", "data"),
    Input("yc-show-history", "value"),
    Input("yc-num-periods", "value"),
)
def _render_yc(curve_json, history_json, show_history, num_periods):
    if curve_json is None:
        return html.Div("加载中...", className="text-center text-muted py-5")

    curve_df = df_from_store(curve_json)
    history_df = df_from_store(history_json) if history_json is not None else pd.DataFrame()

    tenors = curve_df["期限"].tolist()
    rate_cols = list(curve_df.columns[2:])
    gov_col = rate_cols[0]
    gov_rates = curve_df[gov_col].tolist()
    rate_dict = dict(zip(tenors, gov_rates))

    # ═══════════════════════════════════════
    # 1. 曲线图（全宽卡片）
    # ═══════════════════════════════════════
    if show_history and not history_df.empty and num_periods and num_periods > 0:
        chart = dcc.Graph(
            figure=_build_overlay_fig(curve_df, history_df, gov_col, int(num_periods)),
            config={"displayModeBar": False},
        )
    else:
        fig = yield_curve_chart(curve_df)
        fig.update_xaxes(title="")
        chart = dcc.Graph(figure=fig, config={"displayModeBar": False})

    chart_section = dbc.Card(dbc.CardBody(chart), className="shadow-sm mb-4")

    # ═══════════════════════════════════════
    # 1.5 10Y 收益率走势
    # ═══════════════════════════════════════
    ts_chart = html.Div()
    if not history_df.empty:
        ts_fig = _tenor_timeseries(history_df, "10Y")
        ts_chart = dbc.Card(dbc.CardBody(
            dcc.Graph(figure=ts_fig, config={"displayModeBar": False}),
        ), className="shadow-sm mb-4")

    # ═══════════════════════════════════════
    # 2. 底部两栏：品种对比 | NS 模型
    # ═══════════════════════════════════════

    # 2a. 品种利率对比表
    key_labels = ["1Y", "2Y", "3Y", "5Y", "10Y", "30Y"]
    header = html.Tr([html.Th("品种")] + [html.Th(t) for t in key_labels])
    body_rows = []
    for col in rate_cols:
        vals = []
        for t in key_labels:
            row = curve_df[curve_df["期限"] == t]
            v = row[col].values[0] if not row.empty else None
            vals.append(html.Td(f"{v:.2f}" if v is not None else "—"))
        body_rows.append(html.Tr([html.Td(col, className="fw-bold")] + vals))

    rates_table = dbc.Table(
        [html.Thead(header), html.Tbody(body_rows)],
        bordered=True, hover=True, size="sm",
    )

    # 2b. 信用利差
    corp_col = rate_cols[-1] if len(rate_cols) > 2 else None
    credit_section = html.Div()
    if corp_col:
        corp_rates = curve_df[corp_col].tolist()
        spread_fig = _credit_spread_chart(tenors, corp_rates, gov_rates)
        cs_rows = [
            html.Tr([
                html.Td(tenors[i]),
                html.Td(f"{(corp_rates[i] - gov_rates[i]) * 100:.1f} bp"
                        if corp_rates[i] is not None and gov_rates[i] is not None
                        and not (isinstance(corp_rates[i], float) and pd.isna(corp_rates[i]))
                        else "—"),
            ])
            for i in range(len(tenors))
        ]
        credit_section = html.Div([
            dcc.Graph(figure=spread_fig, config={"displayModeBar": False}),
            html.Details([
                html.Summary("查看详细数值", className="fw-bold"),
                dbc.Table(
                    [html.Thead(html.Tr([html.Th("期限"), html.Th("利差 (bp)")])),
                     html.Tbody(cs_rows)],
                    bordered=True, hover=True, size="sm",
                ),
            ]),
        ], className="mt-3")

    left_col = dbc.Card(dbc.CardBody([
        html.H5("品种利率对比", className="mb-2"),
        html.Small("关键期限下各品种收益率一览", className="text-muted d-block mb-3"),
        rates_table,
        html.H5("信用利差", className="mt-4 mb-2"),
        credit_section,
    ]), className="shadow-sm h-100")

    # 2c. NS 模型
    num_tenors_list = np.array([1/12, 2/12, 0.25, 0.5, 0.75, 1, 2, 3, 5, 7, 10, 15, 20, 30])
    ns_section = dbc.Card(dbc.CardBody([
        html.H5("Nelson-Siegel 模型", className="mb-2"),
        html.P("数据不足无法拟合", className="text-muted"),
    ]), className="shadow-sm h-100")

    if len(tenors) == len(num_tenors_list):
        params = nelson_siegel_params(num_tenors_list, np.array(gov_rates) / 100)
        ns_rates = [nelson_siegel_rate(t, params) * 100 for t in num_tenors_list]

        long_t = np.arange(30, 51, 5)
        long_pred = [nelson_siegel_rate(t, params) * 100 for t in long_t]
        pred_rows = [
            html.Tr([html.Td(f"{t}Y"), html.Td(f"{p:.2f}%")])
            for t, p in zip(long_t, long_pred)
        ]

        ns_section = dbc.Card(dbc.CardBody([
            dbc.Alert([
                html.Small("拟合参数 ", className="text-muted"),
                html.Span(
                    f"β₀={params[0]:.4f}  β₁={params[1]:.4f}  "
                    f"β₂={params[2]:.4f}  τ={params[3]:.4f}",
                    style={"fontFamily": "monospace", "fontSize": "0.85rem"},
                ),
            ], color="info", className="py-2 mb-0"),
            dcc.Graph(figure=_ns_fit_chart(tenors, gov_rates, ns_rates), config={"displayModeBar": False}),
            html.Div([
                html.H6("长端预测 (30Y+)", className="mt-3 mb-2"),
                dbc.Table(
                    [html.Thead(html.Tr([html.Th("期限"), html.Th("预测收益率")])),
                     html.Tbody(pred_rows)],
                    bordered=True, hover=True, size="sm",
                ),
            ]),
        ]), className="shadow-sm h-100")

    bottom_row = dbc.Row([
        dbc.Col(left_col, className="col-6"),
        dbc.Col(ns_section, className="col-6"),
    ], className="mt-4")

    # ═══════════════════════════════════════
    # 3. 利差分析（Tabs）
    # ═══════════════════════════════════════

    # 3a. 期限利差 Tab
    term_spreads_info = [
        ("10Y-2Y", "2Y", "10Y", "#198754",
         "期限利差(10Y-2Y)是经济预期的晴雨表，利差走阔=预期乐观，倒挂=衰退信号"),
        ("5Y-2Y", "2Y", "5Y", "#ffc107",
         "中短端利差反映货币政策预期，利差收窄=市场预期政策收紧"),
        ("30Y-10Y", "10Y", "30Y", "#0d6efd",
         "超长端利差反映长期通胀和增长预期，利差走阔=长期风险溢价上升"),
    ]
    term_kpi_cols = []
    for label, short_t, long_t, clr, note in term_spreads_info:
        spread_val = term_spread(rate_dict, long_t, short_t) if len(gov_rates) >= 3 else 0
        spk = _spread_sparkline(history_df, short_t, long_t, clr)
        term_kpi_cols.append(_spread_kpi_col(label, spread_val, clr, spk, note))

    term_tab = dbc.Tab(
        dbc.Card(dbc.CardBody([
            dbc.Row(term_kpi_cols, className="mb-2"),
        ]), className="shadow-sm"),
        label="期限利差", tab_id="tab-term-spread",
    )

    # 3b. 信用利差 Tab
    credit_tab_content = html.Div()
    if corp_col:
        corp_rates = curve_df[corp_col].tolist()
        # 信用利差表（含国开和AAA）
        spread_rows = []
        for i, t in enumerate(tenors):
            g = gov_rates[i]
            c = corp_rates[i]
            cd = curve_df["国开债收益率"].iloc[i] if "国开债收益率" in curve_df.columns else None
            def _safe_spread(a, b):
                if a is not None and b is not None and not (isinstance(a, float) and pd.isna(a)):
                    return (a - b) * 100
                return None
            ac_spread = _safe_spread(c, g)
            cd_spread = _safe_spread(cd, g)
            ac_str = f"{ac_spread:.1f} bp" if ac_spread is not None else "—"
            ac_style = {"color": "#dc3545"} if ac_spread is not None and ac_spread > 80 else {"color": "#198754"} if ac_spread is not None and ac_spread < 30 else {"color": "#ffc107"} if ac_spread is not None else {}
            spread_rows.append(html.Tr([
                html.Td(t),
                html.Td(ac_str, style=ac_style),
                html.Td(f"{cd_spread:.1f} bp" if cd_spread is not None else "—", style={"color": "#0d6efd"}),
            ]))

        spread_tbl = dbc.Table(
            [html.Thead(html.Tr([html.Th("期限"), html.Th("AAA-国债"), html.Th("国开-国债")])),
             html.Tbody(spread_rows)],
            bordered=True, hover=True, size="sm",
        )

        spread_fig = _credit_spread_chart(tenors, corp_rates, gov_rates)
        credit_tab_content = dbc.Card(dbc.CardBody([
            dbc.Row([
                dbc.Col([
                    html.H6("信用利差一览", className="mb-2"),
                    spread_tbl,
                    html.Small(
                        "AAA-国债利差反映信用风险溢价，利差走阔=市场避险情绪升温；"
                        "国开-国债利差反映税收和流动性溢价，通常在 20-50bp 区间",
                        className="text-muted d-block mt-2",
                    ),
                ], width=5),
                dbc.Col([
                    dcc.Graph(figure=spread_fig, config={"displayModeBar": False}),
                ], width=7),
            ]),
        ]), className="shadow-sm")

    credit_tab = dbc.Tab(credit_tab_content, label="信用利差", tab_id="tab-credit-spread")

    # 3c. 品种利差 Tab
    bond_tab_content = html.Div()
    if "国开债收益率" in curve_df.columns:
        bond_spreads = []
        for i, t in enumerate(tenors):
            g = gov_rates[i]
            cd = curve_df["国开债收益率"].iloc[i]
            bond_spreads.append({"tenor": t, "spread": (cd - g) * 100})

        bond_fig = go.Figure(data=[go.Bar(
            x=[b["tenor"] for b in bond_spreads],
            y=[b["spread"] for b in bond_spreads],
            marker_color=["#0d6efd" if s < 50 else "#dc3545" for s in [b["spread"] for b in bond_spreads]],
            text=[f"{b['spread']:.0f}" for b in bond_spreads],
            textposition="outside", textfont=dict(size=9),
        )])
        bond_fig.update_layout(
            title=dict(text="国开-国债品种利差", x=0.5, font=dict(size=14)),
            xaxis=dict(title=""), yaxis=dict(title="利差 (bp)"),
            template="plotly_white", margin=dict(l=10, r=10, t=40, b=30),
            height=250,
        )
        bond_fig.add_hline(y=40, line_dash="dash", line_color="#6c757d",
                           annotation_text="40bp 参考线", annotation_font=dict(size=10))

        key_bond_rows = []
        for t in key_labels:
            row = curve_df[curve_df["期限"] == t]
            if not row.empty:
                g = row["国债收益率"].values[0]
                cd = row["国开债收益率"].values[0]
                key_bond_rows.append(html.Tr([
                    html.Td(t), html.Td(f"{(cd-g)*100:.1f} bp"),
                ]))

        bond_tab_content = dbc.Card(dbc.CardBody([
            dbc.Row([
                dbc.Col([
                    html.H6("品种利差 (关键期限)", className="mb-2"),
                    dbc.Table(
                        [html.Thead(html.Tr([html.Th("期限"), html.Th("国开-国债")])),
                         html.Tbody(key_bond_rows)],
                        bordered=True, hover=True, size="sm",
                    ),
                    html.Small(
                        "国开债收益率通常高于同期限国债，主要反映税收差异"
                        "（国开债利息需缴纳 25% 所得税）和流动性溢价。"
                        "利差在 30-50bp 为正常区间，低于 20bp 可能反映流动性充裕",
                        className="text-muted d-block mt-2",
                    ),
                ], width=5),
                dbc.Col([dcc.Graph(figure=bond_fig, config={"displayModeBar": False})], width=7),
            ]),
        ]), className="shadow-sm")

    bond_tab = dbc.Tab(bond_tab_content, label="品种利差", tab_id="tab-bond-spread")

    spread_section = html.Div([
        html.H4("利差分析", className="mb-3"),
        dbc.Tabs([term_tab, credit_tab, bond_tab], active_tab="tab-term-spread", className="mb-3"),
    ], className="mt-4")

    return html.Div([chart_section, ts_chart, bottom_row, spread_section])
