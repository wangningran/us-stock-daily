"""当日补数脚本（只用于 2026-12-24，不改 pipeline.py）。

问题 1：BZ=F、SI=F、HG=F、NG=F 的雅虎连续合约在 12-24 换月（CL=F 在 12-22），直接计算会混入合约价差。
        处理：改用当前主力合约自身的历史（同一合约前后比较）。
问题 2：首次采集漏了 GC=F（接口限流），黄金模块为空。处理：漏掉的代码重取一次。
问题 3：今天美股 13:00 提前收盘，而外汇、加密资产取 16:00 报价。处理：另加 BTC_USD.chg13_pct（13:00 对前一交易日 16:00）。

用法（仓库根目录）：python data/2026-12-24/rebuild.py
"""
import json
import sys
import time
from pathlib import Path

import pandas as pd
import yfinance as yf

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import pipeline as P  # noqa: E402

DAY = "2026-12-24"
ROLL = {"CL=F": "CLG27.NYM", "BZ=F": "BZH27.NYM", "SI=F": "SIH27.CMX", "HG=F": "HGH27.CMX", "NG=F": "NGG27.NYM"}
_dl = P.download


def download(symbols, period="2y"):
    out = _dl(symbols, period)
    for _ in range(3):
        miss = [s for s in symbols if s not in out]
        if not miss:
            break
        print("重取：", miss)
        time.sleep(3)
        out.update(_dl(miss, period))
    print("仍缺：", [s for s in symbols if s not in out])
    roll = {s: c for s, c in ROLL.items() if s in symbols}
    alt = _dl(list(roll.values()), period) if roll else {}
    for s, c in roll.items():
        out[s] = alt[c]          # 取不到就报错，不退回连续合约
    # 缺口检查：最近 5 个美股交易日，美股品种都应有数据
    if "^GSPC" in out:
        days = out["^GSPC"].index[-5:]
        assert {pd.Timestamp("2026-12-22"), pd.Timestamp("2026-12-23"), pd.Timestamp(DAY)} <= set(days)
        for s, d in out.items():
            gap = [x.strftime("%m-%d") for x in days if x not in d.index]
            if gap:
                print("缺交易日：", s, gap)
    return out


P.download = download
out = P.build(DAY)
p = out / "facts.json"
F = json.loads(p.read_text())
for s, c in ROLL.items():
    for f in F["facts"].values():
        if f["symbol"] == s:
            f["label"] += f"（固定合约 {c}）"
            f["url"] = f"https://finance.yahoo.com/quote/{c}/history"
h = yf.download("BTC-USD", period="5d", interval="1h", progress=False, auto_adjust=False)["Close"].squeeze().dropna()
h.index = h.index.tz_convert("America/New_York")
now, prev = h.loc["2026-12-24 12:00:00-05:00"], h.loc["2026-12-23 15:00:00-05:00"]
F["facts"]["BTC_USD.chg13_pct"] = {**F["facts"]["BTC_USD.chg_pct"], "id": "BTC_USD.chg13_pct",
                                    "label": "比特币涨跌幅（12-24 美东 13:00 对 12-23 美东 16:00）", "value": round((now / prev - 1) * 100, 6)}
p.write_text(json.dumps(F, ensure_ascii=False, indent=1))
# 与昨天归档核对：昨天的当日涨跌应等于今天的前一交易日涨跌
old = json.loads((ROOT / "data/2026-12-23/facts.json").read_text())["facts"]
for k, v in F["facts"].items():
    if k.endswith(".prev_chg_pct") and v["date"] == "2026-12-23":
        o = old.get(k.replace("prev_chg_pct", "chg_pct"))
        if o and o["date"] == v["date"] and abs(o["value"] - v["value"]) > 0.05:
            print("与归档不符：", k, round(o["value"], 2), round(v["value"], 2))
