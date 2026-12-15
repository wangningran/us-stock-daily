"""把回测结果整理成表格。"""
from __future__ import annotations

import numpy as np
import pandas as pd

from config import Config


def metrics(name: str, daily: pd.DataFrame, df: pd.DataFrame, cfg: Config, start) -> dict:
    d = daily.loc[start:]
    eq = d["equity"]
    days = (eq.index[-1] - eq.index[0]).days or 1
    r = eq.pct_change().dropna()
    rf = (df["aave_apy"].loc[r.index] / 365)
    ex = r - rf
    tr = eq.iloc[-1] / eq.iloc[0] - 1
    dd = eq / eq.cummax() - 1
    c0 = d.iloc[0]
    pnl = eq.iloc[-1] - eq.iloc[0]
    funding = d["cum_funding"].iloc[-1] - c0["cum_funding"]
    staking = d["cum_staking"].iloc[-1] - c0["cum_staking"]
    fees = d["cum_fees"].iloc[-1] - c0["cum_fees"]
    idle = d["cum_idle"].iloc[-1] - c0["cum_idle"]
    acts = d["action"]
    cap0 = eq.iloc[0]
    return {
        "场景": name,
        "年化收益": (1 + tr) ** (365 / days) - 1,
        "总收益": tr,
        "年化波动": r.std() * np.sqrt(365),
        "Sharpe(超额 vs Aave)": ex.mean() / ex.std() * np.sqrt(365) if ex.std() > 0 else np.nan,
        "最大回撤": dd.min(),
        "持仓天数占比": (d["state"] != "OUT").mean(),
        "入场次数": int((acts == "ENTER").sum()),
        "退出次数": int(acts.isin(["EXIT", "QUEUE", "LIQUIDATED"]).sum()),
        "再平衡次数": int((acts == "REBALANCE").sum()),
        "爆仓次数": int((acts == "LIQUIDATED").sum()),
        "被迫卖stETH($)": daily.attrs.get("forced_sales_usd", 0.0),
        "funding收入/本金": funding / cap0,
        "质押收入/本金": staking / cap0,
        "闲置资金收益/本金": idle / cap0,
        "手续费/本金": -fees / cap0,
        "价格&基差/本金": (pnl - funding - staking - idle + fees) / cap0,
        "最低保证金率": d["margin_ratio"].min(),
    }


def benchmark_row(name: str, apy: pd.Series, start) -> dict:
    a = apy.loc[start:]
    idx = (1 + a / 365).cumprod()
    days = (a.index[-1] - a.index[0]).days or 1
    tr = idx.iloc[-1] / idx.iloc[0] - 1
    return {"场景": name, "年化收益": (1 + tr) ** (365 / days) - 1, "总收益": tr}


def funding_stats(df: pd.DataFrame, start) -> pd.DataFrame:
    d = df.loc[start:]
    out = {}
    for col, name in [("fund_bin", "Binance"), ("fund_hl", "Hyperliquid")]:
        ann = d[col] * 365
        out[name] = {
            "平均年化": ann.mean(), "中位数": ann.median(),
            "负 funding 天数占比": (ann < 0).mean(),
            "3日均最低": ann.rolling(3).mean().min(), "3日均最高": ann.rolling(3).mean().max(),
        }
    sp = (d["fund_hl"] - d["fund_bin"]) * 365
    out["HL − Binance"] = {"平均年化": sp.mean(), "中位数": sp.median(),
                           "负 funding 天数占比": (sp < 0).mean(),
                           "3日均最低": sp.rolling(3).mean().min(), "3日均最高": sp.rolling(3).mean().max()}
    t = pd.DataFrame(out).T
    t["两家日相关性"] = [d["fund_bin"].corr(d["fund_hl"])] * len(t)
    return t


def quarterly(df: pd.DataFrame, start) -> pd.DataFrame:
    d = df.loc[start:].copy()
    q = pd.DataFrame({
        "ETH 季末价": d["eth_close"].resample("QE").last(),
        "ETH 季度涨跌": d["eth_close"].resample("QE").last() / d["eth_close"].resample("QE").first() - 1,
        "Binance funding 年化": (d["fund_bin"] * 365).resample("QE").mean(),
        "HL funding 年化": (d["fund_hl"] * 365).resample("QE").mean(),
        "stETH APY": d["steth_apy"].resample("QE").mean(),
        "Aave USDC": d["aave_apy"].resample("QE").mean(),
        "sUSDe": d["susde_apy"].resample("QE").mean(),
        "stETH 最大折价": (1 - d["steth_peg"]).resample("QE").max(),
    })
    q.index = [f"{i.year}Q{i.quarter}" for i in q.index]
    return q


def fmt(t: pd.DataFrame) -> pd.DataFrame:
    """百分比列转成字符串，便于看。"""
    t = t.copy()
    for c in t.columns:
        if t[c].dtype.kind not in "fi":
            continue
        if c.endswith("次数"):
            t[c] = t[c].map(lambda v: "" if pd.isna(v) else f"{v:.0f}")
        elif "$" in c or c.endswith("季末价"):
            t[c] = t[c].map(lambda v: "" if pd.isna(v) else f"{v:,.0f}")
        elif "Sharpe" in c or "相关" in c:
            t[c] = t[c].map(lambda v: "" if pd.isna(v) else f"{v:.2f}")
        else:
            t[c] = t[c].map(lambda v: "" if pd.isna(v) else f"{v:.2%}")
    return t


def to_md(t: pd.DataFrame, index=True) -> str:
    try:
        return t.to_markdown(index=index)
    except ImportError:
        return t.to_string(index=index)
