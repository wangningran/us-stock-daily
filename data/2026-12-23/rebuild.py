"""当日补数脚本（只用于 2026-12-23，不改 pipeline.py）。

问题 1：雅虎日线缺少 2026-12-22 一整天（美股、指数、ETF、收益率、欧股），直接采集会把两天累计涨跌当成当日涨跌。
        处理：用 data/2026-12-22/facts.json 已归档的收盘价、涨跌幅、量比补回这一根 K 线。
问题 2：BZ=F、SI=F、HG=F、NG=F 在 12-23 换月，CL=F 在 12-22 换月。
        处理：改用当前主力合约自身的历史（同一合约前后比较）。

用法（仓库根目录）：python data/2026-12-23/rebuild.py pipeline
                    python data/2026-12-23/rebuild.py watchlist
"""
import json
import sys
from pathlib import Path

import pandas as pd
import yfinance as yf

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import pipeline as P  # noqa: E402

GAP, PREV = pd.Timestamp("2026-12-22"), pd.Timestamp("2026-12-21")
OLD = json.loads((ROOT / "data/2026-12-22/facts.json").read_text())["facts"]
ROLL = {"CL=F": "CLG27.NYM", "BZ=F": "BZH27.NYM", "SI=F": "SIH27.CMX", "HG=F": "HGH27.CMX", "NG=F": "NGG27.NYM"}
_dl = yf.download
filled, missing = set(), set()


def old(sym, field):
    f = OLD.get(P.fid(sym, field))
    return f["value"] if f and f["date"] == "2026-12-22" else None


def download(symbols, *a, **k):
    raw = _dl(symbols, *a, **k)
    if k.get("interval", "1d") != "1d" or not isinstance(raw.columns, pd.MultiIndex):
        return raw
    lv = 0 if raw.columns.names[0] == "Ticker" else 1
    key = lambda s, f: (s, f) if lv == 0 else (f, s)
    tz = raw.index.tz
    ts = lambda d: d.tz_localize(tz) if tz else d
    syms = list(raw.columns.get_level_values(lv).unique())
    if ts(PREV) in raw.index and ts(GAP) not in raw.index:
        raw.loc[ts(GAP)] = float("nan")
        raw = raw.sort_index()
    roll = {s: c for s, c in ROLL.items() if s in syms}
    if roll:
        alt = _dl(list(roll.values()), *a, **k)
        alv = 0 if alt.columns.names[0] == "Ticker" else 1
        for s, c in roll.items():
            for f in ("Open", "High", "Low", "Close", "Volume"):
                raw[key(s, f)] = alt[(c, f) if alv == 0 else (f, c)].reindex(raw.index)
    if ts(GAP) not in raw.index:
        return raw
    for s in syms:
        close = raw[key(s, "Close")]
        if not pd.isna(close.loc[ts(GAP)]) or s.endswith(("=F", "=X", "-USD")):
            continue
        prev = close.loc[:ts(PREV)].dropna()
        if prev.empty or prev.index[-1] != ts(PREV):
            continue
        c, chg = old(s, "close"), old(s, "chg_pct")
        if c is None and chg is not None:
            c = prev.iloc[-1] * (1 + chg / 100)
        if c is None:
            missing.add(s)
            continue
        hi, lo = old(s, "high_pct"), old(s, "low_pct")
        vals = {"Close": c, "Open": c,
                "High": prev.iloc[-1] * (1 + hi / 100) if hi is not None else c,
                "Low": prev.iloc[-1] * (1 + lo / 100) if lo is not None else c}
        vr = old(s, "vol_ratio")
        v = raw[key(s, "Volume")]
        if vr is not None:
            vals["Volume"] = vr * v.loc[:ts(PREV)].dropna().tail(20).mean()
        for f, x in vals.items():
            raw.loc[ts(GAP), key(s, f)] = x
        filled.add(s)
    return raw


yf.download = download

if sys.argv[1] == "pipeline":
    out = P.build("2026-12-23")
    p = out / "facts.json"
    F = json.loads(p.read_text())
    for s, c in ROLL.items():
        for f in F["facts"].values():
            if f["symbol"] == s:
                f["label"] += f"（固定合约 {c}）"
                f["url"] = f"https://finance.yahoo.com/quote/{c}/history"
    p.write_text(json.dumps(F, ensure_ascii=False, indent=1))
else:
    import watchlist as WL
    snap = WL.update(ROOT / "data/2026-12-23")
    print(json.dumps(snap["review"], ensure_ascii=False, default=str)[:3500], snap["warnings"])
print("补回 12-22：", len(filled), "未能补：", sorted(missing))
