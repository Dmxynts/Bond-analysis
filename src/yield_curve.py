"""
收益率曲线分析模块
- 曲线插值（线性、三次样条）
- Nelson-Siegel 模型拟合
- 期限利差计算
- 曲线形态判断
"""

import numpy as np
from scipy.interpolate import interp1d, CubicSpline
from scipy.optimize import minimize


# ── 插值 ─────────────────────────────────────────────────

def interpolate_linear(tenors: list, rates: list, target_tenors: list) -> np.ndarray:
    """线性插值"""
    f = interp1d(tenors, rates, kind="linear", fill_value="extrapolate")
    return f(target_tenors)


def interpolate_cubic(tenors: list, rates: list, target_tenors: list) -> np.ndarray:
    """三次样条插值"""
    cs = CubicSpline(tenors, rates, bc_type="natural")
    return cs(target_tenors)


# ── Nelson-Siegel 模型 ──────────────────────────────────

def nelson_siegel_params(tenors: np.ndarray, rates: np.ndarray) -> np.ndarray:
    """
    Nelson-Siegel 参数拟合
    模型: R(t) = β0 + β1 * (1 - e^(-t/τ)) / (t/τ) + β2 * [(1 - e^(-t/τ)) / (t/τ) - e^(-t/τ)]

    Returns: [β0, β1, β2, τ]
    """
    def ns_rate(t, beta0, beta1, beta2, tau):
        if tau <= 0:
            tau = 0.1
        factor = (1 - np.exp(-t / tau)) / (t / tau + 1e-10)
        return beta0 + beta1 * factor + beta2 * (factor - np.exp(-t / tau))

    def objective(params):
        b0, b1, b2, tau = params
        if tau <= 0:
            return 1e10
        pred = ns_rate(tenors, b0, b1, b2, tau)
        return np.sum((pred - rates) ** 2)

    # 初始猜测
    b0_init = rates[-1] if len(rates) > 0 else 0.03
    b1_init = rates[0] - rates[-1] if len(rates) > 1 else -0.02
    bounds = [(0, 0.15), (-0.15, 0.15), (-0.15, 0.15), (0.1, 10)]

    result = minimize(
        objective,
        x0=[b0_init, b1_init, 0, 2.0],
        bounds=bounds,
        method="L-BFGS-B",
    )
    return result.x if result.success else np.array([b0_init, b1_init, 0, 2.0])


def nelson_siegel_rate(t: float, params: np.ndarray) -> float:
    """给定 Nelson-Siegel 参数，计算特定期限的收益率"""
    b0, b1, b2, tau = params
    if tau <= 0:
        tau = 0.1
    factor = (1 - np.exp(-t / tau)) / (t / tau + 1e-10)
    return b0 + b1 * factor + b2 * (factor - np.exp(-t / tau))


# ── 利差分析 ─────────────────────────────────────────────

def term_spread(rates: dict, t1: str = "10Y", t2: str = "2Y") -> float:
    """期限利差 = R(t1) - R(t2)"""
    return rates.get(t1, 0) - rates.get(t2, 0)


def credit_spread(corp_rate: float, gov_rate: float) -> float:
    """信用利差 = 企业债收益率 - 国债收益率"""
    return corp_rate - gov_rate


def spread_interpretation(spread_bp: float) -> str:
    """利差解读"""
    if spread_bp > 100:
        return "偏高（经济扩张期或信用收紧）"
    elif spread_bp > 50:
        return "中性偏高"
    elif spread_bp > 0:
        return "正常"
    else:
        return "倒挂（警惕信号）"


# ── 曲线形态 ─────────────────────────────────────────────

def curve_shape(short_r: float, mid_r: float, long_r: float) -> str:
    """
    收益率曲线形态判断
    - 正常（向上倾斜）: short < mid < long
    - 平坦: 差值 < 10bp
    - 倒挂: short > long
    - 驼峰: mid > max(short, long)
    """
    if abs(short_r - long_r) < 0.001:
        return "平坦"
    if short_r < mid_r < long_r:
        return "正常（向上倾斜）"
    if short_r > long_r:
        return "倒挂"
    if mid_r > short_r and mid_r > long_r:
        return "驼峰"
    return "混合形态"


# ── 骑乘模拟 ─────────────────────────────────────────────

def simulate_roll_down(
    curve_tenors: list,
    curve_rates: list,
    bond_tenor: float,
    horizon: float = 1.0,
    coupon_rate: float = 0.03,
    freq: int = 2,
) -> dict:
    """
    模拟骑乘收益
    - 当前收益率 = 在曲线上取 bond_tenor 对应的收益率
    - 未来收益率 = 在曲线上取 (bond_tenor - horizon) 对应的收益率
    """
    cs = CubicSpline(curve_tenors, curve_rates, bc_type="natural")
    ytm_now = float(cs(bond_tenor))
    future_tenor = max(bond_tenor - horizon, 0.1)
    ytm_fut = float(cs(future_tenor))

    from .bond_calculations import roll_down_return
    result = roll_down_return(
        ytm_current=ytm_now,
        ytm_future=ytm_fut,
        years_to_maturity=bond_tenor,
        horizon=horizon,
        coupon_rate=coupon_rate,
        freq=freq,
    )
    result["ytm_current_pct"] = round(ytm_now, 4)
    result["ytm_future_pct"] = round(ytm_fut, 4)
    return result
