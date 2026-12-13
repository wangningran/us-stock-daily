"""第 1 层 + 第 2 层：采集行情 → 事实库 → 规则分析。

用法：
    python pipeline.py                # 自动选最近一个已收盘交易日
    python pipeline.py --date 2026-12-09

输出（data/<日期>/）：
    facts.json     事实库：每条事实有 id、数值、单位、来源、取数时间
    analysis.json  分析结果：只引用事实 id，不直接写数字
"""
from __future__ import annotations

import argparse
import json
import math
import warnings
from datetime import datetime, time, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import pandas as pd
import yfinance as yf

import config as C

warnings.filterwarnings("ignore")
ET = ZoneInfo("America/New_York")
ROOT = Path(__file__).parent


# ---------------------------------------------------------------- 事实库
class FactStore:
    def __init__(self, asof: str):
        self.asof = asof
        self.fetched_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
        self.facts: dict[str, dict] = {}

    def add(self, fid: str, label: str, value: float, unit: str, symbol: str, date: str, decimals: int = 2,
            source: str | None = None, url: str | None = None):
        if value is None or (isinstance(value, float) and math.isnan(value)):
            return None
        self.facts[fid] = {
            "id": fid,
            "label": label,
            "value": round(float(value), 6),
            "unit": unit,           # pct | pp | bp | pts | usd | x | level | count
            "decimals": decimals,
            "symbol": symbol,
            "date": date,
            "source": source or C.SOURCE_NAME,
            "url": url or C.SOURCE_URL.format(symbol=symbol),
            "fetched_at": self.fetched_at,
        }
        return fid

    def dump(self, path: Path):
        path.write_text(json.dumps({"asof": self.asof, "fetched_at": self.fetched_at,
                                    "facts": self.facts}, ensure_ascii=False, indent=1))


def fid(symbol: str, field: str) -> str:
    clean = symbol.replace("^", "").replace("=", "").replace(".", "_").replace("-", "_")
    return f"{clean}.{field}"


# ---------------------------------------------------------------- 采集
def download(symbols: list[str], period: str = "2y") -> dict[str, pd.DataFrame]:
    raw = yf.download(symbols, period=period, group_by="ticker", auto_adjust=False,
                      progress=False, threads=True)
    out = {}
    for s in symbols:
        try:
            df = raw[s].dropna(subset=["Close"])
        except KeyError:
            continue
        if len(df):
            df.index = pd.to_datetime(df.index).tz_localize(None).normalize()
            out[s] = df
    return out


def us_close_snapshot(symbols: list[str], sessions: pd.DatetimeIndex) -> dict[str, pd.DataFrame]:
    """外汇和加密资产 24 小时交易，雅虎日线按伦敦或 UTC 零点切日，和美股收盘对不上。
    这里改用小时线，取每个美股交易日美东 16:00 前最后一个报价，作为当天“收盘”。"""
    out = {}
    if not symbols:
        return out
    raw = yf.download(symbols, period="1y", interval="1h", group_by="ticker", auto_adjust=False,
                      progress=False, threads=True)
    for s in symbols:
        try:
            df = raw[s].dropna(subset=["Close"])
        except KeyError:
            continue
        if df.empty:
            continue
        idx = df.index.tz_convert(ET) if df.index.tz else df.index.tz_localize("UTC").tz_convert(ET)
        df = df.set_axis(idx)
        df = df[df.index.time < time(16, 0)]   # 小时线按开始时间标记：15:00 那根收在 16:00
        daily = df.groupby(df.index.date).agg({"Close": "last", "High": "max", "Low": "min", "Volume": "sum"})
        daily.index = pd.to_datetime(daily.index)
        daily = daily[daily.index.isin(sessions)]
        if len(daily) > 20:
            daily["Open"] = daily["Close"].shift(1)
            out[s] = daily
    return out


def last_closed_session(spx: pd.DataFrame) -> pd.Timestamp:
    """最近一个已收盘的美股交易日（收盘 16:00 ET 后再留 20 分钟让数据落定）。"""
    now = datetime.now(ET)
    last = spx.index[-1]
    if last.date() == now.date() and now.time() < time(16, 20):
        return spx.index[-2]
    return last


def bar(df: pd.DataFrame, day: pd.Timestamp):
    """取 <= day 的最后一根 K 线及其前一根；海外市场可能与美股日期不同。"""
    sub = df[df.index <= day]
    if len(sub) < 2:
        return None, None
    return sub.iloc[-1], sub.iloc[-2]


def period_facts(fs: "FactStore", df: pd.DataFrame, sym: str, name: str, day: pd.Timestamp) -> dict:
    """前一交易日涨跌、本周累计、本月累计。新闻里常引用这些数，事实库里有了就不必抄新闻。"""
    sub = df[df.index <= day].Close
    d = day.strftime("%Y-%m-%d")
    out = {}
    if len(sub) >= 3:
        out["prev_chg_pct"] = fs.add(fid(sym, "prev_chg_pct"), f"{name} 前一交易日涨跌幅",
                                     (sub.iloc[-2] / sub.iloc[-3] - 1) * 100, "pct", sym, sub.index[-2].strftime("%Y-%m-%d"))
    for key, label, start in (("wtd_pct", "本周累计涨跌幅", day - pd.Timedelta(days=day.weekday())),
                              ("mtd_pct", "本月累计涨跌幅", day.replace(day=1))):
        base = sub[sub.index < start]
        if len(base):
            out[key] = fs.add(fid(sym, key), f"{name} {label}", (sub.iloc[-1] / base.iloc[-1] - 1) * 100, "pct", sym, d)
    return out


def linked_facts(fs: "FactStore", data: dict, sym: str, name: str, day: pd.Timestamp) -> list[dict]:
    """联动标的当天涨跌，以及与该品种过去 60 个交易日日收益的相关系数。"""
    out = []
    src = data.get(f"{sym}@16", data[sym])          # 有 16:00 时点价格就用它，和美股同一时点
    base = src[src.index <= day].Close.pct_change()
    for t in C.LINKED.get(sym, []):
        if t not in data:
            continue
        df = data[t]
        cur, prev = bar(df, day)
        if cur is None:
            continue
        tn = C.LINKED_ETF.get(t) or C.STOCKS.get(t, (t,))[0] or C.SECTORS.get(t, t)
        tn = C.SECTORS.get(t, tn)
        r = df[df.index <= day].Close.pct_change()
        j = pd.concat([base, r], axis=1, keys=["a", "b"]).dropna().tail(60)
        d = cur.name.strftime("%Y-%m-%d")
        out.append({
            "symbol": t, "name": tn,
            "chg_pct": fs.add(fid(t, "chg_pct"), f"{tn} 涨跌幅", (cur.Close / prev.Close - 1) * 100, "pct", t, d),
            "corr60": fs.add(f"LINK.{fid(sym, fid(t, 'corr60'))}", f"{name} 与 {tn} 60 日相关系数",
                             j["a"].corr(j["b"]) if len(j) >= 40 else None, "corr", t, day.strftime("%Y-%m-%d")),
        })
        if t in C.LINKED_ETF:
            vol = df[df.index <= day].Volume
            out[-1]["vol_ratio"] = fs.add(fid(t, "vol_ratio"), f"{tn} 成交量 / 20 日均量",
                                          vol.iloc[-1] / vol.iloc[-21:-1].mean() if len(vol) > 21 else None, "x", t, d, 1)
            out[-1]["turnover"] = fs.add(fid(t, "turnover"), f"{tn} 成交额（不是资金净流入）",
                                         cur.Close * cur.Volume / 1e8, "usd_yi", t, d, 1)
    return out


def ratio_facts(fs: "FactStore", data: dict, day: pd.Timestamp) -> dict:
    """商品之间的比价：布伦特-WTI 价差、金银比、铜金比（经济预期的常用指标）。"""
    def last(s):
        if s not in data:
            return None
        cur, _ = bar(data[s], day)
        return None if cur is None else cur.Close
    ds = day.strftime("%Y-%m-%d")
    g, si, cu, wti, brent = (last(x) for x in ("GC=F", "SI=F", "HG=F", "CL=F", "BZ=F"))
    out = {}
    if brent and wti:
        out["brent_wti"] = fs.add("RATIO.brent_wti", "布伦特减 WTI 价差", brent - wti, "usd", "BZ=F", ds)
    if g and si:
        out["gold_silver"] = fs.add("RATIO.gold_silver", "金银比（黄金价格 / 白银价格）", g / si, "ratio", "GC=F", ds, 1)
    if g and cu:
        out["copper_gold"] = fs.add("RATIO.copper_gold", "铜金比 ×1000（铜价 / 金价）", cu / g * 1000, "ratio", "HG=F", ds, 3)
    return out


# ---------------------------------------------------------------- 分析
def build(day_arg: str | None, skip_existing: bool = False):
    all_syms = (list(C.INDICES) + list(C.SECTORS) + list(C.THEMES) + list(C.CROSS_ASSET)
                + list(C.GLOBAL) + list(C.STOCKS) + list(C.LINKED_ETF))
    data = download(all_syms)
    spx = data["^GSPC"]
    snap = [s for s, v in C.CROSS_ASSET.items() if v[2] in ("fx", "crypto") and s.endswith(("=X", "-USD"))]
    data.update(us_close_snapshot(snap, spx.index))
    # 黄金：雅虎日线是 13:30 的结算价；分析黄金和美元、美债、GLD 的关系时改用美东 16:00 的价格
    data.update({f"{k}@16": v for k, v in us_close_snapshot(["GC=F"], spx.index).items()})
    day = pd.Timestamp(day_arg) if day_arg else last_closed_session(spx)
    if day not in spx.index:
        raise SystemExit(f"{day.date()} 不是美股交易日，或数据尚未更新")
    ds = day.strftime("%Y-%m-%d")
    if skip_existing and (ROOT / "data" / ds / "report.html").exists():
        print(f"SKIP {ds}：日报已存在（休市日或重复运行）")
        return None
    fs = FactStore(ds)
    A: dict = {"date": ds, "weekday": "一二三四五六日"[day.weekday()]}

    def price_facts(sym, name, group):
        cur, prev = bar(data[sym], day)
        if cur is None:
            return None
        d = cur.name.strftime("%Y-%m-%d")
        chg = cur.Close / prev.Close - 1
        ids = {
            "close": fs.add(fid(sym, "close"), f"{name} 收盘", cur.Close, "level", sym, d),
            "chg_pct": fs.add(fid(sym, "chg_pct"), f"{name} 涨跌幅", chg * 100, "pct", sym, d),
            "low_pct": fs.add(fid(sym, "low_pct"), f"{name} 盘中最低相对前收", (cur.Low / prev.Close - 1) * 100, "pct", sym, d),
            "high_pct": fs.add(fid(sym, "high_pct"), f"{name} 盘中最高相对前收", (cur.High / prev.Close - 1) * 100, "pct", sym, d),
            **period_facts(fs, data[sym], sym, name, cur.name),
        }
        return {"symbol": sym, "name": name, "group": group, "date": d, "stale": d != ds, "chg": chg * 100, **ids}

    # 指数
    A["indices"] = [r for s, n in C.INDICES.items() if s in data and (r := price_facts(s, n, "index"))]

    # 板块 + 主题，按涨跌排序
    secs = [r for s, n in C.SECTORS.items() if s in data and (r := price_facts(s, n, "sector"))]
    A["sectors"] = sorted(secs, key=lambda r: -r["chg"])
    A["themes"] = [r for s, n in C.THEMES.items() if s in data and (r := price_facts(s, n, "theme"))]
    if len(A["themes"]) == 2:
        smh, igv = A["themes"]
        A["chip_vs_software"] = fs.add("SPREAD.SMH_IGV", "半导体减软件涨跌幅差", smh["chg"] - igv["chg"], "pp", "SMH", ds)
    A["sector_spread"] = fs.add("SPREAD.SECTOR", "最强与最弱板块涨跌幅差", secs and (A["sectors"][0]["chg"] - A["sectors"][-1]["chg"]), "pp", "XLK", ds)

    # 跨资产：利率、外汇、商品、加密资产
    xa = []
    for s, (n, kind, group, dec) in C.CROSS_ASSET.items():
        if s not in data:
            continue
        cur, prev = bar(data[s], day)
        if cur is None:
            continue
        d = cur.name.strftime("%Y-%m-%d")
        row = {"symbol": s, "name": n, "kind": kind, "group": group, "date": d, "stale": d != ds,
               "close": fs.add(fid(s, "close"), f"{n} 收盘", cur.Close, "pctlevel" if kind == "yield" else "level", s, d, dec)}
        if kind == "yield":
            row["chg"] = fs.add(fid(s, "chg_bp"), f"{n} 变动", (cur.Close - prev.Close) * 100, "bp", s, d, 1)
        else:
            row["chg"] = fs.add(fid(s, "chg_pct"), f"{n} 涨跌幅", (cur.Close / prev.Close - 1) * 100, "pct", s, d)
            row.update(period_facts(fs, data[s], s, n, cur.name))
            row["linked"] = linked_facts(fs, data, s, n, day)
        xa.append(row)
    A["cross_asset"] = xa
    A["ratios"] = ratio_facts(fs, data, day)
    # 美联储政策、宏观数据、黄金（macro.py）
    import macro
    for key, fn in (("fed", lambda: macro.fed_facts(fs, day)), ("macro", lambda: macro.macro_facts(fs, day)),
                    ("gold", lambda: macro.gold_facts(fs, data, day, bar))):
        try:
            A[key] = fn()
        except Exception as e:  # noqa: BLE001  单个模块失败不影响日报其余部分
            A[key] = {"errors": [f"{key}：{e}"]}
            print(f"[pipeline] ! {key} 模块失败：{e}")
    if "^TNX" in data and "^IRX" in data:
        t10, _ = bar(data["^TNX"], day)
        t3m, _ = bar(data["^IRX"], day)
        A["curve"] = fs.add("CURVE.10Y_3M", "10 年减 3 个月利差", (t10.Close - t3m.Close) * 100, "bp", "^TNX", ds, 0)

    # 海外市场
    A["global"] = [r for s, n in C.GLOBAL.items() if s in data and (r := price_facts(s, n, "global"))]

    # 个股：涨跌、成交量倍数、剔除大盘后的超额涨跌（贝塔调整）
    spx_ret = spx["Close"].pct_change()
    spx_today = spx_ret.loc[day]
    stocks = []
    for s, (n, peer) in C.STOCKS.items():
        if s not in data or day not in data[s].index:
            continue
        df = data[s]
        r = df["Close"].pct_change()
        joined = pd.concat([r, spx_ret], axis=1, keys=["s", "m"]).dropna()
        joined = joined[(joined.index < day)].tail(250)
        beta = joined["s"].cov(joined["m"]) / joined["m"].var() if len(joined) > 60 else 1.0
        chg = r.loc[day] * 100
        abn = chg - beta * spx_today * 100
        hist = df[df.index < day]
        vol_ratio = df.loc[day, "Volume"] / hist["Volume"].tail(20).mean() if hist["Volume"].tail(20).mean() else float("nan")
        hi52 = df[df.index <= day]["High"].tail(252).max()
        row = {
            "symbol": s, "name": n, "peer": peer, "chg": chg, "abn": abn,
            "close": fs.add(fid(s, "close"), f"{n} 收盘", df.loc[day, "Close"], "usd", s, ds),
            "chg_pct": fs.add(fid(s, "chg_pct"), f"{n} 涨跌幅", chg, "pct", s, ds),
            "abn_pp": fs.add(fid(s, "abn_pp"), f"{n} 剔除大盘后超额涨跌", abn, "pp", s, ds),
            "beta": fs.add(fid(s, "beta"), f"{n} 一年贝塔", beta, "x", s, ds),
            "vol_ratio": fs.add(fid(s, "vol_ratio"), f"{n} 成交量 / 20 日均量", vol_ratio, "x", s, ds, 1),
            "off_high": fs.add(fid(s, "off_high"), f"{n} 距 52 周高点", (df.loc[day, "Close"] / hi52 - 1) * 100, "pct", s, ds),
            **period_facts(fs, df, s, n, day),
        }
        stocks.append(row)
    up = sum(1 for r in stocks if r["chg"] > 0)
    A["breadth"] = {
        "up": fs.add("BREADTH.up", "个股池上涨家数", up, "count", "^GSPC", ds, 0),
        "down": fs.add("BREADTH.down", "个股池下跌家数", len(stocks) - up, "count", "^GSPC", ds, 0),
        "total": fs.add("BREADTH.total", "个股池股票数", len(stocks), "count", "^GSPC", ds, 0),
    }
    # 两份名单取并集：绝对涨跌最大的，和剔除大盘后超额涨跌最大的。
    # 只看超额会在大涨大跌日偏向高贝塔股，只看绝对值会漏掉逆势股。
    by_abs = [r for r in sorted(stocks, key=lambda r: -abs(r["chg"])) if abs(r["chg"]) >= C.MOVER_MIN_ABS_PCT][: C.MOVER_EACH]
    by_abn = [r for r in sorted(stocks, key=lambda r: -abs(r["abn"])) if abs(r["abn"]) >= C.MOVER_MIN_ABNORMAL][: C.MOVER_EACH]
    seen, movers = set(), []
    for r in by_abs + by_abn:
        if r["symbol"] not in seen:
            seen.add(r["symbol"])
            r["why_listed"] = "绝对涨跌" if r in by_abs else "超额涨跌"
            movers.append(r)
    A["movers"] = sorted(movers, key=lambda r: -abs(r["chg"]))

    # 历史对照（标普 500，1990 年起）
    A["history"] = history(fs, day)

    # 财报日历（个股池内，未来 7 天）
    A["earnings"] = earnings_calendar(fs, day)

    A["earnings_today"] = earnings_today(fs, data, day)

    A["stale"] = [f"{r['name']}（数据停在 {r['date']}）" for k in ("indices", "sectors", "cross_asset", "global")
                  for r in A[k] if r.get("stale")]
    out = ROOT / "data" / ds
    out.mkdir(parents=True, exist_ok=True)
    fs.dump(out / "facts.json")
    (out / "analysis.json").write_text(json.dumps(A, ensure_ascii=False, indent=1, default=str))
    print(f"[pipeline] {ds}: {len(fs.facts)} 条事实 → {out}")
    return out


def history(fs: FactStore, day: pd.Timestamp) -> list[dict]:
    h = yf.download("^GSPC", start="1990-01-01", auto_adjust=False, progress=False)
    if isinstance(h.columns, pd.MultiIndex):
        h.columns = h.columns.get_level_values(0)
    h.index = pd.to_datetime(h.index).tz_localize(None).normalize()
    prev = h["Close"].shift(1)
    h["ret"] = (h["Close"] / prev - 1) * 100
    h["low"] = (h["Low"] / prev - 1) * 100
    h["fwd1"] = (h["Close"].shift(-1) / h["Close"] - 1) * 100
    h["fwd5"] = (h["Close"].shift(-5) / h["Close"] - 1) * 100
    today = h.loc[day]
    past = h[h.index < day].dropna(subset=["fwd5"])
    # 2010 年后雅虎的指数盘中低点才可靠
    past_intraday = past[past.index >= "2010-01-01"]

    conds = []
    r = today["ret"]
    band = 0.3
    if abs(r) >= 1:  # 小幅波动日没有对照价值
      conds.append({
        "key": "same_move",
        "label": f"标普 500 单日涨跌幅与当天相差不超过 {band} 个百分点（1990 年起）",
        "rows": past[(past["ret"] - r).abs() <= band],
    })
    if today["low"] <= -1 and abs(r) <= 0.3:
        conds.append({
            "key": "intraday_reversal",
            "label": "盘中跌超 1%、收盘涨跌幅在 ±0.3% 以内（2010 年起）",
            "rows": past_intraday[(past_intraday["low"] <= -1) & (past_intraday["ret"].abs() <= 0.3)],
        })
    if r <= -2:
        conds.append({
            "key": "big_drop",
            "label": "标普 500 单日下跌 2% 以上（2010 年起）",
            "rows": past_intraday[past_intraday["ret"] <= -2],
        })

    out = []
    for c in conds:
        rows, k = c["rows"], c["key"]
        n = len(rows)
        item = {"key": k, "label": c["label"],
                "n": fs.add(f"HIST.{k}.n", f"{c['label']} 样本数", n, "count", "^GSPC", day.strftime("%Y-%m-%d"), 0)}
        if n >= C.HISTORY_MIN_SAMPLES:
            for col, nm in (("fwd1", "次日"), ("fwd5", "5 日")):
                item[f"{col}_mean"] = fs.add(f"HIST.{k}.{col}_mean", f"{nm}平均涨跌", rows[col].mean(), "pct", "^GSPC", day.strftime("%Y-%m-%d"))
                item[f"{col}_median"] = fs.add(f"HIST.{k}.{col}_median", f"{nm}涨跌中位数", rows[col].median(), "pct", "^GSPC", day.strftime("%Y-%m-%d"))
                item[f"{col}_win"] = fs.add(f"HIST.{k}.{col}_win", f"{nm}上涨概率", (rows[col] > 0).mean() * 100, "pct_plain", "^GSPC", day.strftime("%Y-%m-%d"), 0)
        item["recent"] = [
            {"date": d.strftime("%Y-%m-%d"), "ret": round(x.ret, 2), "fwd5": round(x.fwd5, 2)}
            for d, x in rows.tail(5).iloc[::-1].iterrows()
        ]
        out.append(item)
    # 基准：所有交易日的 5 日上涨概率，用来判断条件样本是否真的有差别
    fs.add("HIST.base.fwd5_win", "所有交易日 5 日上涨概率（1990 年起）", (past["fwd5"] > 0).mean() * 100, "pct_plain", "^GSPC", day.strftime("%Y-%m-%d"), 0)
    fs.add("HIST.base.fwd5_mean", "所有交易日 5 日平均涨跌（1990 年起）", past["fwd5"].mean(), "pct", "^GSPC", day.strftime("%Y-%m-%d"))
    return out


def earnings_calendar(fs: "FactStore", day: pd.Timestamp) -> list[dict]:
    """个股池未来 7 天的财报：分析师一致预期（EPS、收入、分析师人数）和期权隐含波动，全部进事实库。"""
    out = []
    recent = (pd.Timestamp.now(tz=ET).tz_localize(None).normalize() - day).days <= 4
    for s, (n, _) in C.STOCKS.items():
        try:
            t = yf.Ticker(s)
            cal = t.calendar or {}
        except Exception:
            continue
        for d in cal.get("Earnings Date", []) or []:
            d = pd.Timestamp(d)
            if not (day < d <= day + pd.Timedelta(days=7)):
                continue
            ds = day.strftime("%Y-%m-%d")
            row = {"symbol": s, "name": n, "date": d.strftime("%Y-%m-%d")}
            try:
                ee = t.earnings_estimate.loc["0q"]
                re_ = t.revenue_estimate.loc["0q"]
                row["eps_est"] = fs.add(fid(s, "eps_est"), f"{n} 本季 EPS 一致预期", ee["avg"], "usd", s, ds)
                row["eps_n"] = fs.add(fid(s, "eps_n"), f"{n} EPS 预期分析师人数", ee["numberOfAnalysts"], "count", s, ds, 0)
                row["rev_est"] = fs.add(fid(s, "rev_est"), f"{n} 本季收入一致预期", re_["avg"] / 1e8, "usd_yi", s, ds, 0)
            except Exception:
                row["eps_est"] = fs.add(fid(s, "eps_est"), f"{n} 本季 EPS 一致预期", cal.get("Earnings Average"), "usd", s, ds)
                rev = cal.get("Revenue Average")
                row["rev_est"] = fs.add(fid(s, "rev_est"), f"{n} 本季收入一致预期", rev / 1e8 if rev else None, "usd_yi", s, ds, 0)
            if recent:   # 期权链只有当前数据，补跑历史日期时不取
                row["implied_move"] = fs.add(fid(s, "implied_move"), f"{n} 财报期权隐含波动（平值跨式 / 股价）",
                                             implied_move(t, d), "pct_plain", s, ds, 1)
                row["timing"] = earnings_timing(t)
                # 写进日程表：发布前最后一次看到的一致预期和期权定价，财报当天拿来对比
                sch = load_schedule()
                e = sch.setdefault(s, {}).setdefault(row["date"], {})
                e.update({k: v for k, v in {
                    "timing": row["timing"],
                    "eps_est": fs.facts.get(row.get("eps_est") or "", {}).get("value"),
                    "rev_est_yi": fs.facts.get(row.get("rev_est") or "", {}).get("value"),
                    "implied_move": fs.facts.get(row.get("implied_move") or "", {}).get("value"),
                    "seen": ds}.items() if v is not None})
                save_schedule(sch)
            out.append(row)
    return sorted(out, key=lambda r: r["date"])


SCHEDULE = ROOT / "data" / "earnings_schedule.json"


def load_schedule() -> dict:
    return json.loads(SCHEDULE.read_text()) if SCHEDULE.exists() else {}


def save_schedule(sch: dict) -> None:
    SCHEDULE.write_text(json.dumps(sch, ensure_ascii=False, indent=1, sort_keys=True))


def earnings_timing(t) -> str | None:
    """从 earningsTimestamp 判断盘前 / 盘后（美东 12 点前算盘前，16 点后算盘后）。"""
    try:
        ts = t.info.get("earningsTimestamp")
    except Exception:
        return None
    if not ts:
        return None
    h = pd.Timestamp(ts, unit="s", tz="UTC").tz_convert(ET).hour
    return "盘前" if h < 12 else "盘后" if h >= 16 else "盘中"


def earnings_today(fs: "FactStore", data: dict, day: pd.Timestamp) -> list[dict]:
    """当日财报速览：EPS 实际 vs 一致预期、股价反应 vs 期权定价。收入实际值和指引由写稿环节从 8-K 原文写入并核对。"""
    sch = load_schedule()
    spx = data["^GSPC"].index
    prev = spx[spx < day][-1] if (spx < day).any() else None
    ds = day.strftime("%Y-%m-%d")
    out = []
    for s, dates in sch.items():
        n = C.STOCKS.get(s, (s,))[0]
        for d, e in dates.items():
            timing = e.get("timing")
            if d == ds and timing in ("盘前", "盘中"):
                phase = "今日反应"
            elif prev is not None and d == prev.strftime("%Y-%m-%d") and timing == "盘后":
                phase = "今日反应"
            elif d == ds and timing == "盘后":
                phase = "今晚盘后"
            else:
                continue
            row = {"symbol": s, "name": n, "date": d, "timing": timing, "phase": phase}
            # 发布前的预期（日程表里存的）
            if e.get("eps_est") is not None:
                row["eps_est"] = fs.add(fid(s, "pre_eps_est"), f"{n} 发布前 EPS 一致预期", e["eps_est"], "usd", s, e.get("seen", ds))
            if e.get("rev_est_yi") is not None:
                row["rev_est"] = fs.add(fid(s, "pre_rev_est"), f"{n} 发布前收入一致预期", e["rev_est_yi"], "usd_yi", s, e.get("seen", ds), 0)
            if e.get("implied_move") is not None:
                row["implied_move"] = fs.add(fid(s, "pre_implied_move"), f"{n} 发布前期权隐含波动", e["implied_move"], "pct_plain", s, e.get("seen", ds), 1)
            # 实际 EPS：最近一季须在 120 天内结束，否则说明雅虎还没更新
            try:
                eh = yf.Ticker(s).earnings_history
                last = eh.iloc[-1]
                q_end = pd.Timestamp(eh.index[-1])
                if 0 <= (pd.Timestamp(d) - q_end).days <= 120:
                    row["eps_actual"] = fs.add(fid(s, "eps_actual"), f"{n} 本季 EPS 实际（调整后）", last["epsActual"], "usd", s, ds)
                    row["eps_yahoo_est"] = fs.add(fid(s, "eps_yahoo_est"), f"{n} 本季 EPS 一致预期（雅虎事后口径）", last["epsEstimate"], "usd", s, ds)
                    row["eps_surprise"] = fs.add(fid(s, "eps_surprise"), f"{n} EPS 超预期幅度", last["surprisePercent"] * 100, "pct", s, ds)
                    row["quarter_end"] = q_end.strftime("%Y-%m-%d")
            except Exception:
                pass
            # 股价反应
            if phase == "今日反应" and s in data:
                cur, pv = bar(data[s], day)
                if cur is not None:
                    chg = (cur.Close / pv.Close - 1) * 100
                    row["reaction"] = fs.add(fid(s, "earn_reaction"), f"{n} 财报后首个交易日涨跌", chg, "pct", s, ds)
                    if e.get("implied_move"):
                        row["vs_implied"] = fs.add(fid(s, "earn_vs_implied"), f"{n} 实际波动 / 期权定价波动",
                                                   abs(chg) / e["implied_move"], "x", s, ds, 1)
            elif phase == "今晚盘后":
                try:
                    pm = yf.Ticker(s).info.get("postMarketChangePercent")
                    if pm is not None:
                        row["post_market"] = fs.add(fid(s, "post_market"), f"{n} 盘后涨跌（取数时）", pm, "pct", s, ds)
                except Exception:
                    pass
            out.append(row)
    return out


def implied_move(t, earn_day: pd.Timestamp) -> float | None:
    """财报后最近一个到期日的平值跨式价格占股价的比例，即期权市场定价的财报后双向波动幅度。"""
    try:
        exp = next(e for e in t.options if pd.Timestamp(e) >= earn_day.normalize())
        ch = t.option_chain(exp)
        spot = t.fast_info["last_price"]
        def mid(df):
            r = df.iloc[(df.strike - spot).abs().argsort()[:1]].iloc[0]
            return (r.bid + r.ask) / 2 if r.bid > 0 and r.ask > 0 else r.lastPrice
        return (mid(ch.calls) + mid(ch.puts)) / spot * 100
    except Exception:
        return None


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--date")
    ap.add_argument("--skip-existing", action="store_true", help="当天日报已存在则跳过")
    a = ap.parse_args()
    build(a.date, a.skip_existing)
