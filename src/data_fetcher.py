"""
数据获取模块
使用 AkShare 获取中国债券市场数据
所有函数均提供 fallback 样本数据确保离线可用
"""

import pandas as pd
import numpy as np
from datetime import date
from scipy.interpolate import interp1d
import warnings
# ── 内存缓存（手动刷新前永久有效）────────────────────────
_CACHE: dict[str, object] = {}

def _cache_get(key: str):
    """缓存命中返回 (True, data)，否则 (False, None)"""
    if key in _CACHE:
        return True, _CACHE[key]
    return False, None

def _cache_set(key: str, data):
    _CACHE[key] = data

def clear_cache():
    """清除所有缓存（手动刷新时调用）"""
    _CACHE.clear()

# ── 样本数据 ─────────────────────────────────────────────
_SAMPLE_YIELD_CURVE = pd.DataFrame({
    "期限": ["1M", "2M", "3M", "6M", "9M", "1Y", "2Y", "3Y", "5Y", "7Y", "10Y", "15Y", "20Y", "30Y"],
    "期限_年": [1/12, 2/12, 0.25, 0.5, 0.75, 1, 2, 3, 5, 7, 10, 15, 20, 30],
    "国债收益率": [1.52, 1.55, 1.58, 1.62, 1.65, 1.68, 1.82, 1.95, 2.10, 2.28, 2.35, 2.45, 2.50, 2.52],
    "国开债收益率": [1.68, 1.72, 1.75, 1.80, 1.84, 1.88, 2.05, 2.20, 2.38, 2.55, 2.62, 2.72, 2.78, 2.80],
    "AAA企业债收益率": [2.10, 2.15, 2.18, 2.25, 2.30, 2.35, 2.55, 2.70, 2.90, 3.05, 3.12, 3.25, 3.30, 3.35],
})

# 扩展债券样本：覆盖短/中/长/超长各期限
_SAMPLE_BONDS_STATIC = pd.DataFrame({
    "债券代码": [
        "019666", "019668", "019670", "019622", "019547",
        "019551", "019556", "019560", "019593", "019611",
        "019510", "092203", "092207", "102201",
    ],
    "债券名称": [
        "22国债21", "22国债23", "23国债01", "22国债15", "21国债07",
        "21国债11", "22国债01", "22国债05", "23国债02", "24国债01",
        "20国债10", "22国开03", "22国开07", "22附息国债01",
    ],
    "票面利率": [
        2.10, 2.55, 2.60, 2.68, 2.85,
        2.89, 2.70, 2.62, 2.75, 2.80,
        2.95, 2.65, 2.90, 2.50,
    ],
    "剩余期限": [
        0.8, 1.2, 1.8, 3.2, 7.0,
        8.1, 8.5, 10.0, 10.7, 10.8,
        3.5, 6.5, 9.5, 2.8,
    ],
    "付息频率": [2, 2, 2, 2, 2, 2, 2, 2, 2, 2, 2, 2, 2, 2],
    "评级": ["AAA", "AAA", "AAA", "AAA", "AAA",
             "AAA", "AAA", "AAA", "AAA", "AAA",
             "AAA", "AAA", "AAA", "AAA"],
    "债券类型": [
        "国债", "国债", "国债", "国债", "国债",
        "国债", "国债", "国债", "国债", "国债",
        "国债", "国开债", "国开债", "国债",
    ],
})

_SAMPLE_MACRO = pd.DataFrame({
    "指标": ["CPI", "PPI", "PMI", "M2同比", "社融存量同比", "GDP当季同比",
             "CPI食品", "CPI非食品", "PMI生产", "PMI新订单",
             "LPR1Y", "LPR5Y", "DR007", "DR001"],
    "最新值": [0.3, -0.8, 50.2, 8.5, 8.1, 5.2, -0.5, 0.5, 52.0, 49.5,
              3.00, 3.50, 1.85, 1.75],
    "上期值": [0.1, -1.2, 49.8, 8.3, 8.0, 5.0, -0.2, 0.3, 51.5, 48.8,
              3.00, 3.50, 1.90, 1.72],
    "单位": ["%", "%", "%", "%", "%", "%", "%", "%", "%", "%",
             "%", "%", "%", "%"],
    "说明": ["居民消费价格指数", "工业生产者出厂价格指数", "制造业采购经理人指数",
            "广义货币供应量同比增速", "社会融资规模存量同比增速", "国内生产总值当季同比",
            "食品烟酒类价格", "衣着/居住/交通通信等", "PMI 生产指数", "PMI 新订单指数",
            "1年期贷款市场报价利率", "5年期以上贷款市场报价利率",
            "存款类机构7天质押式回购利率", "存款类机构隔夜质押式回购利率"],
})


# ── 工具函数 ─────────────────────────────────────────────

def _try_akshare(func, **kwargs):
    """尝试调用 akshare，失败时返回 None"""
    try:
        import akshare as ak
        return func(ak, **kwargs)
    except Exception as e:
        warnings.warn(f"AkShare 调用失败: {e}")
        return None


def _transform_yield_curve(df: pd.DataFrame) -> pd.DataFrame | None:
    """
    将 bond_china_yield 的宽格式输出转换为系统内部格式：
      期限 | 期限_年 | 国债收益率 | 国开债收益率 | AAA企业债收益率
    """
    curve_name_map = {
        "中债国债收益率曲线": "国债收益率",
        "中债商业银行普通债收益率曲线(AAA)": "国开债收益率",
        "中债中短期票据收益率曲线(AAA)": "AAA企业债收益率",
    }
    tenor_map = {
        "3月": "3M", "6月": "6M", "1年": "1Y", "3年": "3Y",
        "5年": "5Y", "7年": "7Y", "10年": "10Y", "30年": "30Y",
    }
    tenor_year = {"3M": 0.25, "6M": 0.5, "1Y": 1.0, "3Y": 3.0,
                  "5Y": 5.0, "7Y": 7.0, "10Y": 10.0, "30Y": 30.0}
    tenor_cn_cols = [c for c in tenor_map if c in df.columns]
    if not tenor_cn_cols:
        return None

    latest_date = df["日期"].max()
    latest = df[df["日期"] == latest_date]

    rows = {}
    for _, row in latest.iterrows():
        curve_name = row.get("曲线名称", "")
        col_name = curve_name_map.get(curve_name)
        if col_name is None:
            continue
        for tc in tenor_cn_cols:
            label = tenor_map[tc]
            val = row.get(tc)
            if pd.isna(val):
                continue
            if label not in rows:
                rows[label] = {"期限": label, "期限_年": tenor_year[label]}
            rows[label][col_name] = val

    if not rows:
        return None
    result = pd.DataFrame(list(rows.values()))
    # 按期限_年排序
    result = result.sort_values("期限_年").reset_index(drop=True)
    # 确保所有预期的率列存在
    for col in ["国债收益率", "国开债收益率", "AAA企业债收益率"]:
        if col not in result.columns:
            result[col] = None
    return result


def _transform_yield_history_gov(df: pd.DataFrame) -> pd.DataFrame:
    """将 bond_china_yield 历史数据转换为 (date, 期限, 收益率) 长格式"""
    gov = df[df["曲线名称"] == "中债国债收益率曲线"].copy()
    tenor_cn = [c for c in ["3月", "6月", "1年", "3年", "5年", "7年", "10年", "30年"] if c in gov.columns]
    tenor_map = {"3月": "3M", "6月": "6M", "1年": "1Y", "3年": "3Y",
                 "5年": "5Y", "7年": "7Y", "10年": "10Y", "30年": "30Y"}
    melted = gov.melt(id_vars=["日期"], value_vars=tenor_cn, var_name="tenor_cn", value_name="收益率")
    melted["期限"] = melted["tenor_cn"].map(tenor_map)
    melted = melted.dropna(subset=["收益率"])
    melted = melted.rename(columns={"日期": "date"})
    return melted[["date", "期限", "收益率"]]


def _yield_curve_interpolator(curve_df: pd.DataFrame) -> callable:
    """
    根据收益率曲线DataFrame构造插值函数
    返回: f(tenor_in_years) -> yield_in_percent
    """
    years = curve_df["期限_年"].values if "期限_年" in curve_df.columns else np.arange(len(curve_df))
    rates = curve_df.iloc[:, 2].values  # 第二列是国债收益率
    return interp1d(years, rates, kind="linear", fill_value="extrapolate")


def _price_from_ytm_simple(ytm_pct: float, coupon_pct: float, years: float, freq: int = 2) -> float:
    """简易版定价：给定YTM%算净价，避免循环导入"""
    ytm = ytm_pct / 100
    coupon = coupon_pct / 100
    face = 100.0
    n = max(1, int(np.ceil(years * freq)))
    cf_times = np.arange(1, n + 1) / freq
    cf = np.full(n, face * coupon / freq)
    cf[-1] += face
    pv = cf / (1 + ytm / freq) ** (cf_times * freq)
    return round(np.sum(pv), 4)


# ── 收益率曲线数据 ──────────────────────────────────────

def fetch_yield_curve() -> pd.DataFrame:
    """获取中债收益率曲线（最新一日）"""
    hit, data = _cache_get("yield_curve")
    if hit:
        return data
    from datetime import date, timedelta
    today = date.today()
    start = today - timedelta(days=7)
    df = _try_akshare(lambda ak: ak.bond_china_yield(
        start_date=start.strftime("%Y%m%d"),
        end_date=today.strftime("%Y%m%d"),
    ))
    if df is not None and not df.empty:
        transformed = _transform_yield_curve(df)
        if transformed is not None:
            _cache_set("yield_curve", transformed)
            return transformed
    result = _SAMPLE_YIELD_CURVE.copy()
    _cache_set("yield_curve", result)
    return result


def fetch_yield_curve_history() -> pd.DataFrame:
    """获取历史收益率曲线（国债，长格式 date/期限/收益率）"""
    hit, data = _cache_get("yield_curve_history")
    if hit:
        return data
    from datetime import date, timedelta
    today = date.today()
    for days in (120, 60, 30, 14):
        start = today - timedelta(days=days)
        df = _try_akshare(lambda ak: ak.bond_china_yield(
            start_date=start.strftime("%Y%m%d"),
            end_date=today.strftime("%Y%m%d"),
        ))
        if df is not None and not df.empty:
            result = _transform_yield_history_gov(df)
            if result is not None and not result.empty:
                _cache_set("yield_curve_history", result)
                return result
    real_curve = fetch_yield_curve()
    if real_curve is not None and "国债收益率" in real_curve.columns:
        rs = np.random.RandomState(42)
        dates = pd.date_range(end=date.today(), periods=60, freq="ME")
        rows = []
        for d in dates:
            for _, r in real_curve.iterrows():
                noise = rs.normal(0, 0.06)
                rows.append({"date": d, "期限": r["期限"], "收益率": r["国债收益率"] + noise})
        result = pd.DataFrame(rows)
        _cache_set("yield_curve_history", result)
        return result
    result = _SAMPLE_YIELD_CURVE.copy()
    _cache_set("yield_curve_history", result)
    return result


def fetch_yield_curve_history_full() -> pd.DataFrame:
    """获取历史收益率曲线（含国债/国开债/AAA企债），宽格式用于利差分析"""
    hit, data = _cache_get("yield_curve_full")
    if hit:
        return data
    from datetime import date, timedelta
    today = date.today()
    for days in (120, 60, 30, 14):
        start = today - timedelta(days=days)
        df = _try_akshare(lambda ak: ak.bond_china_yield(
            start_date=start.strftime("%Y%m%d"),
            end_date=today.strftime("%Y%m%d"),
        ))
        if df is not None and not df.empty:
            curve_name_map = {
                "中债国债收益率曲线": "国债收益率",
                "中债商业银行普通债收益率曲线(AAA)": "国开债收益率",
                "中债中短期票据收益率曲线(AAA)": "AAA企业债收益率",
            }
            tenor_cn = [c for c in ["3月", "6月", "1年", "3年", "5年", "7年", "10年", "30年"] if c in df.columns]
            tenor_map = {"3月": "3M", "6月": "6M", "1年": "1Y", "3年": "3Y",
                         "5年": "5Y", "7年": "7Y", "10年": "10Y", "30年": "30Y"}
            parts = []
            for curve_name, col_name in curve_name_map.items():
                subset = df[df["曲线名称"] == curve_name].copy()
                if subset.empty:
                    continue
                melted = subset.melt(id_vars=["日期"], value_vars=tenor_cn, var_name="tenor_cn", value_name=col_name)
                melted["期限"] = melted["tenor_cn"].map(tenor_map)
                parts.append(melted[["日期", "期限", col_name]])
            if parts:
                result = parts[0]
                for p in parts[1:]:
                    result = result.merge(p, on=["日期", "期限"], how="outer")
                result = result.rename(columns={"日期": "date"})
                result = result.dropna(subset=["国债收益率"], how="all")
                result = result.sort_values(["date", "期限"]).reset_index(drop=True)
                _cache_set("yield_curve_full", result)
                return result
    rs = np.random.RandomState(42)
    dates = pd.date_range(end=date.today(), periods=60, freq="ME")
    rows = []
    for d in dates:
        for j, tenor in enumerate(_SAMPLE_YIELD_CURVE["期限"]):
            n1, n2, n3 = rs.normal(0, 0.06), rs.normal(0, 0.05), rs.normal(0, 0.07)
            rows.append({
                "date": d, "期限": tenor,
                "国债收益率": _SAMPLE_YIELD_CURVE["国债收益率"].iloc[j] + n1,
                "国开债收益率": _SAMPLE_YIELD_CURVE["国开债收益率"].iloc[j] + n2,
                "AAA企业债收益率": _SAMPLE_YIELD_CURVE["AAA企业债收益率"].iloc[j] + n3,
            })
    result = pd.DataFrame(rows)
    _cache_set("yield_curve_full", result)
    return result


# ── 债券列表（含估值） ─────────────────────────────────

def fetch_bond_list(curve_df: pd.DataFrame | None = None) -> pd.DataFrame:
    """
    获取可交易债券列表，并根据收益率曲线计算 YTM 和净价
    优先尝试从 bond_spot_deal 获取真实债券行情来丰富列表，
    否则使用扩展的样本数据（覆盖短/中/长/超长各期限及多种类型）。
    返回: 包含 债券代码、名称、票面利率、剩余期限、YTM、净价、评级 等
    """
    # 尝试用真实行情数据扩充债券列表
    spot_df = _try_akshare(lambda ak: ak.bond_spot_deal())
    if spot_df is not None and not spot_df.empty and "债券简称" in spot_df.columns:
        try:
            spot_df = spot_df.copy()
            spot_df["债券类型"] = spot_df["债券简称"].apply(_classify_bond_type)
            # 只选取国债、国开债、农发债等主流利率债
            main_types = ["国债", "国开债", "农发债", "进出口债"]
            main_bonds = spot_df[spot_df["债券类型"].isin(main_types)].head(30).copy()
            if not main_bonds.empty:
                main_bonds = main_bonds.rename(columns={
                    "债券简称": "债券名称",
                    "最新收益率": "到期收益率",
                })
                # 生成合理票面利率估算（国债按到期收益率附近）
                main_bonds["票面利率"] = main_bonds["到期收益率"].fillna(2.5) * 0.9 + 0.5
                main_bonds["剩余期限"] = 5.0  # 默认值
                main_bonds["付息频率"] = 2
                main_bonds["评级"] = "AAA"
                # 净价
                prices = []
                ytms = []
                for _, r in main_bonds.iterrows():
                    y = r.get("到期收益率") or 2.5
                    ytms.append(round(float(y), 4))
                    p = _price_from_ytm_simple(
                        float(y), float(r["票面利率"]), float(r.get("剩余期限", 5)), 2
                    )
                    prices.append(p)
                main_bonds["到期收益率"] = ytms
                main_bonds["净价"] = prices
                return main_bonds[["债券代码" if "债券代码" in main_bonds.columns else "债券简称",
                                   "债券名称", "票面利率", "剩余期限", "付息频率",
                                   "评级", "债券类型", "到期收益率", "净价"]].head(20)
        except Exception:
            pass

    # fallback: 扩展样本数据
    bond_df = _SAMPLE_BONDS_STATIC.copy()

    # 用收益率曲线为每只债券估 YTM 和 价格
    if curve_df is not None and not curve_df.empty:
        interp = _yield_curve_interpolator(curve_df)
        ytms = []
        prices = []
        for _, row in bond_df.iterrows():
            tenor = row.get("剩余期限", 5.0)
            typ = row.get("债券类型", "国债")
            y = float(interp(min(tenor, 30)))
            # 国开债加 25bp 利差，企业债加 80bp
            if typ == "国开债":
                y += 0.25
            elif typ in ("企业债", "公司债"):
                y += 0.80
            ytms.append(round(y, 4))
            p = _price_from_ytm_simple(
                y, row["票面利率"], tenor, int(row.get("付息频率", 2))
            )
            prices.append(p)
        bond_df["到期收益率"] = ytms
        bond_df["净价"] = prices
    else:
        # 无曲线时给默认值
        bond_df["到期收益率"] = bond_df.apply(
            lambda r: r.get("ytm", 2.5), axis=1
        )
        bond_df["净价"] = 100.0

    return bond_df


# ── 宏观经济数据 ─────────────────────────────────────────

# 宏观指标映射：内部名称 -> (AkShare函数名, 数据列, 说明)
_MACRO_API_MAP = {
    "CPI":        ("macro_china_cpi_yearly", "今值", "居民消费价格指数"),
    "PPI":        ("macro_china_ppi_yearly", "今值", "工业生产者出厂价格指数"),
    "PMI":        ("macro_china_pmi_yearly", "今值", "制造业采购经理人指数"),
    "M2同比":     ("macro_china_m2_yearly", "今值", "广义货币供应量同比增速"),
    "GDP当季同比": ("macro_china_gdp_yearly", "今值", "国内生产总值当季同比"),
}

_MACRO_LATEST = {}  # 缓存最新值用于 fetch_macro_history


def _fetch_macro_indicator(indicator: str) -> tuple[float | None, float | None]:
    """获取某宏观指标的最新值和上期值"""
    cfg = _MACRO_API_MAP.get(indicator)
    if cfg is None:
        return None, None
    func_name, val_col, _ = cfg
    df = _try_akshare(lambda ak, f=func_name: getattr(ak, f)())
    if df is None or df.empty or val_col not in df.columns:
        return None, None
    df = df.dropna(subset=[val_col])
    if df.empty:
        return None, None
    df = df.sort_values("日期") if "日期" in df.columns else df
    latest = df[val_col].iloc[-1]
    prev = df[val_col].iloc[-2] if len(df) >= 2 else None
    # 缓存历史数据
    _MACRO_LATEST[indicator] = df
    return latest, prev


def fetch_macro_data() -> pd.DataFrame:
    """获取最新宏观经济指标"""
    hit, data = _cache_get("macro_data")
    if hit:
        return data
    rows = []
    for indicator, (_, _, desc) in _MACRO_API_MAP.items():
        latest, prev = _fetch_macro_indicator(indicator)
        rows.append({
            "指标": indicator,
            "最新值": latest if latest is not None else None,
            "上期值": prev if prev is not None else None,
            "单位": "%",
            "说明": desc,
        })
    # 额外指标（LPR、社融等通过其他接口获取）
    lpr_df = fetch_lpr()
    if not lpr_df.empty:
        for _, r in lpr_df.iterrows():
            raw = r.get("期限", "")
            label = {"1Y": "LPR1Y", "5Y以上": "LPR5Y"}.get(raw, f'LPR{raw}')
            rows.append({
                "指标": label,
                "最新值": r.get("LPR"),
                "上期值": r.get("LPR_上期"),
                "单位": "%",
                "说明": f'{raw}贷款市场报价利率',
            })
    # SHIBOR/DR 替代指标
    shibor = _try_akshare(lambda ak: ak.macro_china_shibor_all())
    if shibor is not None and not shibor.empty:
        shibor_sorted = shibor.sort_values("日期")
        latest_shibor = shibor_sorted.iloc[-1]
        prev_shibor = shibor_sorted.iloc[-2] if len(shibor_sorted) >= 2 else None
        rows.append({
            "指标": "DR007",
            "最新值": latest_shibor.get("1W-定价"),
            "上期值": prev_shibor.get("1W-定价") if prev_shibor is not None else None,
            "单位": "%",
            "说明": "存款类机构7天质押式回购利率(近似)",
        })
        rows.append({
            "指标": "DR001",
            "最新值": latest_shibor.get("O/N-定价"),
            "上期值": prev_shibor.get("O/N-定价") if prev_shibor is not None else None,
            "单位": "%",
            "说明": "存款类机构隔夜质押式回购利率(近似)",
        })
    # 社融尝试获取
    try:
        import akshare as ak
        shrz = ak.macro_china_shrzgm()
        if shrz is not None and not shrz.empty:
            rows.append({
                "指标": "社融存量同比",
                "最新值": float(shrz.iloc[-1].iloc[-1]) if shrz is not None else None,
                "上期值": None,
                "单位": "%",
                "说明": "社会融资规模存量同比增速",
            })
    except Exception:
        pass

    result = pd.DataFrame(rows)
    result = result.dropna(subset=["最新值"])
    if result.empty:
        result = _SAMPLE_MACRO.copy()
    _cache_set("macro_data", result)
    return result


def fetch_macro_history(periods: int = 24) -> pd.DataFrame:
    """获取宏观指标历史数据（用于走势图）"""
    hit, data = _cache_get("macro_history")
    if hit:
        return data
    all_rows = []

    for indicator, (func_name, val_col, _) in _MACRO_API_MAP.items():
        # 先用缓存（fetch_macro_data 已获取）
        df = _MACRO_LATEST.get(indicator)
        if df is None:
            df = _try_akshare(lambda ak, f=func_name: getattr(ak, f)())
        if df is not None and not df.empty and "日期" in df.columns and val_col in df.columns:
            sub = df[["日期", val_col]].dropna().tail(periods * 2)
            for _, r in sub.iterrows():
                all_rows.append({"date": r["日期"], "指标": indicator, "值": r[val_col]})

    # SHIBOR 历史
    shibor = _try_akshare(lambda ak: ak.macro_china_shibor_all())
    if shibor is not None and not shibor.empty and "日期" in shibor.columns:
        for label, col in [("DR007", "1W-定价"), ("DR001", "O/N-定价")]:
            sub = shibor[["日期", col]].dropna().tail(periods * 2)
            for _, r in sub.iterrows():
                all_rows.append({"date": r["日期"], "指标": label, "值": r[col]})

    # LPR 历史
    lpr_df = _try_akshare(lambda ak: ak.macro_china_lpr())
    if lpr_df is not None and not lpr_df.empty and "TRADE_DATE" in lpr_df.columns:
        for label, col in [("LPR1Y", "LPR1Y"), ("LPR5Y", "LPR5Y")]:
            sub = lpr_df[["TRADE_DATE", col]].dropna().tail(periods)
            for _, r in sub.iterrows():
                all_rows.append({"date": r["TRADE_DATE"], "指标": label, "值": r[col]})

    if all_rows:
        result = pd.DataFrame(all_rows)
        result["date"] = pd.to_datetime(result["date"], errors="coerce")
        result = result.dropna(subset=["date"])
        _cache_set("macro_history", result)
        return result

    # fallback: 用样本加适度噪声
    warnings.warn("宏观历史数据获取失败，使用样本数据")
    base_vals = {
        "CPI": 0.3, "PPI": -0.8, "PMI": 50.2,
        "M2同比": 8.5, "社融存量同比": 8.1, "GDP当季同比": 5.2,
        "LPR1Y": 3.00, "LPR5Y": 3.50, "DR007": 1.85, "DR001": 1.75,
    }
    rs = np.random.RandomState(42)
    rows = []
    dates = pd.date_range(end=date.today(), periods=periods, freq="ME")
    for i, d in enumerate(dates):
        for indicator, base in base_vals.items():
            noise = rs.normal(0, 0.15)
            trend = 0.02 * i * (1 if base >= 0 else -1)
            rows.append({"date": d, "指标": indicator, "值": base + trend + noise})
    result = pd.DataFrame(rows)
    _cache_set("macro_history", result)
    return result


def fetch_lpr() -> pd.DataFrame:
    """获取LPR利率（1Y / 5Y以上）"""
    hit, data = _cache_get("lpr")
    if hit:
        return data
    df = _try_akshare(lambda ak: ak.macro_china_lpr())
    if df is not None and not df.empty:
        sorted_df = df.sort_values("TRADE_DATE")
        latest = sorted_df.iloc[-1]
        prev = sorted_df.iloc[-2] if len(sorted_df) >= 2 else None
        result = pd.DataFrame({
            "期限": ["1Y", "5Y以上"],
            "LPR": [latest["LPR1Y"], latest["LPR5Y"]],
            "LPR_上期": [prev["LPR1Y"] if prev is not None else None,
                       prev["LPR5Y"] if prev is not None else None],
        })
        _cache_set("lpr", result)
        return result
    result = pd.DataFrame({
        "期限": ["1Y", "5Y以上"],
        "LPR": [3.00, 3.50],
    })
    _cache_set("lpr", result)
    return result


# ── DR 利率 ─────────────────────────────────────────────

def fetch_dr() -> pd.DataFrame:
    """获取存款类机构质押式回购利率（DR系列）"""
    hit, data = _cache_get("dr")
    if hit:
        return data
    try:
        dr_df = _try_akshare(lambda ak: ak.repo_rate_query(symbol="回购定盘利率"))
        if dr_df is not None and not dr_df.empty:
            latest = dr_df.sort_values("date").iloc[-1]
            rows = [
                {"品种": "DR001", "利率": latest["FR001"], "说明": "隔夜回购（回购定盘利率）"},
                {"品种": "DR007", "利率": latest["FR007"], "说明": "7天回购（回购定盘利率）"},
                {"品种": "DR014", "利率": latest["FR014"], "说明": "14天回购（回购定盘利率）"},
            ]
            fdr_df = _try_akshare(lambda ak: ak.repo_rate_query(symbol="银银间回购定盘利率"))
            if fdr_df is not None and not fdr_df.empty:
                latest_fdr = fdr_df.sort_values("date").iloc[-1]
                rows.append({"品种": "FDR001", "利率": latest_fdr["FDR001"], "说明": "银银间隔夜回购定盘利率"})
                rows.append({"品种": "FDR007", "利率": latest_fdr["FDR007"], "说明": "银银间7天回购定盘利率"})
            shibor = _try_akshare(lambda ak: ak.macro_china_shibor_all())
            if shibor is not None and not shibor.empty:
                latest_sh = shibor.sort_values("日期").iloc[-1]
                rows.append({"品种": "SHIBOR1M", "利率": latest_sh.get("1M-定价"), "说明": "1个月SHIBOR"})
                rows.append({"品种": "SHIBOR3M", "利率": latest_sh.get("3M-定价"), "说明": "3个月SHIBOR"})
                rows.append({"品种": "SHIBOR1Y", "利率": latest_sh.get("1Y-定价"), "说明": "1年期SHIBOR"})
            result = pd.DataFrame(rows)
            result = result.dropna(subset=["利率"])
            if not result.empty:
                _cache_set("dr", result)
                return result
    except Exception:
        pass
    result = pd.DataFrame({
        "品种": ["DR001", "DR007", "DR014", "DR021", "DR1M", "DR3M", "DR6M", "DR1Y"],
        "利率": [1.65, 1.80, 1.95, 2.05, 2.15, 2.25, 2.30, 2.38],
        "说明": [
            "隔夜回购", "7天回购（政策目标）", "14天回购",
            "21天回购", "1个月回购", "3个月回购",
            "6个月回购", "1年期回购",
        ],
    })
    _cache_set("dr", result)
    return result


# ── 债券行情数据（实时比较） ────────────────────────────────

_SAMPLE_BOND_SPOT = pd.DataFrame({
    "债券简称": [
        "24国债01", "24国债02", "24国债05", "23国债10", "23国债25",
        "26附息国债10", "26超长特别国债02", "25超长特别国债02",
        "24国开05", "25国开10", "26国开05", "23国开08", "25国开20",
        "24农发30", "25农发30", "25农发15", "25农发25",
        "24进出口01", "24进出口02", "23进出口10",
        "25工商银行CD228", "26工商银行CD113", "26江苏银行CD106",
        "25平安银行绿债01BC", "24平安银行小微债01",
        "26德银股份债01B", "25电网MTN001", "26恒健SCP001",
        "24中石集MTN002", "26象屿MTN004",
        "23福建债16", "23上海债22", "26湖南21", "26安徽债51",
        "25海南农垦SCP001", "26京国资MTN006", "26皖交控SCP001",
    ],
    "成交净价": [
        102.35, 101.88, 106.37, 103.12, 97.45,
        99.86, 99.36, 93.03,
        106.37, 100.10, 101.21, 102.07, 100.59,
        102.38, 100.14, 100.22, 100.59,
        101.25, 100.78, 100.15,
        98.42, 98.53, 98.90,
        100.05, 100.22,
        100.35, 99.50, 100.10,
        99.80, 99.65,
        103.50, 103.20, 102.80, 102.90,
        100.55, 99.40, 100.30,
    ],
    "最新收益率": [
        1.62, 1.68, 1.72, 1.95, 2.35,
        1.74, 2.23, 2.21,
        1.72, 1.79, 1.78, 1.42, 1.80,
        1.78, 1.80, 1.53, 1.54,
        1.70, 1.75, 1.88,
        1.44, 1.49, 1.49,
        1.95, 2.05,
        2.35, 1.88, 1.82,
        1.92, 2.10,
        2.20, 2.15, 2.15, 2.18,
        1.85, 1.95, 1.88,
    ],
    "涨跌": [
        0.03, -0.02, 0.45, 0.12, -0.08,
        -0.32, 0.05, 0.90,
        0.45, -0.41, -0.90, 0.15, 1.00,
        0.25, 0.05, 1.00, 1.00,
        0.15, 0.10, 0.08,
        -0.04, 0.25, -0.25,
        0.30, 0.20,
        0.05, 0.10, 0.15,
        -0.05, -0.10,
        0.25, 0.20, 0.18, 0.22,
        0.30, 0.15, 0.20,
    ],
    "加权收益率": [
        1.618, 1.685, 1.719, 1.948, 2.355,
        1.735, 2.228, 2.203,
        1.719, 1.787, 1.787, 1.425, 1.804,
        1.774, 1.798, 1.529, 1.540,
        1.702, 1.748, 1.882,
        1.445, 1.495, 1.488,
        1.948, 2.052,
        2.348, 1.882, 1.822,
        1.922, 2.102,
        2.198, 2.152, 2.148, 2.182,
        1.852, 1.948, 1.882,
    ],
})


def _classify_bond_type(name: str) -> str:
    """从债券简称中识别债券类型"""
    if not isinstance(name, str):
        return "其他"
    if "国债" in name:
        return "国债"
    if "国开" in name:
        return "国开债"
    if "农发" in name:
        return "农发债"
    if "进出" in name:
        return "进出口债"
    if "CD" in name or "存单" in name:
        return "同业存单"
    if "铁道" in name or "铁路" in name:
        return "铁道债"
    if "地方" in name or "专项" in name or "一般债" in name:
        return "地方债"
    if "二级" in name:
        return "二级资本债"
    if "永续" in name:
        return "永续债"
    if "商业银行" in name:
        return "商业银行债"
    if "租赁" in name:
        return "金融租赁债"
    if "绿色" in name:
        return "绿色债"
    if "证券" in name or any(b in name for b in ["中信", "中金", "国信", "招商"]):
        if "债" in name:
            return "证券公司债"
    # 检查银行同名存单
    for bank in ["工商", "建设", "农业", "中国", "交通", "邮储", "招商", "兴业",
                  "浦发", "民生", "中信", "光大", "平安", "华夏", "广发", "浙商",
                  "渤海", "恒丰", "江苏", "上海", "南京", "宁波", "杭州", "北京"]:
        if bank in name and "CD" in name:
            return "同业存单"
    return "其他"


def fetch_bond_spot_data() -> pd.DataFrame:
    """获取债券行情数据（成交净价、收益率等），用于债券比较系统"""
    hit, data = _cache_get("bond_spot")
    if hit:
        return data
    df = _try_akshare(lambda ak: ak.bond_spot_deal())
    if df is not None and not df.empty:
        df = df.copy()
        if "交易量" in df.columns and df["交易量"].isna().all():
            df = df.drop(columns=["交易量"])
        df["债券类型"] = df["债券简称"].apply(_classify_bond_type)
        _cache_set("bond_spot", df)
        return df
    # fallback 样本
    sample = _SAMPLE_BOND_SPOT.copy()
    sample["债券类型"] = sample["债券简称"].apply(_classify_bond_type)
    _cache_set("bond_spot", sample)
    return sample


# ── 债券基金数据 ─────────────────────────────────────────────

_SAMPLE_BOND_FUND_RANK = pd.DataFrame({
    "基金代码": ["001045", "006030", "110017", "000032", "000015",
                 "519680", "003860", "070009", "007195", "002215",
                 "000024", "000028", "161603", "100072", "485111",
                 "001061", "005423", "006381", "001512", "007233"],
    "基金简称": ["华夏可转债增强债券A", "南方昌元可转债债券A", "易方达增强回报债券A",
                 "易方达信用债债券A", "华夏纯债债券A",
                 "交银增利债券A", "招商招旭纯债A", "嘉实超短债债券C",
                 "博时富悦纯债A", "招商安益债券A",
                 "大摩双利增强债券A", "华富安鑫债券A", "融通债券AB",
                 "富国强回报债券A", "工银瑞信双利债券A",
                 "华夏海外收益债券A", "创金合信信用红利债券A",
                 "国寿安保中债1-3年国开债A", "易方达中债新综指A", "金鹰元盛债券E"],
    "基金类型": ["债券型-混合二级", "债券型-混合二级", "债券型-混合一级",
                 "债券型-信用债", "债券型-长债",
                 "债券型-混合一级", "债券型-中短债", "债券型-中短债",
                 "债券型-长债", "债券型-混合二级",
                 "债券型-混合一级", "债券型-混合二级", "债券型-长债",
                 "债券型-信用债", "债券型-混合一级",
                 "QDII-纯债", "债券型-信用债",
                 "债券型-利率债", "债券型-长债", "债券型-混合二级"],
    "单位净值": [2.3584, 2.3334, 2.0130, 1.3230, 1.1850,
                 1.0880, 1.0650, 1.0580, 1.0450, 1.0380,
                 1.3280, 1.1520, 1.1250, 1.3880, 1.6650,
                 1.3120, 1.0850, 1.0220, 1.0680, 1.1280],
    "累计净值": [2.3584, 2.3534, 2.2130, 1.5230, 1.3850,
                 1.6280, 1.1550, 1.2480, 1.1150, 1.0980,
                 1.5680, 1.3220, 1.5150, 1.5880, 1.8950,
                 1.4720, 1.1150, 1.0720, 1.1580, 1.4280],
    "日增长率": [-2.59, -2.02, 0.12, -0.05, 0.03,
                 0.02, 0.01, 0.02, 0.04, -0.08,
                 0.05, 0.15, 0.03, -0.02, 0.08,
                 0.25, 0.06, -0.01, 0.02, 0.10],
    "近1月": [12.14, 0.25, 1.05, 0.45, 0.32,
              0.28, 0.15, 0.18, 0.35, 0.55,
              0.42, 1.25, 0.33, 0.48, 0.52,
              1.85, 0.62, 0.28, 0.38, 0.72],
    "近3月": [38.59, 19.29, 2.18, 1.32, 0.98,
              0.85, 0.52, 0.55, 1.05, 1.68,
              1.22, 3.55, 1.08, 1.42, 1.55,
              4.28, 1.85, 0.82, 1.12, 2.15],
    "近1年": [77.68, 65.31, 6.08, 4.85, 3.72,
              3.55, 2.68, 2.72, 3.65, 5.12,
              4.08, 8.25, 3.88, 4.52, 4.85,
              10.25, 5.15, 3.12, 3.88, 6.35],
    "近3年": [67.50, 54.36, 18.25, 13.85, 10.68,
              10.15, 8.85, 8.92, 11.05, 15.25,
              12.88, 22.35, 11.55, 13.88, 14.25,
              28.55, 15.55, 9.85, 11.25, 18.55],
    "手续费": ["0.08%", "0.08%", "0.08%", "0.08%", "0.00%",
               "0.08%", "0.04%", "0.00%", "0.08%", "0.08%",
               "0.08%", "0.08%", "0.08%", "0.08%", "0.08%",
               "0.12%", "0.08%", "0.06%", "0.08%", "0.08%"],
})

_SAMPLE_FUND_NAV = pd.DataFrame({
    "净值日期": pd.date_range(end="2026-06-23", periods=60, freq="D"),
    "单位净值": [round(1.0 + i * 0.003 + np.random.normal(0, 0.005), 4) for i in range(60)],
    "日增长率": [round(np.random.normal(0.02, 0.15), 2) for _ in range(60)],
})


def fetch_bond_fund_rank() -> pd.DataFrame:
    """获取债券型基金排名数据（含基金类型细分）"""
    hit, data = _cache_get("bond_fund_rank")
    if hit:
        return data
    df = _try_akshare(lambda ak: ak.fund_open_fund_rank_em(symbol="债券型"))
    if df is not None and not df.empty:
        # 合并基金类型
        types_df = _try_akshare(lambda ak: ak.fund_name_em())
        if types_df is not None and not types_df.empty:
            types_df = types_df[["基金代码", "基金类型"]]
            df = df.merge(types_df, on="基金代码", how="left")
        _cache_set("bond_fund_rank", df)
        return df
    result = _SAMPLE_BOND_FUND_RANK.copy()
    _cache_set("bond_fund_rank", result)
    return result


def fetch_fund_nav_history(symbol: str) -> pd.DataFrame:
    """获取单只基金历史净值走势"""
    df = _try_akshare(lambda ak: ak.fund_open_fund_info_em(
        symbol=symbol, indicator="单位净值走势", period="成立来",
    ))
    if df is not None and not df.empty:
        return df
    # fallback 样本
    nav = _SAMPLE_FUND_NAV.copy()
    nav["净值日期"] = nav["净值日期"].dt.strftime("%Y-%m-%d")
    return nav


def fetch_fund_overview(symbol: str) -> dict:
    """获取基金概况（成立日期、规模、基金经理等）"""
    for name in ("fund_info_em", "fund_overview_em"):
        df = _try_akshare(lambda ak, n=name: getattr(ak, n)(symbol=symbol))
        if df is not None and not df.empty:
            return df.iloc[0].to_dict()
    return {}


# ── 央行资产负债表数据 ──────────────────────────────────────────

_SAMPLE_CB_BALANCE = pd.DataFrame({
    "统计时间": ["2026.5", "2026.4", "2026.3", "2026.2", "2026.1"],
    "国外资产": [230257.91, 229293.34, 228260.72, 227529.92, 226843.32],
    "外汇": [216306.85, 215381.08, 214425.31, 213763.92, 212922.61],
    "对其他存款性公司债权": [203265.26, 208060.02, 215879.70, 224724.13, 216858.88],
    "对政府债权": [22346.47, 22519.40, 22615.59, 22830.33, 22556.59],
    "储备货币": [391223.72, 398320.18, 408745.66, 408642.86, 395255.08],
    "政府存款": [60155.26, 55655.12, 50420.37, 58967.42, 65132.30],
    "债券": [2400.0, 2400.0, 2400.0, 2400.0, 2400.0],
    "总资产": [483806.92, 486327.50, 491398.71, 499862.79, 493189.91],
    "总负债": [483806.92, 486327.50, 491398.71, 499862.79, 493189.91],
})


def fetch_central_bank_balance() -> pd.DataFrame:
    """获取央行货币当局资产负债表"""
    hit, data = _cache_get("central_bank_balance")
    if hit:
        return data
    df = _try_akshare(lambda ak: ak.macro_china_central_bank_balance())
    if df is not None and not df.empty:
        _cache_set("central_bank_balance", df)
        return df
    result = _SAMPLE_CB_BALANCE.copy()
    _cache_set("central_bank_balance", result)
    return result


