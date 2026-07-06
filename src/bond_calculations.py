"""
债券核心计算模块
- 应计利息、净价、全价
- 到期收益率(YTM)
- 麦考利久期、修正久期
- 凸性、DV01
- 价格变化久期-凸性近似
- 骑乘收益分析
"""

import numpy as np
from scipy import optimize, stats
from datetime import date


def year_fraction(start_date: date, end_date: date, convention: str = "ACT/365") -> float:
    """计算两个日期之间的年化分数"""
    delta = (end_date - start_date).days
    if convention == "ACT/365":
        return delta / 365.0
    elif convention == "ACT/360":
        return delta / 360.0
    elif convention == "30/360":
        y1, m1, d1 = start_date.year, start_date.month, min(start_date.day, 30)
        y2, m2, d2 = end_date.year, end_date.month, min(end_date.day, 30)
        if d1 >= 30 and d2 == 31:
            d2 = 30
        return (y2 - y1) + (m2 - m1) / 12.0 + (d2 - d1) / 360.0
    raise ValueError(f"Unknown day count convention: {convention}")


def _cashflows(
    face_value: float, coupon_rate: float, freq: int, years_to_maturity: float
) -> tuple[np.ndarray, np.ndarray]:
    """生成未来现金流时间表和金额"""
    n_periods = max(1, int(np.ceil(years_to_maturity * freq)))
    coupon = face_value * coupon_rate / freq
    times = np.arange(1, n_periods + 1) / freq
    cashflows = np.full(n_periods, coupon)
    cashflows[-1] += face_value
    return times, cashflows


def accrued_interest(
    face_value: float,
    coupon_rate: float,
    freq: int,
    last_coupon_date: date,
    settlement_date: date,
) -> float:
    """
    计算应计利息
    AI = 面值 × 票面利率 × (上次付息到结算的天数 / 365 * 2/freq)

    参数沿用中国银行间市场惯例：ACT/365
    """
    days_in_period = 365.0 / freq
    days_accrued = (settlement_date - last_coupon_date).days
    period_coupon = face_value * coupon_rate / freq
    return round(period_coupon * days_accrued / days_in_period, 4)


def price_from_ytm(
    ytm: float,
    face_value: float = 100.0,
    coupon_rate: float = 0.03,
    years_to_maturity: float = 10.0,
    freq: int = 2,
) -> float:
    """
    根据到期收益率计算债券净价
    P = Σ CF_i / (1 + y/f)^(t_i * f)
    """
    times, cashflows = _cashflows(face_value, coupon_rate, freq, years_to_maturity)
    pv = cashflows / (1 + ytm / freq) ** (times * freq)
    return np.sum(pv)


def calculate_ytm(
    price: float,
    face_value: float = 100.0,
    coupon_rate: float = 0.03,
    years_to_maturity: float = 10.0,
    freq: int = 2,
    guess: float = 0.03,
) -> float:
    """
    根据债券价格计算到期收益率(YTM)
    使用 Brent 法求解
    """
    def f(ytm):
        return price_from_ytm(ytm, face_value, coupon_rate, years_to_maturity, freq) - price

    try:
        sol = optimize.root_scalar(f, bracket=(1e-8, 0.5), method="brentq")
        return sol.root
    except (ValueError, RuntimeError):
        try:
            res = optimize.minimize_scalar(
                lambda y: (price_from_ytm(y, face_value, coupon_rate, years_to_maturity, freq) - price) ** 2,
                bounds=(1e-8, 0.5),
                method="bounded",
            )
            return res.x
        except Exception:
            return np.nan


def macaulay_duration(
    ytm: float,
    face_value: float = 100.0,
    coupon_rate: float = 0.03,
    years_to_maturity: float = 10.0,
    freq: int = 2,
) -> float:
    """
    麦考利久期
    MacD = Σ [t_i * PV(CF_i)] / P
    """
    t, cf = _cashflows(face_value, coupon_rate, freq, years_to_maturity)
    pv = cf / (1 + ytm / freq) ** (t * freq)
    price = np.sum(pv)
    return float(np.sum(t * pv) / price)


def modified_duration(
    ytm: float,
    face_value: float = 100.0,
    coupon_rate: float = 0.03,
    years_to_maturity: float = 10.0,
    freq: int = 2,
) -> float:
    """修正久期 = MacD / (1 + y/f)"""
    mac = macaulay_duration(ytm, face_value, coupon_rate, years_to_maturity, freq)
    return mac / (1 + ytm / freq)


def convexity(
    ytm: float,
    face_value: float = 100.0,
    coupon_rate: float = 0.03,
    years_to_maturity: float = 10.0,
    freq: int = 2,
) -> float:
    """
    凸性
    C = Σ [t_i * (t_i + 1/f) * CF_i / (1 + y/f)^(f*t_i + 2)] / P
    """
    t, cf = _cashflows(face_value, coupon_rate, freq, years_to_maturity)
    yp = ytm / freq
    price = np.sum(cf / (1 + yp) ** (t * freq))
    c = np.sum(t * (t + 1.0 / freq) * cf / (1 + yp) ** (freq * t + 2)) / price
    return float(c)


def dv01(
    ytm: float,
    face_value: float = 100.0,
    coupon_rate: float = 0.03,
    years_to_maturity: float = 10.0,
    freq: int = 2,
) -> float:
    """DV01: 收益率上升1bp时的价格下跌（绝对值）"""
    p_base = price_from_ytm(ytm, face_value, coupon_rate, years_to_maturity, freq)
    p_up = price_from_ytm(ytm + 0.0001, face_value, coupon_rate, years_to_maturity, freq)
    return round(p_base - p_up, 4)


def price_change_approx(
    ytm: float,
    delta_ytm: float,
    face_value: float = 100.0,
    coupon_rate: float = 0.03,
    years_to_maturity: float = 10.0,
    freq: int = 2,
) -> dict:
    """
    久期-凸性近似价格变化
    dP/P ≈ -ModD * Δy + 0.5 * C * (Δy)^2
    """
    mod_d = modified_duration(ytm, face_value, coupon_rate, years_to_maturity, freq)
    conv = convexity(ytm, face_value, coupon_rate, years_to_maturity, freq)
    p_orig = price_from_ytm(ytm, face_value, coupon_rate, years_to_maturity, freq)
    p_new = price_from_ytm(ytm + delta_ytm, face_value, coupon_rate, years_to_maturity, freq)

    dur_approx = -mod_d * delta_ytm
    conv_adj = 0.5 * conv * delta_ytm ** 2

    return {
        "modified_duration": round(mod_d, 4),
        "convexity": round(conv, 4),
        "duration_pct": round(dur_approx * 100, 4),
        "convexity_pct": round(conv_adj * 100, 4),
        "approx_total_pct": round((dur_approx + conv_adj) * 100, 4),
        "exact_change_pct": round((p_new - p_orig) / p_orig * 100, 4),
    }


def roll_down_return(
    ytm_current: float,
    ytm_future: float,
    face_value: float = 100.0,
    coupon_rate: float = 0.03,
    years_to_maturity: float = 10.0,
    freq: int = 2,
    horizon: float = 1.0,
) -> dict:
    """
    骑乘收益计算
    持有一段时间后，随期限缩短、收益率变化带来的总回报
    """
    p_now = price_from_ytm(ytm_current, face_value, coupon_rate, years_to_maturity, freq)
    p_fut = price_from_ytm(
        ytm_future, face_value, coupon_rate, years_to_maturity - horizon, freq
    )
    coupon_income = face_value * coupon_rate * horizon
    total_ret = (p_fut - p_now + coupon_income) / p_now

    return {
        "price_now": round(p_now, 4),
        "price_future": round(p_fut, 4),
        "coupon_income": round(coupon_income, 4),
        "total_return_pct": round(total_ret * 100, 4),
        "annualized_pct": round(((1 + total_ret) ** (1 / horizon) - 1) * 100, 4),
    }


def bond_summary(
    price: float,
    face_value: float = 100.0,
    coupon_rate: float = 0.03,
    years_to_maturity: float = 10.0,
    freq: int = 2,
) -> dict:
    """
    债券综合分析摘要：给定价格计算 YTM + 全部风险指标
    """
    ytm = calculate_ytm(price, face_value, coupon_rate, years_to_maturity, freq)
    if np.isnan(ytm):
        return {"error": "YTM 计算不收敛，请检查输入"}

    mac_d = macaulay_duration(ytm, face_value, coupon_rate, years_to_maturity, freq)
    mod_d = modified_duration(ytm, face_value, coupon_rate, years_to_maturity, freq)
    conv = convexity(ytm, face_value, coupon_rate, years_to_maturity, freq)
    d01 = dv01(ytm, face_value, coupon_rate, years_to_maturity, freq)

    return {
        "ytm_pct": round(ytm * 100, 4),
        "clean_price": round(price, 4),
        "macaulay_duration": round(mac_d, 4),
        "modified_duration": round(mod_d, 4),
        "convexity": round(conv, 4),
        "dv01": d01,
    }


# ════════════════════════════════════════════════════════════
# VaR（风险价值）计算
# ════════════════════════════════════════════════════════════

def calculate_var_historical(
    yield_changes: np.ndarray,
    mod_duration: float,
    convexity_val: float,
    position_value: float,
    confidence: float = 0.95,
    holding_period: int = 1,
) -> dict:
    """
    历史模拟法计算 VaR 与 CVaR

    参数:
        yield_changes: 历史收益率变化序列（百分数，如 0.05 = 5bp）
        mod_duration: 修正久期
        convexity_val: 凸性
        position_value: 持仓市值（元）
        confidence: 置信水平（如 0.95）
        holding_period: 持有期天数
    """
    changes = np.asarray(yield_changes, dtype=float)
    scaled = changes * np.sqrt(holding_period)
    delta_y = scaled / 100

    pnl_pct = -mod_duration * delta_y + 0.5 * convexity_val * delta_y ** 2
    pnl = position_value * pnl_pct

    var_pct = np.percentile(pnl_pct, (1 - confidence) * 100)
    var_amt = var_pct * position_value

    tail = pnl_pct[pnl_pct <= var_pct]
    cvar_pct = tail.mean() if len(tail) > 0 else var_pct
    cvar_amt = cvar_pct * position_value

    return {
        "var_amt": round(abs(var_amt), 2),
        "var_pct": round(abs(var_pct) * 100, 4),
        "cvar_amt": round(abs(cvar_amt), 2),
        "cvar_pct": round(abs(cvar_pct) * 100, 4),
        "pnl_pct": pnl_pct * 100,
        "mean_pnl_pct": round(float(pnl_pct.mean()) * 100, 4),
        "std_pnl_pct": round(float(pnl_pct.std()) * 100, 4),
    }


def calculate_var_parametric(
    yield_changes: np.ndarray,
    mod_duration: float,
    position_value: float,
    confidence: float = 0.95,
    holding_period: int = 1,
) -> dict:
    """
    参数法（方差-协方差法）计算 VaR，假设收益率变化服从正态分布
    """
    changes = np.asarray(yield_changes, dtype=float)
    daily_std = float(np.std(changes, ddof=1))
    period_std = daily_std * np.sqrt(holding_period)

    z = stats.norm.ppf(confidence)
    delta_y_std = period_std / 100
    pnl_std_pct = mod_duration * delta_y_std
    pnl_std_amt = pnl_std_pct * position_value

    var_amt = z * pnl_std_amt
    var_pct = z * pnl_std_pct * 100

    phi_z = stats.norm.pdf(z)
    cvar_factor = phi_z / (1 - confidence)
    cvar_amt = abs(cvar_factor * pnl_std_amt)
    cvar_pct_val = abs(cvar_factor * pnl_std_pct * 100)

    return {
        "var_amt": round(var_amt, 2),
        "var_pct": round(var_pct, 4),
        "cvar_amt": round(cvar_amt, 2),
        "cvar_pct": round(cvar_pct_val, 4),
        "daily_vol": round(daily_std, 4),
        "pnl_std": round(pnl_std_amt, 2),
    }


def calculate_var_monte_carlo(
    mod_duration: float,
    convexity_val: float,
    position_value: float,
    daily_vol: float,
    confidence: float = 0.95,
    holding_period: int = 1,
    n_simulations: int = 10000,
) -> dict:
    """
    蒙特卡洛模拟法计算 VaR
    """
    rng = np.random.default_rng(42)
    changes = rng.normal(0, daily_vol * np.sqrt(holding_period), n_simulations)

    delta_y = changes / 100
    pnl_pct = -mod_duration * delta_y + 0.5 * convexity_val * delta_y ** 2
    pnl = position_value * pnl_pct

    var_pct = np.percentile(pnl_pct, (1 - confidence) * 100)
    var_amt = var_pct * position_value

    tail = pnl_pct[pnl_pct <= var_pct]
    cvar_pct = tail.mean() if len(tail) > 0 else var_pct
    cvar_amt = cvar_pct * position_value

    return {
        "var_amt": round(abs(var_amt), 2),
        "var_pct": round(abs(var_pct) * 100, 4),
        "cvar_amt": round(abs(cvar_amt), 2),
        "cvar_pct": round(abs(cvar_pct) * 100, 4),
        "pnl_pct": pnl_pct * 100,
        "pnl_amt": [round(v, 2) for v in pnl],
        "mean_pnl_pct": round(float(pnl_pct.mean()) * 100, 4),
        "std_pnl_pct": round(float(pnl_pct.std()) * 100, 4),
    }
