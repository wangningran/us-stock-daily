"""美联储政策、宏观数据日历、黄金分析。由 pipeline.py 调用。

数据来源
    联邦基金期货（ZQ 各月合约）、黄金、美元、美债：雅虎财经
    政策利率区间、有效联邦基金利率、10 年期实际利率与通胀预期、CPI / PCE / 就业：FRED（圣路易斯联储）
    议息会议日期：美联储官网 FOMC 日历
    CPI、非农等数据的发布日期：FRED 发布日历

降息 / 加息概率的算法与 CME FedWatch 相同：
    联邦基金期货结算价 = 100 − 当月有效联邦基金利率的日均值。
    有议息会议的月份，按会议生效日前后的天数把月均利率拆成“会前利率”和“会后利率”；
    会后利率减会前利率，除以 25 个基点，就是该次会议调整 25 个基点的概率。
    若下个月没有会议，会后利率直接取下个月合约（更稳定，CME 也这样做）。
"""
from __future__ import annotations

import calendar as cal
import io
import json
import re
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd
import requests
import yfinance as yf

ROOT = Path(__file__).parent
CACHE = ROOT / "data"
_S = requests.Session()


def _get(url: str, tries: int = 4) -> str:
    """FRED 偶尔断连或很慢：重试几次，间隔逐渐拉长。"""
    import time
    err = None
    for i in range(tries):
        try:
            r = _S.get(url, timeout=60)
            r.raise_for_status()
            return r.text
        except Exception as e:  # noqa: BLE001
            err = e
            time.sleep(3 * (i + 1))
    raise err
FRED_CSV = "https://fred.stlouisfed.org/graph/fredgraph.csv?id={sid}"
FRED_PAGE = "https://fred.stlouisfed.org/series/{sid}"
FOMC_URL = "https://www.federalreserve.gov/monetarypolicy/fomccalendars.htm"
MONTH_CODE = "FGHJKMNQUVXZ"

# 发布日历里要跟踪的数据：FRED 发布编号 → (名称, 美东发布时间)
RELEASES = {
    10: ("CPI 消费者物价指数", "08:30"),
    50: ("非农就业报告", "08:30"),
    54: ("PCE 物价与个人收支", "08:30"),
    53: ("GDP", "08:30"),
    46: ("PPI 生产者物价指数", "08:30"),
    9: ("零售销售", "08:30"),
    192: ("JOLTS 职位空缺", "10:00"),
}

# 最新宏观数据：FRED 序列 → (事实 id, 名称, 算法)
MACRO_SERIES = {
    "CPIAUCSL": ("MACRO.cpi_yoy", "CPI 同比", "yoy"),
    "CPILFESL": ("MACRO.core_cpi_yoy", "核心 CPI 同比", "yoy"),
    "PCEPILFE": ("MACRO.core_pce_yoy", "核心 PCE 物价同比", "yoy"),
    "UNRATE": ("MACRO.unrate", "失业率", "level"),
    "PAYEMS": ("MACRO.nfp_chg", "非农新增就业", "diff"),
}


# ---------------------------------------------------------------- 取数
def fred(sid: str) -> pd.Series:
    df = pd.read_csv(io.StringIO(_get(FRED_CSV.format(sid=sid))))
    df.columns = ["date", "v"]
    df["v"] = pd.to_numeric(df["v"], errors="coerce")
    s = df.dropna().set_index("date")["v"]
    s.index = pd.to_datetime(s.index)
    return s


def _cached(name: str, fetch, max_age_days: float):
    """官网页面变动很少：缓存到 data/<name>.json，过期或取数失败时用旧缓存。"""
    p = CACHE / name
    old = json.loads(p.read_text()) if p.exists() else None
    if old and (datetime.now(timezone.utc) - datetime.fromisoformat(old["fetched_at"])).days < max_age_days:
        return old
    try:
        new = {"fetched_at": datetime.now(timezone.utc).isoformat(timespec="seconds"), **fetch()}
        p.write_text(json.dumps(new, ensure_ascii=False, indent=1))
        return new
    except Exception as e:  # noqa: BLE001
        if old:
            old["stale_reason"] = str(e)[:120]
            return old
        raise


def fomc_meetings() -> dict:
    """{"meetings": [{"start": "2027-01-26", "end": "2027-01-27", "sep": false}, ...]}，end 是决议公布日。"""
    def fetch():
        t = _get(FOMC_URL)
        out = []
        for y in re.findall(r">(\d{4}) FOMC Meetings", t):
            i = t.find(f">{y} FOMC Meetings")
            seg = t[i:t.find("FOMC Meetings", i + 20) if t.find("FOMC Meetings", i + 20) > 0 else i + 40000]
            text = re.sub(r"<[^>]+>", "\n", seg)
            lines = [l.strip() for l in text.split("\n") if l.strip()]
            for a, b in zip(lines, lines[1:]):
                mon = a.split("/")[-1]
                m = re.fullmatch(r"(\d{1,2})-(\d{1,2})(\*?)", b)
                if mon in cal.month_name[1:] and m:
                    mi = list(cal.month_name).index(mon)
                    out.append({"start": f"{y}-{mi:02d}-{int(m[1]):02d}", "end": f"{y}-{mi:02d}-{int(m[2]):02d}", "sep": bool(m[3])})
        if not out:
            raise ValueError("美联储日历页面里没有解析出会议日期")
        return {"source": FOMC_URL, "meetings": sorted({m["end"]: m for m in out}.values(), key=lambda m: m["end"])}
    return _cached("fomc_calendar.json", fetch, 7)


def release_calendar(day: pd.Timestamp) -> dict:
    """FRED 发布日历：每项数据今年和明年的发布日期。"""
    def fetch():
        out = {}
        for rid, (name, tm) in RELEASES.items():
            dates = set()
            for y in (day.year, day.year + 1):
                url = f"https://fred.stlouisfed.org/releases/calendar?rid={rid}&y={y}"
                t = _get(url)
                for m in re.finditer(r"day ([A-Z][a-z]+) (\d{2}), (\d{4})", t):
                    dates.add(pd.Timestamp(f"{m[1]} {m[2]} {m[3]}").strftime("%Y-%m-%d"))
            out[str(rid)] = {"name": name, "time": tm, "dates": sorted(dates),
                             "url": f"https://fred.stlouisfed.org/releases/calendar?rid={rid}"}
        return {"releases": out}
    return _cached("macro_calendar.json", fetch, 3)


# ---------------------------------------------------------------- 美联储政策
def _zq_symbol(m: pd.Timestamp) -> str:
    return f"ZQ{MONTH_CODE[m.month - 1]}{m.strftime('%y')}.CBT"


def fed_path(avg: dict[pd.Timestamp, float], meetings: list[pd.Timestamp], r0: float, day: pd.Timestamp) -> list[dict]:
    """avg：月份 → 期货隐含的当月平均利率（%）；meetings：决议日；r0：当前有效联邦基金利率。"""
    months = sorted(avg)
    mt = {(m.year, m.month): m for m in meetings if m > day}
    out, r_start = [], r0
    for i, m in enumerate(months):
        mtg = mt.get((m.year, m.month))
        if not mtg:
            if i > 0:
                r_start = avg[m]   # 没有会议的月份：月均利率就是那个月的利率，用来校准
            continue
        n = cal.monthrange(m.year, m.month)[1]
        k = mtg.day + 1                     # 决议次日生效
        nxt = m + pd.offsets.MonthBegin(1)
        if nxt in avg and (nxt.year, nxt.month) not in mt:
            r_end = avg[nxt]
        elif k <= n:
            r_end = (avg[m] * n - r_start * (k - 1)) / (n - k + 1)
        else:
            r_end = avg.get(nxt, r_start)
        out.append({"date": mtg.strftime("%Y-%m-%d"), "r_start": r_start, "r_end": r_end,
                    "chg_bp": (r_end - r_start) * 100, "cum_bp": (r_end - r0) * 100})
        r_start = r_end
    return out


def fed_facts(fs, day: pd.Timestamp) -> dict:
    ds = day.strftime("%Y-%m-%d")
    out: dict = {"errors": []}
    fr = lambda sid: dict(source="FRED（圣路易斯联储）", url=FRED_PAGE.format(sid=sid))

    # 1. 政策利率
    try:
        lo, hi, effr = (fred(x) for x in ("DFEDTARL", "DFEDTARU", "DFF"))
        lo, hi, effr = lo[lo.index <= day], hi[hi.index <= day], effr[effr.index <= day]
        out["target_lo"] = fs.add("FED.target_lo", "联邦基金目标区间下限", lo.iloc[-1], "pctlevel", "FEDFUNDS", lo.index[-1].strftime("%Y-%m-%d"), 2, **fr("DFEDTARL"))
        out["target_hi"] = fs.add("FED.target_hi", "联邦基金目标区间上限", hi.iloc[-1], "pctlevel", "FEDFUNDS", hi.index[-1].strftime("%Y-%m-%d"), 2, **fr("DFEDTARU"))
        out["effr"] = fs.add("FED.effr", "有效联邦基金利率", effr.iloc[-1], "pctlevel", "FEDFUNDS", effr.index[-1].strftime("%Y-%m-%d"), 2, **fr("DFF"))
        out["effr_date"] = effr.index[-1].strftime("%Y-%m-%d")
        ch = hi.diff()
        ch = ch[ch.abs() > 0]
        if len(ch):
            out["last_move"] = {"date": ch.index[-1].strftime("%Y-%m-%d"), "bp": round(ch.iloc[-1] * 100)}
            out["last_move_bp"] = fs.add("FED.last_move_bp", "最近一次政策利率调整", ch.iloc[-1] * 100, "bp", "FEDFUNDS",
                                         ch.index[-1].strftime("%Y-%m-%d"), 0, **fr("DFEDTARU"))
        r0 = effr.iloc[-1]
    except Exception as e:  # noqa: BLE001
        out["errors"].append(f"FRED 政策利率：{e}")
        return out

    # 2. 议息会议与期货隐含路径
    try:
        cal_ = fomc_meetings()
        meetings = [pd.Timestamp(m["end"]) for m in cal_["meetings"]]
        nxt = [m for m in cal_["meetings"] if pd.Timestamp(m["end"]) > day]
        out["next_meetings"] = nxt[:4]
        if nxt:
            out["days_to_next"] = fs.add("FED.days_to_next", "距下次议息会议决议（自然日）",
                                         (pd.Timestamp(nxt[0]["end"]) - day).days, "count", "FEDFUNDS", ds, 0,
                                         source="美联储官网 FOMC 日历", url=FOMC_URL)
    except Exception as e:  # noqa: BLE001
        out["errors"].append(f"美联储日历：{e}")
        meetings, nxt = [], []
    months = [day.replace(day=1) + pd.offsets.MonthBegin(i) for i in range(0, 12)]
    months = [pd.Timestamp(m).normalize() for m in months]
    syms = {_zq_symbol(m): m for m in months}
    try:
        raw = yf.download(list(syms), period="1mo", group_by="ticker", auto_adjust=False, progress=False, threads=True)
    except Exception as e:  # noqa: BLE001
        out["errors"].append(f"联邦基金期货：{e}")
        return out
    def avg_on(d_idx: int):
        avg = {}
        for s, m in syms.items():
            try:
                c = raw[s]["Close"].dropna()
            except KeyError:
                continue
            c.index = pd.to_datetime(c.index).tz_localize(None).normalize()
            c = c[c.index <= day]
            if len(c) >= -d_idx:
                avg[m] = 100 - c.iloc[d_idx]
        return avg
    today, prev = avg_on(-1), avg_on(-2)
    if not meetings or not today:
        out["errors"].append("期货或会议日期不全，未计算利率路径")
        return out
    path = fed_path(today, meetings, r0, day)
    path_prev = {p["date"]: p for p in fed_path(prev, meetings, r0, day)} if prev else {}
    rows = []
    for i, p in enumerate(path[:4], 1):
        k = f"FED.m{i}"
        lab = f"{p['date']} 会议"
        pr = abs(p["chg_bp"]) / 25 * 100
        row = {"date": p["date"], "dir": "加息" if p["chg_bp"] > 0 else "降息",
               "sep": next((m["sep"] for m in cal_["meetings"] if m["end"] == p["date"]), False),
               "rate": fs.add(f"{k}.rate", f"{lab}后期货隐含利率", p["r_end"], "pctlevel", "ZQ=F", ds, 2),
               "chg_bp": fs.add(f"{k}.chg_bp", f"{lab}隐含调整幅度", p["chg_bp"], "bp", "ZQ=F", ds, 1),
               "cum_bp": fs.add(f"{k}.cum_bp", f"截至{lab}累计隐含调整（相对当前有效利率）", p["cum_bp"], "bp", "ZQ=F", ds, 1),
               "prob": fs.add(f"{k}.prob", f"{lab}调整 25 个基点的隐含概率", min(pr, 100), "pct_plain", "ZQ=F", ds, 0)}
        if pr > 100:
            row["prob_extra"] = fs.add(f"{k}.prob_extra", f"{lab}再多调 25 个基点的隐含概率", min(pr - 100, 100), "pct_plain", "ZQ=F", ds, 0)
        if p["date"] in path_prev:
            row["cum_chg_1d"] = fs.add(f"{k}.cum_chg_1d", f"截至{lab}累计隐含调整的单日变化",
                                       p["cum_bp"] - path_prev[p["date"]]["cum_bp"], "bp", "ZQ=F", ds, 1)
        rows.append(row)
    out["path"] = rows
    return out


# ---------------------------------------------------------------- 宏观数据
def macro_facts(fs, day: pd.Timestamp) -> dict:
    out: dict = {"latest": [], "upcoming": [], "errors": []}
    for sid, (k, name, how) in MACRO_SERIES.items():
        try:
            s = fred(sid)
            s = s[s.index <= day]
            obs = s.index[-1].strftime("%Y-%m")
            if how == "yoy":
                v, unit, dec = (s.iloc[-1] / s.iloc[-13] - 1) * 100, "pct_plain", 1
                prev = (s.iloc[-2] / s.iloc[-14] - 1) * 100
            elif how == "diff":
                v, unit, dec = (s.iloc[-1] - s.iloc[-2]) / 10, "wanren", 1   # 千人 → 万人
                prev = (s.iloc[-2] - s.iloc[-3]) / 10
            else:
                v, unit, dec, prev = s.iloc[-1], "pctlevel", 1, s.iloc[-2]
            meta = dict(source="FRED（圣路易斯联储）", url=FRED_PAGE.format(sid=sid))
            out["latest"].append({"name": name, "period": obs,
                                  "value": fs.add(k, f"{name}（{obs}）", v, unit, sid, obs, dec, **meta),
                                  "prev": fs.add(k + "_prev", f"{name}（前值）", prev, unit, sid, obs, dec, **meta)})
        except Exception as e:  # noqa: BLE001
            out["errors"].append(f"{sid}：{e}")
    # 未来两周日程：数据发布 + 议息会议
    end = day + pd.Timedelta(days=14)
    try:
        rc = release_calendar(day)
        for rid, r in rc["releases"].items():
            for d in r["dates"]:
                if day < pd.Timestamp(d) <= end:
                    out["upcoming"].append({"date": d, "time": r["time"], "event": r["name"], "url": r["url"]})
        known = {r["name"]: max(r["dates"]) if r["dates"] else None for r in rc["releases"].values()}
        out["calendar_through"] = known
    except Exception as e:  # noqa: BLE001
        out["errors"].append(f"发布日历：{e}")
    try:
        for m in fomc_meetings()["meetings"]:
            if day < pd.Timestamp(m["end"]) <= end:
                out["upcoming"].append({"date": m["end"], "time": "14:00", "url": FOMC_URL,
                                        "event": "FOMC 利率决议" + ("（含经济预测）" if m["sep"] else "")})
    except Exception as e:  # noqa: BLE001
        out["errors"].append(f"美联储日历：{e}")
    out["upcoming"].sort(key=lambda x: (x["date"], x["time"]))
    return out


# ---------------------------------------------------------------- 黄金
def gold_facts(fs, data: dict, day: pd.Timestamp, bar) -> dict:
    """黄金的驱动拆解：美元、利率（实际利率）、避险，以及以其他货币计价的金价。"""
    if "GC=F" not in data:
        return {}
    ds = day.strftime("%Y-%m-%d")
    g = data["GC=F"][data["GC=F"].index <= day].Close
    out: dict = {}
    # 位置：年内、52 周高点、长期高点、均线
    ytd_base = g[g.index < day.replace(month=1, day=1)]
    if len(ytd_base):
        out["ytd"] = fs.add("GOLD.ytd_pct", "黄金年内涨跌幅", (g.iloc[-1] / ytd_base.iloc[-1] - 1) * 100, "pct", "GC=F", ds)
    out["off_52w"] = fs.add("GOLD.off_52w", "黄金距 52 周收盘高点", (g.iloc[-1] / g.tail(252).max() - 1) * 100, "pct", "GC=F", ds)
    try:
        lg = yf.download("GC=F", period="max", auto_adjust=False, progress=False)["Close"].squeeze().dropna()
        lg.index = pd.to_datetime(lg.index).tz_localize(None).normalize()
        lg = lg[lg.index <= day]
        out["off_ath"] = fs.add("GOLD.off_ath", "黄金距历史收盘最高点", (g.iloc[-1] / lg.max() - 1) * 100, "pct", "GC=F", ds)
        out["ath_date"] = lg.idxmax().strftime("%Y-%m-%d")
    except Exception:  # noqa: BLE001
        pass
    for n in (50, 200):
        if len(g) >= n:
            out[f"vs_ma{n}"] = fs.add(f"GOLD.vs_ma{n}", f"黄金相对 {n} 日均线", (g.iloc[-1] / g.tail(n).mean() - 1) * 100, "pct", "GC=F", ds)

    # 以下用美东 16:00 的金价，与美元、美债、GLD 同一时点（结算价在 13:30，相差两个半小时）
    g16 = data.get("GC=F@16")
    if g16 is not None:
        g16 = g16[g16.index <= day].Close
        if len(g16) >= 2 and g16.index[-1] == day:
            out["chg16"] = fs.add("GOLD.chg16_pct", "黄金涨跌幅（美东 16:00 时点）", (g16.iloc[-1] / g16.iloc[-2] - 1) * 100, "pct", "GC=F", ds)
            g = g16
        else:
            out.setdefault("errors", []).append("没有当天 16:00 的金价，拆解改用结算价")
    # 以其他货币计价
    fx = {"EURUSD=X": ("欧元", lambda gp, x: gp / x), "JPY=X": ("日元", lambda gp, x: gp * x), "CNY=X": ("人民币", lambda gp, x: gp * x)}
    out["ccy"] = []
    for s, (nm, f) in fx.items():
        if s not in data:
            continue
        j = pd.concat([g, data[s].Close], axis=1, keys=["g", "x"]).dropna()
        j = j[j.index <= day]
        if len(j) >= 2 and j.index[-1] == day:
            v = f(j.g, j.x)
            out["ccy"].append({"name": f"以{nm}计价",
                               "chg_pct": fs.add(f"GOLD.in_{s[:3].lower()}.chg_pct", f"以{nm}计价的黄金涨跌幅", (v.iloc[-1] / v.iloc[-2] - 1) * 100, "pct", "GC=F", ds),
                               "ytd": fs.add(f"GOLD.in_{s[:3].lower()}.ytd_pct", f"以{nm}计价的黄金年内涨跌幅",
                                             (v.iloc[-1] / v[v.index < day.replace(month=1, day=1)].iloc[-1] - 1) * 100, "pct", "GC=F", ds)})

    # 驱动拆解：过去 250 个交易日，黄金日涨跌 ~ 美元指数日涨跌 + 10 年期美债收益率日变动（基点）
    # 用名义收益率而不是实际收益率：FRED 的实际收益率要隔一两天才公布，当天拿不到。
    if "DX-Y.NYB" in data and "^TNX" in data:
        X = pd.concat([g.pct_change() * 100,
                       data["DX-Y.NYB"].Close.pct_change() * 100,
                       data["^TNX"].Close.diff() * 100], axis=1, keys=["g", "dxy", "tnx"]).dropna()
        X = X[X.index <= day]
        hist = X[X.index < day].tail(250)
        if len(hist) >= 120 and X.index[-1] == day:
            A = np.column_stack([np.ones(len(hist)), hist.dxy, hist.tnx])
            beta, *_ = np.linalg.lstsq(A, hist.g, rcond=None)
            pred_hist = A @ beta
            r2 = 1 - ((hist.g - pred_hist) ** 2).sum() / ((hist.g - hist.g.mean()) ** 2).sum()
            t = X.iloc[-1]
            c_dxy, c_tnx = beta[1] * t.dxy, beta[2] * t.tnx
            resid = t.g - beta[0] - c_dxy - c_tnx
            out["model"] = {
                "beta_dxy": fs.add("GOLD.beta_dxy", "美元指数每涨 1%，黄金平均变动（250 日回归）", beta[1], "pct", "GC=F", ds),
                "beta_tnx": fs.add("GOLD.beta_tnx", "10 年期收益率每升 10 个基点，黄金平均变动（250 日回归）", beta[2] * 10, "pct", "GC=F", ds),
                "r2": fs.add("GOLD.r2", "美元和利率能解释的黄金日波动比例（R²）", r2 * 100, "pct_plain", "GC=F", ds, 0),
                "c_dxy": fs.add("GOLD.contrib_dxy", "今日美元变动对黄金的贡献", c_dxy, "pp", "GC=F", ds),
                "c_tnx": fs.add("GOLD.contrib_tnx", "今日利率变动对黄金的贡献", c_tnx, "pp", "GC=F", ds),
                "resid": fs.add("GOLD.resid", "今日美元和利率解释不了的部分（避险、央行购金、资金流等）", resid, "pp", "GC=F", ds),
            }
            out["corr_dxy"] = fs.add("GOLD.corr_dxy60", "黄金与美元指数 60 日相关系数", X.g.tail(60).corr(X.dxy.tail(60)), "corr", "GC=F", ds)
            out["corr_tnx"] = fs.add("GOLD.corr_tnx60", "黄金与 10 年期收益率变动 60 日相关系数", X.g.tail(60).corr(X.tnx.tail(60)), "corr", "GC=F", ds)

    # 实际利率与通胀预期（FRED，通常晚 1 个交易日）
    for sid, k, name in (("DFII10", "real10", "10 年期实际利率（TIPS）"), ("T10YIE", "be10", "10 年期通胀预期（盈亏平衡通胀率）")):
        try:
            s = fred(sid)
            s = s[s.index <= day]
            meta = dict(source="FRED（圣路易斯联储）", url=FRED_PAGE.format(sid=sid))
            out[k] = {"date": s.index[-1].strftime("%Y-%m-%d"),
                      "level": fs.add(f"GOLD.{k}", name, s.iloc[-1], "pctlevel", sid, s.index[-1].strftime("%Y-%m-%d"), 2, **meta),
                      "chg20": fs.add(f"GOLD.{k}_chg20", f"{name} 20 个交易日变动", (s.iloc[-1] - s.iloc[-21]) * 100, "bp", sid,
                                      s.index[-1].strftime("%Y-%m-%d"), 0, **meta)}
        except Exception as e:  # noqa: BLE001
            out.setdefault("errors", []).append(f"{sid}：{e}")
    return out
