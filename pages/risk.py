"""
风险度量 — VaR 风险价值分析
"""
import dash
from dash import html, dcc, callback, Input, Output, State
import dash_bootstrap_components as dbc
from dash.exceptions import PreventUpdate
import numpy as np
import plotly.graph_objects as go

from src.bond_calculations import (
    price_from_ytm, modified_duration, convexity,
    calculate_var_historical, calculate_var_parametric, calculate_var_monte_carlo,
)
from src.data_fetcher import fetch_yield_curve_history
from components import df_from_store

dash.register_page(__name__, path="/risk")


def metric_card(title, value, color=None):
    style = {"border-left": f"4px solid {color}"} if color else {}
    return dbc.Card(dbc.CardBody([
        html.Small(title, className="text-muted d-block", style={"fontSize": "0.8rem"}),
        html.Strong(value, style={"fontSize": "1.1rem"}),
    ]), className="shadow-sm text-center mb-2", style=style)


# ── 布局 ──

layout = html.Div([
    html.H1("📉 VaR 风险价值"),
    # ── 债券参数输入 ──
    html.H5("📌 快捷选择债券", className="mt-2"),
    dcc.Dropdown(id="risk-bond-dropdown", placeholder="选择一只具体债券"),
    html.Div(id="risk-bond-info", className="mb-2"),
    html.Hr(),
    html.H5("✏️ 手动输入债券参数"),
    dbc.Row([
        dbc.Col([dbc.Label("面值"), dbc.Input(id="risk-face", type="number", value=100, min=10, max=1000, step=10)]),
        dbc.Col([dbc.Label("票面利率 (%)"), dbc.Input(id="risk-coupon", type="number", value=3.0, min=0, max=20, step=0.1)]),
        dbc.Col([dbc.Label("YTM (%)"), dbc.Input(id="risk-ytm", type="number", value=2.8, min=0.01, max=50, step=0.05)]),
    ], className="mb-2"),
    dbc.Row([
        dbc.Col([dbc.Label("剩余期限 (年)"), dbc.Input(id="risk-maturity", type="number", value=10, min=0.1, max=50, step=0.5)]),
        dbc.Col([dbc.Label("年付息频率"), dcc.Dropdown(id="risk-freq", options=[1, 2, 4], value=2, clearable=False)]),
        dbc.Col([dbc.Button("更新债券参数", id="risk-calc-btn", color="primary", n_clicks=0, className="mt-4")]),
    ]),
    html.Hr(),

    # 参数存储
    dcc.Store(id="risk-params"),

    # ── VaR 参数设置 ──
    dbc.Card(dbc.CardBody([
        html.H5("VaR 参数设置", className="mb-3"),
        dbc.Row([
            dbc.Col([
                dbc.Label("置信水平"),
                dcc.Dropdown(id="var-confidence", options=[
                    {"label": "90%", "value": 0.90},
                    {"label": "95%", "value": 0.95},
                    {"label": "97.5%", "value": 0.975},
                    {"label": "99%", "value": 0.99},
                ], value=0.95, clearable=False),
            ]),
            dbc.Col([
                dbc.Label("持有期"),
                dcc.Dropdown(id="var-holding", options=[
                    {"label": "1 天", "value": 1},
                    {"label": "5 天", "value": 5},
                    {"label": "10 天", "value": 10},
                    {"label": "20 天（约1月）", "value": 20},
                ], value=1, clearable=False),
            ]),
            dbc.Col([
                dbc.Label("持仓面值（万元）"),
                dbc.Input(id="var-notional", type="number", value=1000, min=1, step=100),
            ]),
            dbc.Col([
                dbc.Label("计算方法"),
                dcc.Dropdown(id="var-method", options=[
                    {"label": "历史模拟法", "value": "historical"},
                    {"label": "参数法（正态分布）", "value": "parametric"},
                    {"label": "蒙特卡洛模拟", "value": "monte_carlo"},
                ], value="historical", clearable=False),
            ]),
        ]),
    ]), className="shadow-sm mb-4"),

    # ── VaR 结果 ──
    dcc.Loading(html.Div(id="var-results"), type="circle"),

    # ── 波动率分析 ──
    html.Hr(className="mt-4"),
    html.H3("📊 波动率分析", className="mb-3"),
    dcc.Loading(html.Div(id="risk-volatility"), type="circle"),
])


# ══════════════════════════════════════════════════════════
# 通用
# ══════════════════════════════════════════════════════════

def _get_bond(bond_json, name):
    if bond_json is None or not name:
        return None
    bonds = df_from_store(bond_json)
    match = bonds[bonds["债券名称"] == name]
    return None if match.empty else match.iloc[0]


def _compute_params(ytm, face, coupon, maturity, freq):
    price = price_from_ytm(ytm, face, coupon, maturity, freq)
    mod_d = modified_duration(ytm, face, coupon, maturity, freq)
    conv_val = convexity(ytm, face, coupon, maturity, freq)
    return {
        "ytm": ytm,
        "face": face,
        "coupon": coupon,
        "maturity": maturity,
        "freq": freq,
        "price": price,
        "mod_d": mod_d,
        "conv": conv_val,
    }


# ══════════════════════════════════════════════════════════
# 1. 填充债券下拉
# ══════════════════════════════════════════════════════════

@callback(
    Output("risk-bond-dropdown", "options"),
    Input("shared-bond-store", "data"),
    Input("url", "pathname"),
    Input("refresh-trigger", "data"),
)
def _risk_populate(store, _pathname, _refresh):
    if store is None:
        return []
    bonds = df_from_store(store)
    return [{"label": n, "value": n} for n in bonds["债券名称"].tolist()]


# ══════════════════════════════════════════════════════════
# 2. 债券选择 → 填入输入框 + 写 Store
# ══════════════════════════════════════════════════════════

@callback(
    Output("risk-bond-info", "children"),
    Output("risk-face", "value"),
    Output("risk-coupon", "value"),
    Output("risk-ytm", "value"),
    Output("risk-maturity", "value"),
    Output("risk-freq", "value"),
    Output("risk-params", "data"),
    Input("risk-bond-dropdown", "value"),
    State("shared-bond-store", "data"),
    prevent_initial_call=True,
)
def _risk_on_bond(name, bond_json):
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

    info = dbc.Row([
        dbc.Col(metric_card("债券代码", bond["债券代码"]), width=3),
        dbc.Col(metric_card("类型", bond["债券类型"]), width=3),
        dbc.Col(metric_card("评级", bond["评级"]), width=3),
        dbc.Col(metric_card("YTM", f"{ytm_pct:.2f}%"), width=3),
    ])

    params = _compute_params(ytm_pct / 100, face, coupon_pct / 100, maturity, freq)
    return info, face, coupon_pct, ytm_pct, maturity, freq, params


# ══════════════════════════════════════════════════════════
# 3. 手动计算按钮 → 写 Store
# ══════════════════════════════════════════════════════════

@callback(
    Output("risk-params", "data", allow_duplicate=True),
    Input("risk-calc-btn", "n_clicks"),
    State("risk-face", "value"),
    State("risk-coupon", "value"),
    State("risk-ytm", "value"),
    State("risk-maturity", "value"),
    State("risk-freq", "value"),
    prevent_initial_call=True,
)
def _risk_manual(n, face, coupon_pct, ytm_pct, maturity, freq):
    face = float(face or 100)
    coupon = float(coupon_pct or 3) / 100
    ytm = float(ytm_pct or 2.8) / 100
    maturity = float(maturity or 10)
    freq = int(freq or 2)
    return _compute_params(ytm, face, coupon, maturity, freq)


# ══════════════════════════════════════════════════════════
# 4. VaR 计算
# ══════════════════════════════════════════════════════════

@callback(
    Output("var-results", "children"),
    Input("var-confidence", "value"),
    Input("var-holding", "value"),
    Input("var-notional", "value"),
    Input("var-method", "value"),
    Input("risk-params", "data"),
)
def _calc_var(confidence, holding, notional_wan, method, params):
    if params is None:
        return html.Div("请先在页面顶部选择或输入债券参数", className="text-muted py-3")

    ytm = params["ytm"]
    mod_d = params["mod_d"]
    conv_val = params["conv"]
    price = params["price"]

    notional = notional_wan * 10000
    position_value = (price / 100) * notional

    hist_df = fetch_yield_curve_history()
    hist_10y = hist_df[hist_df["期限"] == "10Y"]["收益率"].values
    if len(hist_10y) < 3:
        rng = np.random.default_rng(42)
        yield_changes = rng.normal(0, 0.08, 60)
    else:
        yield_changes = np.diff(hist_10y)

    daily_vol = float(np.std(yield_changes, ddof=1))

    if method == "historical":
        result = calculate_var_historical(yield_changes, mod_d, conv_val, position_value, confidence, holding)
        pnl_data = result["pnl_pct"]
        method_label = "历史模拟法"
    elif method == "parametric":
        result = calculate_var_parametric(yield_changes, mod_d, position_value, confidence, holding)
        pnl_data = None
        method_label = "参数法"
    else:
        result = calculate_var_monte_carlo(mod_d, conv_val, position_value, daily_vol, confidence, holding)
        pnl_data = result["pnl_pct"]
        method_label = "蒙特卡洛模拟"

    var_color = "#198754"
    var_ratio = result["var_amt"] / position_value
    if var_ratio > 0.02:
        var_color = "#dc3545"
    elif var_ratio > 0.01:
        var_color = "#ffc107"

    results_row = dbc.Row([
        dbc.Col(metric_card(f"VaR（{method_label}）", f"{result['var_amt']:,.2f} 元", var_color), width=3),
        dbc.Col(metric_card("VaR 比例", f"{result['var_pct']:.4f}%"), width=3),
        dbc.Col(metric_card("CVaR（条件 VaR）", f"{result['cvar_amt']:,.2f} 元"), width=3),
        dbc.Col(metric_card("CVaR 比例", f"{result['cvar_pct']:.4f}%"), width=3),
    ], className="mb-3")

    extra_row = dbc.Row([
        dbc.Col(metric_card("持仓市值", f"{position_value:,.2f} 元"), width=3),
        dbc.Col(metric_card("修正久期", f"{mod_d:.4f}"), width=3),
        dbc.Col(metric_card("日收益率波动", f"{daily_vol:.4f}%"), width=3),
        dbc.Col(metric_card("凸性", f"{conv_val:.4f}"), width=3),
    ], className="mb-3")

    if pnl_data is not None:
        fig = _var_distribution_chart(pnl_data, result["var_pct"], result["cvar_pct"], method_label)
    else:
        fig = _var_param_chart(result, method_label)

    def _sig_stars(pct):
        if abs(pct) < 1:
            return "低风险"
        elif abs(pct) < 2:
            return "中等风险"
        else:
            return "高风险"

    return html.Div([
        results_row,
        extra_row,
        dbc.Card(dbc.CardBody([
            html.H5("PnL 分布图", className="mb-3"),
            dcc.Graph(figure=fig, config={"displayModeBar": False}),
        ]), className="shadow-sm mb-3"),
        dbc.Card(dbc.CardBody([
            html.H5("风险解读", className="mb-2"),
            html.Div([
                html.P(
                    f"在 {int(confidence*100)}% 置信水平下，持有期 {holding} 天，"
                    f"该债券的最大预期亏损为 {result['var_amt']:,.2f} 元"
                    f"（持仓市值的 {result['var_pct']:.2f}%）。",
                ),
                html.P(
                    f"CVaR 为 {result['cvar_amt']:,.2f} 元，"
                    f"意味着在极端行情下（超出 VaR 阈值的情景）的平均损失。",
                ),
                html.P(_sig_stars(result["var_pct"]), className="fw-bold"),
            ]),
        ]), className="shadow-sm"),
        html.Details([
            html.Summary("📖 VaR 方法说明", className="fw-bold mt-2"),
            html.Div([
                html.P(
                    "**历史模拟法**：使用过去 N 期历史收益率变化，模拟当前头寸的 PnL 分布，"
                    "取 (1-α) 分位数作为 VaR。优点是无分布假设，能捕捉厚尾。"
                ),
                html.P(
                    "**参数法**：假设收益率变化服从正态分布，"
                    "VaR = z_α × σ × √T × 修正久期 × 持仓市值。计算快但假设较强。"
                ),
                html.P(
                    "**蒙特卡洛模拟**：从正态分布中随机抽样生成大量收益率路径，"
                    "计算每条路径的 PnL，取分位数。灵活且可扩展。"
                ),
                html.P("⚠️ 收益率波动基于 10Y 国债历史数据计算，实际组合 VaR 需考虑多因子风险。"),
            ]),
        ], className="mt-3"),
    ])


# ══════════════════════════════════════════════════════════
# 图表辅助
# ══════════════════════════════════════════════════════════

def _var_distribution_chart(pnl_pct, var_pct, cvar_pct, method_label):
    pnl = np.asarray(pnl_pct, dtype=float)
    pnl = pnl[~np.isnan(pnl)]
    if len(pnl) == 0:
        return go.Figure()

    fig = go.Figure()
    fig.add_trace(go.Histogram(
        x=pnl, nbinsx=50, name="PnL 分布",
        marker_color="#1f77b4", opacity=0.75,
    ))
    fig.add_vline(x=-var_pct, line_dash="dash", line_color="#dc3545",
                  annotation_text=f" VaR={var_pct:.2f}%",
                  annotation_position="top left",
                  annotation_font=dict(color="#dc3545", size=11))
    fig.add_vline(x=-cvar_pct, line_dash="dot", line_color="#ff7f0e",
                  annotation_text=f" CVaR={cvar_pct:.2f}%",
                  annotation_position="top right",
                  annotation_font=dict(color="#ff7f0e", size=11))
    fig.add_vline(x=0, line_width=1, line_color="#333")
    fig.update_layout(
        title=f"PnL 分布直方图（{method_label}）",
        xaxis_title="PnL (%)", yaxis_title="频次",
        template="plotly_white", hovermode="x",
        bargap=0.05, margin=dict(l=40, r=40, t=50, b=40),
    )
    return fig


def _var_param_chart(result, method_label):
    from scipy import stats as _s
    sigma = result["var_pct"] / _s.norm.ppf(0.95) if result["var_pct"] > 0 else 1
    x = np.linspace(-4 * sigma, 4 * sigma, 200)
    y = (1 / (sigma * np.sqrt(2 * np.pi))) * np.exp(-0.5 * (x / sigma) ** 2)

    fig = go.Figure()
    fig.add_trace(go.Scatter(
        x=x, y=y, mode="lines", name="正态拟合",
        line=dict(color="#1f77b4", width=2),
        fill="tozeroy", fillcolor="rgba(31,119,180,0.1)",
    ))
    fig.add_vline(x=-result["var_pct"], line_dash="dash", line_color="#dc3545",
                  annotation_text=f" VaR={result['var_pct']:.2f}%",
                  annotation_position="top left",
                  annotation_font=dict(color="#dc3545", size=11))
    fig.add_vline(x=0, line_width=1, line_color="#333")
    fig.update_layout(
        title=f"PnL 理论分布（{method_label}）",
        xaxis_title="PnL (%)", yaxis_title="概率密度",
        template="plotly_white", hovermode="x",
        margin=dict(l=40, r=40, t=50, b=40),
    )
    return fig


# ══════════════════════════════════════════════════════════
# 5. 波动率分析
# ══════════════════════════════════════════════════════════

@callback(
    Output("risk-volatility", "children"),
    Input("risk-params", "data"),
    Input("refresh-trigger", "data"),
)
def _render_volatility(params, _refresh):
    if params is None:
        return html.Div()

    hist_df = fetch_yield_curve_history()
    if hist_df.empty or len(hist_df) < 10:
        return html.Div("暂无足够历史数据", className="text-muted")

    rolling_fig = _rolling_vol_chart(hist_df)
    term_fig = _vol_term_structure(hist_df)
    stats_tbl = _vol_stats_table(hist_df)

    return dbc.Card(dbc.CardBody([
        dbc.Row([
            dbc.Col([
                html.H5("10Y 国债滚动波动率（年化）", className="mb-2"),
                dcc.Graph(figure=rolling_fig, config={"displayModeBar": False}),
            ]),
        ]),
        dbc.Row([
            dbc.Col([
                html.H5("波动率期限结构", className="mb-2"),
                dcc.Graph(figure=term_fig, config={"displayModeBar": False}),
            ], width=7),
            dbc.Col([
                html.H5("滚动波动率统计", className="mb-2"),
                stats_tbl,
                html.Small(
                    "基于月频数据计算，年化因子 √12。"
                    "窗口期越长，波动率越平滑，但反应越滞后。",
                    className="text-muted d-block mt-2",
                ),
            ], width=5),
        ]),
    ]), className="shadow-sm")


# ── 波动率图表函数 ──


def _get_tenor_series(hist_df, tenor):
    """从历史 DataFrame 提取特定期限的收益率序列"""
    df = hist_df[hist_df["期限"] == tenor]
    if df.empty:
        return np.array([])
    # 按数值索引排序——日期字段格式化后可直接排序
    sorted_idx = np.argsort(df.index.values if hasattr(df.index, 'values') else range(len(df)))
    # 直接按列提取
    try:
        dates = df["date"].values
        yields_v = df["收益率"].values.astype(float)
    except (KeyError, TypeError):
        return np.array([])
    return yields_v


def _rolling_vol_chart(hist_df, tenor="10Y", window=6):
    """滚动波动率图（月频数据，年化）"""
    yields_v = _get_tenor_series(hist_df, tenor)
    if len(yields_v) < window + 2:
        return go.Figure()

    changes = np.diff(yields_v)
    ann_factor = np.sqrt(12)

    vol = np.full(len(changes), np.nan)
    for i in range(window - 1, len(changes)):
        vol[i] = np.std(changes[i - window + 1 : i + 1], ddof=1) * ann_factor * 100

    # 全样本均值线
    overall = np.std(changes, ddof=1) * ann_factor * 100

    # x 轴标签（第几期）
    x_labels = [f"t-{len(changes)-i}" for i in range(len(changes))]

    fig = go.Figure()
    fig.add_trace(go.Scatter(
        x=list(range(len(vol))), y=vol, mode="lines",
        name=f"{window}期滚动波动率",
        line=dict(color="#1f77b4", width=2),
        hovertemplate="%{y:.2f}%<extra></extra>",
    ))
    fig.add_hline(y=overall, line_dash="dash", line_color="#6c757d",
                  annotation_text=f"全样本均值 {overall:.2f}%",
                  annotation_font=dict(size=11, color="#6c757d"))
    fig.update_layout(
        title=dict(text=f"10Y 国债收益率滚动波动率（窗口={window}期，年化）", font=dict(size=13)),
        xaxis=dict(title="时间（倒序）", showticklabels=False),
        yaxis=dict(title="年化波动率 (%)", tickformat=".2f"),
        template="plotly_white", hovermode="x",
        margin=dict(l=40, r=20, t=50, b=30),
        height=280,
        showlegend=False,
    )
    return fig


def _vol_term_structure(hist_df):
    """各期限年化波动率对比柱状图"""
    tenors = ["1Y", "2Y", "3Y", "5Y", "7Y", "10Y", "15Y", "20Y", "30Y"]
    ann_factor = np.sqrt(12)

    data = []
    for t in tenors:
        y = _get_tenor_series(hist_df, t)
        if len(y) >= 3:
            chg = np.diff(y)
            v = np.std(chg, ddof=1) * ann_factor * 100
            data.append({"tenor": t, "vol": round(v, 2)})

    if not data:
        return go.Figure()

    fig = go.Figure()
    colors = ["#1f77b4"] * len(data)
    # 高亮 10Y
    for i, d in enumerate(data):
        if d["tenor"] == "10Y":
            colors[i] = "#dc3545"

    fig.add_trace(go.Bar(
        x=[d["tenor"] for d in data],
        y=[d["vol"] for d in data],
        marker_color=colors,
        text=[f"{d['vol']:.2f}" for d in data],
        textposition="outside",
        textfont=dict(size=10),
    ))
    fig.update_layout(
        xaxis=dict(title=""), yaxis=dict(title="年化波动率 (%)", tickformat=".2f"),
        template="plotly_white",
        margin=dict(l=40, r=20, t=20, b=30),
        height=280,
        showlegend=False,
    )
    return fig


def _vol_stats_table(hist_df, tenor="10Y"):
    """滚动波动率统计摘要表"""
    yields_v = _get_tenor_series(hist_df, tenor)
    if len(yields_v) < 5:
        return html.Div("数据不足", className="text-muted")

    changes = np.diff(yields_v)
    ann_factor = np.sqrt(12)

    windows = [3, 6, 12]
    rows = []
    for w in windows:
        if len(changes) < w:
            continue
        roll = np.array([np.std(changes[i-w+1:i+1], ddof=1) * ann_factor * 100
                         for i in range(w-1, len(changes))])
        rows.append(html.Tr([
            html.Td(f"{w}期"),
            html.Td(f"{roll[-1]:.2f}%"),
            html.Td(f"{roll.min():.2f}%"),
            html.Td(f"{roll.max():.2f}%"),
            html.Td(f"{roll.mean():.2f}%"),
        ]))

    return dbc.Table(
        [html.Thead(html.Tr([
            html.Th("窗口"), html.Th("当前"), html.Th("最小"), html.Th("最大"), html.Th("均值"),
        ])),
         html.Tbody(rows)],
        bordered=True, hover=True, size="sm",
    )
