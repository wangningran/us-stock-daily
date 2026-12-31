"""当日补数脚本（只用于 2026-12-31，不改 pipeline.py），由 data/2026-12-30/rebuild.py 改来。

问题：雅虎连续合约 BZ=F、SI=F、HG=F、NG=F 的当日价是新主力合约，历史价仍是旧合约，涨跌幅混入合约价差
     （具体数值见同目录 issues.md）。处理：改用固定合约自身的历史。

用法（仓库根目录）：python data/2026-12-31/rebuild.py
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

DAY = "2026-12-31"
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
        assert {pd.Timestamp("2026-12-29"), pd.Timestamp("2026-12-30"), pd.Timestamp(DAY)} <= set(days)
        for s, d in out.items():
            gap = [x.strftime("%m-%d") for x in days if x not in d.index]
            if gap:
                print("缺交易日：", s, gap)
    return out


P.download = download
# 年末最后一个交易日：小时线只取 1 年时，1 月 1 日之前没有数据，gold 模块算年内涨跌幅会报错；改取 2 年
_yfd = yf.download


def yfd(*a, **k):
    if k.get("interval") == "1h" and k.get("period") == "1y":
        k["period"] = "2y"
    return _yfd(*a, **k)


yf.download = yfd
out = P.build(DAY)
p = out / "facts.json"
F = json.loads(p.read_text())
for s, c in ROLL.items():
    for f in F["facts"].values():
        if f["symbol"] == s:
            f["label"] += f"（固定合约 {c}）"
            f["url"] = f"https://finance.yahoo.com/quote/{c}/history"
p.write_text(json.dumps(F, ensure_ascii=False, indent=1))
# 与昨天归档核对：昨天的当日涨跌应等于今天的前一交易日涨跌
old = json.loads((ROOT / "data/2026-12-30/facts.json").read_text())["facts"]
for k, v in F["facts"].items():
    if k.endswith(".prev_chg_pct") and v["date"] == "2026-12-30":
        o = old.get(k.replace("prev_chg_pct", "chg_pct"))
        if o and o["date"] == v["date"] and abs(o["value"] - v["value"]) > 0.05:
            print("与归档不符：", k, round(o["value"], 2), round(v["value"], 2))
