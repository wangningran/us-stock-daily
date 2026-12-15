"""Turn backtest results into tables."""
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
        "Scenario": name,
        "Ann. return": (1 + tr) ** (365 / days) - 1,
        "Total return": tr,
        "Ann. vol": r.std() * np.sqrt(365),
        "Sharpe (excess vs Aave)": ex.mean() / ex.std() * np.sqrt(365) if ex.std() > 0 else np.nan,
        "Max drawdown": dd.min(),
        "Time in market": (d["state"] != "OUT").mean(),
        "Entries (count)": int((acts == "ENTER").sum()),
        "Exits (count)": int(acts.isin(["EXIT", "QUEUE", "LIQUIDATED"]).sum()),
        "Rebalances (count)": int((acts == "REBALANCE").sum()),
        "Liquidations (count)": int((acts == "LIQUIDATED").sum()),
        "Forced stETH sales ($)": daily.attrs.get("forced_sales_usd", 0.0),
        "Funding / capital": funding / cap0,
        "Staking / capital": staking / cap0,
        "Idle yield / capital": idle / cap0,
        "Fees / capital": -fees / cap0,
        "Price & basis / capital": (pnl - funding - staking - idle + fees) / cap0,
        "Min margin ratio": d["margin_ratio"].min(),
    }


def benchmark_row(name: str, apy: pd.Series, start) -> dict:
    a = apy.loc[start:]
    idx = (1 + a / 365).cumprod()
    days = (a.index[-1] - a.index[0]).days or 1
    tr = idx.iloc[-1] / idx.iloc[0] - 1
    return {"Scenario": name, "Ann. return": (1 + tr) ** (365 / days) - 1, "Total return": tr}


def price_benchmark_row(name: str, price: pd.Series, start) -> dict:
    """Benchmark from an actual token price (what a holder really earned), not a published APY."""
    p = price.loc[start:]
    days = (p.index[-1] - p.index[0]).days or 1
    tr = p.iloc[-1] / p.iloc[0] - 1
    r = p.pct_change().dropna()
    return {"Scenario": name, "Ann. return": (1 + tr) ** (365 / days) - 1, "Total return": tr,
            "Ann. vol": r.std() * np.sqrt(365), "Max drawdown": (p / p.cummax() - 1).min()}


def funding_stats(df: pd.DataFrame, start) -> pd.DataFrame:
    d = df.loc[start:]
    out = {}
    for col, name in [("fund_bin", "Binance"), ("fund_hl", "Hyperliquid")]:
        ann = d[col] * 365
        out[name] = {
            "Mean (ann.)": ann.mean(), "Median": ann.median(),
            "Share of negative days": (ann < 0).mean(),
            "Min 3d avg": ann.rolling(3).mean().min(), "Max 3d avg": ann.rolling(3).mean().max(),
        }
    sp = (d["fund_hl"] - d["fund_bin"]) * 365
    out["HL − Binance"] = {"Mean (ann.)": sp.mean(), "Median": sp.median(),
                           "Share of negative days": (sp < 0).mean(),
                           "Min 3d avg": sp.rolling(3).mean().min(), "Max 3d avg": sp.rolling(3).mean().max()}
    t = pd.DataFrame(out).T
    t["Daily correlation (Bin vs HL)"] = [d["fund_bin"].corr(d["fund_hl"])] * len(t)
    return t


def quarterly(df: pd.DataFrame, start) -> pd.DataFrame:
    d = df.loc[start:].copy()
    q = pd.DataFrame({
        "ETH quarter-end price ($)": d["eth_close"].resample("QE").last(),
        "ETH quarterly change": d["eth_close"].resample("QE").last() / d["eth_close"].resample("QE").first() - 1,
        "Binance funding (ann.)": (d["fund_bin"] * 365).resample("QE").mean(),
        "HL funding (ann.)": (d["fund_hl"] * 365).resample("QE").mean(),
        "stETH APY": d["steth_apy"].resample("QE").mean(),
        "Aave USDC": d["aave_apy"].resample("QE").mean(),
        "sUSDe": d["susde_apy"].resample("QE").mean(),
        "Max stETH discount": (1 - d["steth_peg"]).resample("QE").max(),
    })
    q.index = [f"{i.year}Q{i.quarter}" for i in q.index]
    return q


def fmt(t: pd.DataFrame) -> pd.DataFrame:
    """Format columns for display: counts, dollars, ratios, percentages."""
    t = t.copy()
    for c in t.columns:
        if t[c].dtype.kind not in "fi":
            continue
        if c.endswith("(count)"):
            t[c] = t[c].map(lambda v: "" if pd.isna(v) else f"{v:.0f}")
        elif "($)" in c:
            t[c] = t[c].map(lambda v: "" if pd.isna(v) else f"{v:,.0f}")
        elif "Sharpe" in c or "correlation" in c:
            t[c] = t[c].map(lambda v: "" if pd.isna(v) else f"{v:.2f}")
        else:
            t[c] = t[c].map(lambda v: "" if pd.isna(v) else f"{v:.2%}")
    return t


def to_md(t: pd.DataFrame, index=True) -> str:
    try:
        return t.to_markdown(index=index)
    except ImportError:
        return t.to_string(index=index)
