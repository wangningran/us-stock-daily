"""观察池：每日更新关键指标、提示需要关注的股票、到期检验判断、记录调整，并生成观察池网页。

文件
    watchlist/pool.json   观察池本体（人工维护：行业、主题、入选理由、催化、风险、待检验判断）
    watchlist/log.jsonl   调整记录（加入 / 保留 / 复盘 / 移出 / 判断检验结果），只追加不删除
    watchlist/index.html  观察池网页（程序生成）
    data/<日期>/watchlist.json  当天快照：每只股票的指标和提示，出稿时放进日报

日报里的调整写在 narrative.json 的 watchlist_actions：
    [{"symbol": "NOW", "action": "复盘", "note": "……"},
     {"symbol": "FCX", "action": "加入", "theme": "铜与电网", "note": "……"}]
"加入"的股票必须先在 pool.json 里写好条目；"移出"会把状态改为“已移出”，条目保留以便复盘。

用法：python watchlist.py data/2026-12-11
"""
from __future__ import annotations

import html as H
import json
import sys
from pathlib import Path

import pandas as pd
import yfinance as yf

import config as C

ROOT = Path(__file__).parent
W = ROOT / "watchlist"
ACTIONS = ("加入", "保留", "复盘", "移出", "更新判断")


def fid(symbol: str, field: str) -> str:
    clean = symbol.replace("^", "").replace("=", "").replace(".", "_").replace("-", "_")
    return f"{clean}.{field}"


def load_log() -> list[dict]:
    p = W / "log.jsonl"
    return [json.loads(l) for l in p.read_text().splitlines() if l.strip()] if p.exists() else []


def append_log(entries: list[dict]) -> None:
    old = load_log()
    seen = {(e["date"], e["symbol"], e["action"], e.get("note", "")) for e in old}
    with (W / "log.jsonl").open("a") as f:
        for e in entries:
            if (e["date"], e["symbol"], e["action"], e.get("note", "")) not in seen:
                f.write(json.dumps(e, ensure_ascii=False) + "\n")


def next_earnings(sym: str, day: pd.Timestamp) -> str | None:
    try:
        for d in (yf.Ticker(sym).calendar or {}).get("Earnings Date", []) or []:
            if pd.Timestamp(d) >= day:
                return pd.Timestamp(d).strftime("%Y-%m-%d")
    except Exception:
        return None
    return None


def closes(symbols: list[str], start: str) -> dict[str, pd.Series]:
    raw = yf.download(symbols, start=(pd.Timestamp(start) - pd.Timedelta(days=7)).strftime("%Y-%m-%d"),
                      group_by="ticker", auto_adjust=False, progress=False, threads=True)
    out = {}
    for s in symbols:
        try:
            c = (raw[s]["Close"] if isinstance(raw.columns, pd.MultiIndex) else raw["Close"]).dropna()
        except KeyError:
            continue
        c.index = pd.to_datetime(c.index).tz_localize(None).normalize()
        out[s] = c
    return out


def ret(c: pd.Series, start: str, end: pd.Timestamp) -> float | None:
    """从 start 当天收盘到 end 当天（或之前最近一天）收盘的涨跌幅。"""
    a = c[c.index <= pd.Timestamp(start)]
    b = c[c.index <= end]
    if a.empty or b.empty or b.index[-1] <= a.index[-1]:
        return None
    return (b.iloc[-1] / a.iloc[-1] - 1) * 100


def check_thesis(t: dict, day: pd.Timestamp) -> dict | None:
    """到期的判断自动检验。返回 {result: 成立/不成立/无法检验, detail}。"""
    c = t["check"]
    end = min(day, pd.Timestamp(c.get("end", t["check_by"])))
    syms = [c["symbol"]] + ([c["bench"]] if c.get("bench") else [])
    px = closes(syms, c["start"])
    if any(s not in px for s in syms):
        return {"result": "无法检验", "detail": "取不到行情"}
    a = ret(px[c["symbol"]], c["start"], end)
    if c["type"] in ("relative", "relative_within"):
        b = ret(px[c["bench"]], c["start"], end)
        if a is None or b is None:
            return {"result": "无法检验", "detail": "区间内没有足够的交易日"}
        diff = a - b
        detail = f"{c['symbol']} {a:+.2f}%，{c['bench'].lstrip('^')} {b:+.2f}%，差 {diff:+.2f} 个百分点（{c['start']} 至 {end.date()}）"
        if c["type"] == "relative":
            ok = diff > 0 if c["expect"] == "outperform" else diff < 0
        else:
            ok = abs(diff) <= c["pp"]
        return {"result": "成立" if ok else "不成立", "detail": detail}
    if c["type"] == "abs_move_lt":
        if a is None:
            return {"result": "无法检验", "detail": "区间内没有足够的交易日"}
        return {"result": "成立" if abs(a) < c["pct"] else "不成立",
                "detail": f"{c['symbol']} {a:+.2f}%，期权定价 ±{c['pct']}%（{c['start']} 至 {end.date()}）"}
    return {"result": "无法检验", "detail": f"未知检验类型 {c['type']}"}


def update(day_dir: Path) -> dict:
    day = pd.Timestamp(day_dir.name)
    ds = day.strftime("%Y-%m-%d")
    pool = json.loads((W / "pool.json").read_text())
    facts = json.loads((day_dir / "facts.json").read_text())["facts"]
    nar_p = day_dir / "narrative.json"
    nar = json.loads(nar_p.read_text()) if nar_p.exists() else {}
    stocks = {s["symbol"]: s for s in pool["stocks"]}
    new_log, warnings = [], []

    # 1. 日报里的调整
    for a in nar.get("watchlist_actions", []):
        sym, act = a.get("symbol"), a.get("action")
        if act not in ACTIONS:
            warnings.append(f"未知动作 {act}（{sym}）")
            continue
        if sym not in stocks:
            warnings.append(f"{sym} 不在 pool.json 里，先补条目再写“{act}”")
            continue
        if act == "移出":
            stocks[sym]["status"] = "已移出"
        elif act == "复盘":
            stocks[sym]["status"] = "复盘中"
        elif act == "加入" and stocks[sym].get("status") == "已移出":
            stocks[sym]["status"] = "观察"
        new_log.append({"date": ds, "symbol": sym, "action": act, **({"theme": a["theme"]} if a.get("theme") else {}),
                        "note": a.get("note", ""), "source": f"data/{ds} 日报"})

    # 2. 指标、财报日期、提示
    rows = []
    for s in pool["stocks"]:
        if s.get("status") == "已移出" or pd.Timestamp(s["added"]) > day:
            continue
        sym = s["symbol"]
        g = lambda f: fid(sym, f) if fid(sym, f) in facts else None
        val = lambda f: facts[fid(sym, f)]["value"] if fid(sym, f) in facts else None
        s["next_earnings"] = next_earnings(sym, day) or s.get("next_earnings")
        alerts = []
        if s["next_earnings"] and 0 <= (pd.Timestamp(s["next_earnings"]) - day).days <= 7:
            alerts.append(f"{s['next_earnings'][5:]} 财报")
        if val("abn_pp") is not None and abs(val("abn_pp")) >= 2.5:
            alerts.append("超额涨跌异常")
        if val("vol_ratio") is not None and val("vol_ratio") >= 2:
            alerts.append("放量")
        t = s.get("thesis")
        if t and not t.get("result") and pd.Timestamp(t["check_by"]) <= day:
            r = check_thesis(t, day)
            if r and r["result"] != "无法检验":
                t.update(r)
                t["checked"] = ds
                new_log.append({"date": ds, "symbol": sym, "action": "判断检验", "note": f"{r['result']}：{t['text']} —— {r['detail']}",
                                "source": "watchlist.py 自动检验"})
                alerts.append(f"判断{r['result']}")
        elif t and not t.get("result") and (pd.Timestamp(t["check_by"]) - day).days <= 3:
            alerts.append(f"{t['check_by'][5:]} 检验判断")
        rows.append({"symbol": sym, "name": s["name"], "themes": s["themes"], "status": s["status"],
                     "facts": {k: g(k) for k in ("close", "chg_pct", "wtd_pct", "mtd_pct", "off_high", "vol_ratio", "abn_pp")},
                     "next_earnings": s["next_earnings"], "alerts": alerts})

    pool["updated"] = ds
    (W / "pool.json").write_text(json.dumps(pool, ensure_ascii=False, indent=1))
    append_log(new_log)
    R = review(pool, day, day_dir / "facts.json")
    snap = {"date": ds, "rows": rows, "warnings": warnings, "log_today": new_log, "review": R}
    (day_dir / "watchlist.json").write_text(json.dumps(snap, ensure_ascii=False, indent=1))
    facts = json.loads((day_dir / "facts.json").read_text())["facts"]
    page(pool, facts, ds, R)
    return snap


# ---------------------------------------------------------------- 复盘
def review(pool: dict, day: pd.Timestamp, facts_path: Path | None = None, as_of: pd.Timestamp | None = None) -> dict:
    """观察池整体与每只股票相对标普 500 的表现、判断命中率、调入调出汇总。

    组合口径：每只股票从加入日收盘起计入（加入日不是交易日则取之前最近的收盘），
    移出日收盘后不再计入；每天对当时在池的股票等权平均。只算价格涨跌，不含分红。
    """
    log = load_log()
    ds = day.strftime("%Y-%m-%d")
    cut = as_of or day      # 重跑历史日期时，不算之后才加入的股票、才写下的判断和记录
    removed = {l["symbol"]: l["date"] for l in log if l["action"] == "移出" and pd.Timestamp(l["date"]) <= cut}
    pool = {**pool, "stocks": [s for s in pool["stocks"] if pd.Timestamp(s["added"]) <= cut]}
    log = [l for l in log if pd.Timestamp(l["date"]) <= cut]
    syms = [s["symbol"] for s in pool["stocks"]]
    start = min(s["added"] for s in pool["stocks"])
    px = closes(syms + ["^GSPC"], start)
    spx = px["^GSPC"]
    spx = spx[spx.index <= day]
    rets = pd.DataFrame({s: px[s][px[s].index <= day].pct_change() for s in syms if s in px})
    # 在池标记：加入日之后的交易日才计入收益
    on = pd.DataFrame(False, index=rets.index, columns=rets.columns)
    for s in pool["stocks"]:
        if s["symbol"] not in on:
            continue
        a = rets.index[rets.index <= pd.Timestamp(s["added"])]
        first = a[-1] if len(a) else rets.index[0]
        mask = rets.index > first
        if s["symbol"] in removed:
            mask &= rets.index <= pd.Timestamp(removed[s["symbol"]])
        on[s["symbol"]] = mask
    port = (rets.where(on)).mean(axis=1, skipna=True).fillna(0)
    t0 = rets.index[rets.index <= pd.Timestamp(start)][-1]
    port = port[port.index > t0]
    bench = spx.pct_change()[lambda x: x.index > t0]
    cum = lambda r: ((1 + r).prod() - 1) * 100
    week0 = day - pd.Timedelta(days=day.weekday())
    res = {"date": ds, "start": t0.strftime("%Y-%m-%d"),
           "pool_ret": cum(port), "spx_ret": cum(bench),
           "pool_wtd": cum(port[port.index >= week0]), "spx_wtd": cum(bench[bench.index >= week0]),
           "n_days": int(len(port)), "stocks": [], "themes": [], "theses": {}, "actions": []}
    res["excess"] = res["pool_ret"] - res["spx_ret"]
    res["excess_wtd"] = res["pool_wtd"] - res["spx_wtd"]
    # 每只股票：加入以来（移出的算到移出日）
    for s in pool["stocks"]:
        if s["symbol"] not in px:
            continue
        end = min(day, pd.Timestamp(removed.get(s["symbol"], ds)))
        a, b = ret(px[s["symbol"]], s["added"], end), ret(spx, s["added"], end)
        row = {"symbol": s["symbol"], "name": s["name"], "status": s["status"], "added": s["added"],
               "themes": s["themes"], "ret": a, "spx": b, "excess": None if a is None or b is None else a - b}
        if s["symbol"] in removed:       # 移出之后的走势：检验移出是否正确
            row["removed"] = removed[s["symbol"]]
            ra, rb = ret(px[s["symbol"]], removed[s["symbol"]], day), ret(spx, removed[s["symbol"]], day)
            row["after_removal_excess"] = None if ra is None or rb is None else ra - rb
        res["stocks"].append(row)
    # 主题：在池股票等权
    for th in pool["themes"]:
        mem = [r for r in res["stocks"] if th in r["themes"] and r["excess"] is not None and "removed" not in r]
        if mem:
            res["themes"].append({"theme": th, "n": len(mem), "excess": sum(r["excess"] for r in mem) / len(mem)})
    # 判断命中率
    ths = [s["thesis"] for s in pool["stocks"] if s.get("thesis") and pd.Timestamp(s["thesis"]["made"]) <= cut]
    done = [t for t in ths if t.get("result") in ("成立", "不成立")]
    res["theses"] = {"total": len(ths), "checked": len(done), "hit": sum(t["result"] == "成立" for t in done),
                     "pending": sorted((t["check_by"], t["text"]) for t in ths if not t.get("result"))}
    # 调入调出汇总（全部记录，按动作分组）
    for act in ("加入", "移出", "复盘", "更新判断"):
        items = [l for l in log if l["action"] == act]
        if items:
            res["actions"].append({"action": act, "n": len(items),
                                   "this_week": sum(pd.Timestamp(l["date"]) >= week0 for l in items),
                                   "items": [{"date": l["date"], "symbol": l["symbol"], "note": l.get("note", "")} for l in items]})
    # 写入事实库，日报正文可以用 {{WL.pool_ret}} 等引用
    if facts_path and facts_path.exists():
        F = json.loads(facts_path.read_text())
        meta = {"symbol": "WATCHLIST", "date": ds, "source": "观察池（watchlist.py 按雅虎收盘价计算）",
                "url": "https://claude.ai/artifact/S6VeK8EpzUGo1aK4eXx5ox", "fetched_at": F.get("fetched_at")}
        def add(k, label, v, unit, dec=2):
            if v is not None:
                F["facts"][k] = {"id": k, "label": label, "value": round(float(v), 6), "unit": unit, "decimals": dec, **meta}
        add("WL.pool_ret", f"观察池等权组合 {res['start']} 以来涨跌幅", res["pool_ret"], "pct")
        add("WL.spx_ret", f"标普 500 同期涨跌幅", res["spx_ret"], "pct")
        add("WL.excess", "观察池相对标普 500 超额收益", res["excess"], "pp")
        add("WL.pool_wtd", "观察池本周涨跌幅", res["pool_wtd"], "pct")
        add("WL.excess_wtd", "观察池本周相对标普 500 超额收益", res["excess_wtd"], "pp")
        add("WL.thesis_checked", "已检验判断数", res["theses"]["checked"], "count", 0)
        add("WL.thesis_hit", "成立的判断数", res["theses"]["hit"], "count", 0)
        for r in res["stocks"]:
            add(f"WL.{fid(r['symbol'], 'since_added')}", f"{r['name']} 加入观察池以来涨跌幅", r["ret"], "pct")
            add(f"WL.{fid(r['symbol'], 'excess_since_added')}", f"{r['name']} 加入以来相对标普 500 超额收益", r["excess"], "pp")
        facts_path.write_text(json.dumps(F, ensure_ascii=False, indent=1))
    return res


def review_html(R: dict, e=H.escape) -> str:
    pct = lambda v: "—" if v is None else f"<span style='color:{'#d93025' if v > 0 else '#188038' if v < 0 else 'inherit'}'>{v:+.2f}%</span>"
    pp = lambda v: "—" if v is None else f"<span style='color:{'#d93025' if v > 0 else '#188038' if v < 0 else 'inherit'}'>{v:+.2f}</span>"
    T = R["theses"]
    out = [f"<h2>复盘</h2><p class='muted'>组合口径：每只股票从加入日收盘起计入、移出日收盘后不再计入，每天对在池股票等权平均，只算价格涨跌。"
           f"起点 {R['start']}，共 {R['n_days']} 个交易日；样本还很短，数字只用于记录，不代表选股能力。</p>",
           "<div class='tw'><table><tr><th></th><th class='r'>观察池</th><th class='r'>标普 500</th><th class='r'>超额（百分点）</th></tr>",
           f"<tr><td>建池以来</td><td class='r'>{pct(R['pool_ret'])}</td><td class='r'>{pct(R['spx_ret'])}</td><td class='r'>{pp(R['excess'])}</td></tr>",
           f"<tr><td>本周</td><td class='r'>{pct(R['pool_wtd'])}</td><td class='r'>{pct(R['spx_wtd'])}</td><td class='r'>{pp(R['excess_wtd'])}</td></tr></table></div>",
           f"<p>判断检验：共 {T['total']} 条，已到期检验 {T['checked']} 条，成立 {T['hit']} 条"
           + (f"，命中率 {T['hit'] / T['checked'] * 100:.0f}%" if T["checked"] else "") + "。"
           + (f"下一条到期：{T['pending'][0][0]}。" if T["pending"] else "") + "</p>",
           "<h3>每只股票：加入以来相对标普 500</h3><div class='tw'><table><tr><th>股票</th><th>加入</th><th class='r'>涨跌</th>"
           "<th class='r'>标普 500</th><th class='r'>超额</th><th>备注</th></tr>"]
    for r in sorted(R["stocks"], key=lambda r: -(r["excess"] if r["excess"] is not None else -1e9)):
        note = "加入后还没有完整交易日" if r["ret"] is None else ""
        if r.get("removed"):
            note = f"{r['removed']} 移出；移出后超额 {pp(r.get('after_removal_excess'))}（为负说明移出正确）"
        out.append(f"<tr><td>{e(r['name'])}（{r['symbol']}）</td><td>{r['added']}</td><td class='r'>{pct(r['ret'])}</td>"
                   f"<td class='r'>{pct(r['spx'])}</td><td class='r'>{pp(r['excess'])}</td><td>{note}</td></tr>")
    out.append("</table></div>")
    if R["themes"]:
        out.append("<h3>按主题（在池股票等权，相对标普 500 的平均超额）</h3><div class='tw'><table><tr><th>主题</th><th class='r'>股票数</th><th class='r'>平均超额</th></tr>")
        for t in sorted(R["themes"], key=lambda t: -t["excess"]):
            out.append(f"<tr><td>{e(t['theme'])}</td><td class='r'>{t['n']}</td><td class='r'>{pp(t['excess'])}</td></tr>")
        out.append("</table></div>")
    if R["actions"]:
        out.append("<h3>调入调出理由汇总</h3>")
        for a in R["actions"]:
            out.append(f"<p><b>{a['action']}</b> {a['n']} 次（本周 {a['this_week']} 次）</p><ul>"
                       + "".join(f"<li>{i['date']} {i['symbol']}：{e(i['note'])}</li>" for i in a["items"]) + "</ul>")
    return "".join(out)


# ---------------------------------------------------------------- 观察池网页
def fmt(facts: dict, fid_: str | None, plain=False) -> str:
    if not fid_ or fid_ not in facts:
        return "—"
    f = facts[fid_]
    v, u = f["value"], f["unit"]
    if u in ("pct", "pp"):
        c = "#d93025" if v > 0 else "#188038" if v < 0 else "inherit"
        s = f"{v:+.2f}%" if u == "pct" else f"{v:+.2f}"
        return s if plain else f"<span style='color:{c}'>{s}</span>"
    if u == "x":
        return f"{v:.1f} 倍"
    return f"{v:,.2f}"


def page(pool: dict, facts: dict, ds: str, R: dict | None = None) -> None:
    log = load_log()
    e = H.escape
    css = """body{margin:0;background:#f6f8fa;color:#1f2328;font:14.5px/1.7 -apple-system,"PingFang SC","Noto Sans SC",sans-serif}
main{max-width:1080px;margin:0 auto;background:#fff;padding:36px 40px 56px}h1{font-size:26px;margin:0 0 4px}
h2{font-size:18px;margin:30px 0 8px;padding-top:12px;border-top:1px solid #e6e8eb}.muted{color:#656d76;font-size:13px}
table{border-collapse:collapse;width:100%;font-size:13px;margin:8px 0}th,td{border-bottom:1px solid #e6e8eb;padding:6px 7px;vertical-align:top;text-align:left}
th{background:#f6f8fa}td.r,th.r{text-align:right;white-space:nowrap}.tw{overflow-x:auto}
.st{font-size:11.5px;padding:1px 7px;border-radius:9px;white-space:nowrap}.重点{background:#fce8e6;color:#c5221f}.观察{background:#e8f0fe;color:#1a56c4}
.复盘中{background:#fef7e0;color:#8a6100}.已移出{background:#eee;color:#666}.ok{color:#137333;font-weight:600}.no{color:#c5221f;font-weight:600}
.al{display:inline-block;font-size:11.5px;background:#fef3e0;color:#a15c00;border-radius:4px;padding:0 5px;margin:1px 2px}"""
    out = [f"<!DOCTYPE html><html lang='zh-CN'><head><meta charset='utf-8'><meta name='viewport' content='width=device-width,initial-scale=1'>"
           f"<title>美股观察池</title><style>{css}{C.brand_css()}</style></head><body><main>",
           f"<h1>美股观察池</h1><p class='byline'>{H.escape(C.BYLINE)}</p><p class='muted'>更新到 {ds}。按投资主题分组；指标由程序从雅虎财经取数，入选理由、催化、风险和判断由研究员撰写并人工确认。</p>"]
    if R:
        out.append(review_html(R))
    # 主题表
    for th, desc in pool["themes"].items():
        members = [s for s in pool["stocks"] if th in s["themes"]]
        if not members:
            continue
        out.append(f"<h2>{e(th)}</h2><p class='muted'>{e(desc)}</p><div class='tw'><table><tr><th>股票</th><th>状态</th>"
                   "<th class='r'>收盘</th><th class='r'>当日</th><th class='r'>本周</th><th class='r'>本月</th><th class='r'>距 52 周高点</th>"
                   "<th>下次财报</th><th>入选理由</th><th>催化 / 风险</th></tr>")
        for s in members:
            g = lambda f: fid(s["symbol"], f)
            out.append(f"<tr><td><b>{e(s['name'])}</b><br><span class='muted'>{s['symbol']} · {e(s['industry'])}</span></td>"
                       f"<td><span class='st {s['status']}'>{s['status']}</span><br><span class='muted'>{s['added']} 加入</span></td>"
                       f"<td class='r'>{fmt(facts, g('close'))}</td><td class='r'>{fmt(facts, g('chg_pct'))}</td>"
                       f"<td class='r'>{fmt(facts, g('wtd_pct'))}</td><td class='r'>{fmt(facts, g('mtd_pct'))}</td><td class='r'>{fmt(facts, g('off_high'))}</td>"
                       f"<td style='white-space:nowrap'>{s.get('next_earnings') or '—'}</td><td>{e(s['reason'])}</td>"
                       f"<td>催化：{e('；'.join(s.get('catalysts', [])))}<br>风险：{e('；'.join(s.get('risks', [])))}</td></tr>")
        out.append("</table></div>")
    # 判断记分
    ths = [(s, s["thesis"]) for s in pool["stocks"] if s.get("thesis")]
    done = [t for _, t in ths if t.get("result") in ("成立", "不成立")]
    hit = sum(1 for t in done if t["result"] == "成立")
    out.append(f"<h2>判断检验</h2><p class='muted'>每条判断在写下时就定好检验日期和检验方法，到期由程序按行情自动判定，不事后改口。"
               f"已检验 {len(done)} 条，成立 {hit} 条。</p><div class='tw'><table><tr><th>股票</th><th>判断</th><th>提出</th><th>检验日</th><th>结果</th></tr>")
    for s, t in sorted(ths, key=lambda x: x[1]["check_by"]):
        res = t.get("result")
        cell = (f"<span class='{'ok' if res == '成立' else 'no'}'>{res}</span><br><span class='muted'>{e(t.get('detail', ''))}</span>"
                if res else "待检验")
        out.append(f"<tr><td>{e(s['name'])}</td><td>{e(t['text'])}</td><td>{t['made']}</td><td>{t['check_by']}</td><td>{cell}</td></tr>")
    out.append("</table></div>")
    # 调整记录
    out.append("<h2>调整记录</h2><p class='muted'>只追加不删除，保留每一次加入、保留、复盘、移出和判断检验的原始记录。</p>"
               "<div class='tw'><table><tr><th>日期</th><th>股票</th><th>动作</th><th>说明</th><th>出处</th></tr>")
    names = {s["symbol"]: s["name"] for s in pool["stocks"]}
    for l in reversed(log):
        th = f"（{e(l['theme'])}）" if l.get("theme") else ""
        out.append(f"<tr><td>{l['date']}</td><td>{e(names.get(l['symbol'], l['symbol']))}</td><td>{e(l['action'])}{th}</td>"
                   f"<td>{e(l.get('note', ''))}</td><td class='muted'>{e(l.get('source', ''))}</td></tr>")
    out.append("</table></div><p class='muted'>本页仅做信息整理与研究记录，不构成投资建议。</p></main></body></html>")
    (W / "index.html").write_text("".join(out))


if __name__ == "__main__" and "--page" in sys.argv:
    # 只重新生成观察池网页：行情取最近一期日报，名单和记录用当前的（含周末新加入的股票）
    d = Path([a for a in sys.argv[1:] if a != "--page"][0])
    pool = json.loads((W / "pool.json").read_text())
    facts = json.loads((d / "facts.json").read_text())["facts"]
    R = review(pool, pd.Timestamp(d.name), as_of=pd.Timestamp.today().normalize())
    page(pool, facts, d.name, R)
    print(f"[watchlist] 网页已按 {d.name} 行情重新生成（{len(pool['stocks'])} 只）")
elif __name__ == "__main__":
    snap = update(Path(sys.argv[1]))
    print(f"[watchlist] {snap['date']}：{len(snap['rows'])} 只；今日新记录 {len(snap['log_today'])} 条")
    for r in snap["rows"]:
        if r["alerts"]:
            print(f"  {r['name']}：{'、'.join(r['alerts'])}")
    for w in snap["warnings"]:
        print("  ! ", w)
