"""
债券市场分析与定价系统 — Dash 版本
"""
import dash
import dash_bootstrap_components as dbc
from dash import html, dcc, Input, Output, callback
import pandas as pd
from src.data_fetcher import fetch_yield_curve, fetch_bond_list, fetch_bond_spot_data, clear_cache

app = dash.Dash(
    __name__,
    use_pages=True,
    external_stylesheets=[dbc.themes.COSMO],
    suppress_callback_exceptions=True,
    title="债券分析系统",
)
server = app.server

# ── 共享数据加载（应用启动时加载一次） ──
app.layout = html.Div([
    dcc.Location(id="url"),
    html.Div(id="app-init", style={"display": "none"}, children="init"),
    dcc.Store(id="shared-bond-store"),
    dcc.Store(id="shared-curve-store"),
    dcc.Store(id="shared-bond-spot-store"),
    dcc.Store(id="refresh-trigger", data=0),

    # 侧边栏
    html.Div([
        html.H4("📊 债券市场分析系统", className="sidebar-title"),
        html.Hr(),
        dbc.Nav([
            dbc.NavLink("🏠 首页看板", href="/", active="exact"),
            dbc.NavLink("💰 债券定价计算", href="/pricing", active="exact"),
            dbc.NavLink("📈 收益率曲线分析", href="/yield-curve", active="exact"),
            dbc.NavLink("⚠️ 风险度量", href="/risk", active="exact"),
            dbc.NavLink("📉 骑乘收益模拟", href="/rolldown", active="exact"),
            dbc.NavLink("🔍 债券市场分析", href="/bond-analysis", active="exact"),
            dbc.NavLink("📦 债券基金分析", href="/bond-funds", active="exact"),
            dbc.NavLink("🌐 宏观数据", href="/macro", active="exact"),
        ], vertical=True, pills=True),
        html.Hr(),
        html.Small("数据来源: 中债 / AkShare", className="text-muted"),
        html.Hr(),
        dbc.Button(
            "🔄 刷新数据", id="refresh-btn", color="primary", outline=True,
            size="sm", className="w-100", n_clicks=0,
        ),
    ], className="sidebar"),

    # 主内容区
    html.Div([
        dash.page_container
    ], className="content"),
])


@callback(
    Output("shared-bond-store", "data"),
    Output("shared-curve-store", "data"),
    Output("shared-bond-spot-store", "data"),
    Input("app-init", "children"),
    Input("refresh-trigger", "data"),
)
def _load_shared_data(_, refresh):
    """应用启动时加载债券列表、收益率曲线和行情数据"""
    curve_df = fetch_yield_curve()
    bonds_df = fetch_bond_list(curve_df)
    spot_df = fetch_bond_spot_data()
    return (
        bonds_df.to_dict(orient="split"),
        curve_df.to_dict(orient="split"),
        spot_df.to_dict(orient="split"),
    )


@callback(
    Output("refresh-trigger", "data"),
    Input("refresh-btn", "n_clicks"),
    prevent_initial_call=True,
)
def _on_refresh_click(n_clicks):
    """清除缓存并触发全局刷新"""
    clear_cache()
    return n_clicks


if __name__ == "__main__":
    app.run(debug=True, port=8050)
