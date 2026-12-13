"""第 4 层：把 事实库 + 分析结果 + 解读稿 渲染成日报（HTML + Markdown）。

- 表格里的数字全部直接取自事实库，不经过 AI。
- 解读稿里的 {{事实 id}} 在这里替换成数字。
- 发布前先跑 validate；有错误就拒绝渲染（--force 可强制出草稿）。

用法：python render.py data/2026-12-09 [--force]
"""
from __future__ import annotations

import html
import json
import re
import sys
from pathlib import Path

import config as C
from validate import TOKEN, validate

UP_COLOR, DOWN_COLOR = "#d93025", "#188038"   # 中文习惯：红涨绿跌


class Ctx:
    def __init__(self, d: Path):
        self.dir = d
        self.facts = json.loads((d / "facts.json").read_text())["facts"]
        self.A = json.loads((d / "analysis.json").read_text())
        p = d / "narrative.json"
        self.N = json.loads(p.read_text()) if p.exists() else {}

    # ---------- 数字格式
    def fmt(self, fid: str | None, mod: str = "") -> str:
        if not fid or fid not in self.facts:
            return "—"
        f = self.facts[fid]
        v, u, dec = f["value"], f["unit"], f["decimals"]
        if mod == "abs":
            v = abs(v)
        if round(v, dec) == 0:   # 四舍五入为零时不带正负号（避免“-0%”“+0%”）
            v = 0.0
        sign = "+" if v > 0 and mod != "abs" and u in ("pct", "pp", "bp") else ""
        if u == "pct":
            return f"{sign}{v:,.{dec}f}%"
        if u == "pct_plain":
            return f"{v:.{dec}f}%"
        if u == "pp":
            return f"{sign}{v:.{dec}f} 个百分点"
        if u == "bp":
            return f"{sign}{v:.{dec}f} 个基点"
        if u == "pctlevel":
            return f"{v:.{dec}f}%"
        if u == "usd":
            return f"{v:,.{dec}f} 美元"
        if u == "usd_yi":
            return f"{v:,.{dec}f} 亿美元"
        if u == "corr":
            return f"{v:.{dec}f}"
        if u == "ratio":
            return f"{v:,.{dec}f}"
        if u == "x":
            return f"{v:.{dec}f} 倍"
        if u == "wanren":
            return f"{sign_w(v)}{v:.{dec}f} 万人"
        if u == "count":
            return f"{v:,.0f}"
        return f"{v:,.{dec}f}"

    def val(self, fid):
        return self.facts[fid]["value"] if fid in self.facts else 0

    def fill(self, text: str) -> str:
        return TOKEN.sub(lambda m: self.fmt(m.group(1), (m.group(2) or "").lstrip("|")), text)


# ---------- 统一的“块”结构，同时输出 HTML 和 Markdown
class Doc:
    def __init__(self):
        self.blocks = []

    def h(self, level, text): self.blocks.append(("h", level, text))
    def p(self, text, cls=""): self.blocks.append(("p", text, cls))
    def ul(self, items): self.blocks.append(("ul", items))
    def table(self, head, rows, align=None): self.blocks.append(("table", head, rows, align))
    def raw(self, html_str, md=""): self.blocks.append(("raw", html_str, md))

    def md(self) -> str:
        out = []
        for b in self.blocks:
            if b[0] == "h":
                out.append("#" * b[1] + " " + strip(b[2]))
            elif b[0] == "p":
                out.append(strip(b[1]))
            elif b[0] == "ul":
                out.append("\n".join(f"- {strip(i)}" for i in b[1]))
            elif b[0] == "table":
                out.append("| " + " | ".join(b[1]) + " |\n| " + " | ".join("---" for _ in b[1]) + " |\n"
                           + "\n".join("| " + " | ".join(strip(c) for c in r) + " |" for r in b[2]))
            elif b[0] == "raw" and b[2]:
                out.append(b[2])
        return "\n\n".join(out) + "\n"

    def html(self) -> str:
        out = []
        for b in self.blocks:
            if b[0] == "h":
                out.append(f"<h{b[1]}>{b[2]}</h{b[1]}>")
            elif b[0] == "p":
                out.append(f"<p class='{b[2]}'>{tags(b[1])}</p>")
            elif b[0] == "ul":
                out.append("<ul>" + "".join(f"<li>{tags(i)}</li>" for i in b[1]) + "</ul>")
            elif b[0] == "table":
                al = b[3] or ["l"] * len(b[1])
                th = "".join(f"<th class='{a}'>{c}</th>" for c, a in zip(b[1], al))
                trs = "".join("<tr>" + "".join(f"<td class='{a}'>{tags(c)}</td>" for c, a in zip(r, al)) + "</tr>" for r in b[2])
                out.append(f"<div class='tw'><table><thead><tr>{th}</tr></thead><tbody>{trs}</tbody></table></div>")
            elif b[0] == "raw":
                out.append(b[1])
        return "\n".join(out)


def sign_w(v: float) -> str:
    return "+" if v > 0 else ""


def strip(s: str) -> str:
    return re.sub(r"<[^>]+>", "", s)


def tags(s: str) -> str:
    s = s.replace("【事实】", "<span class='tag fact'>事实</span>")
    s = s.replace("【解读】", "<span class='tag view'>解读</span>")
    s = s.replace("【本报判断】", "<span class='tag ours'>本报判断</span>")
    s = re.sub(r"\[(S\d+)\]", r"<sup class='src'><a href='#\1'>\1</a></sup>", s)
    return s


def colored(ctx: Ctx, fid, mod=""):
    v = ctx.val(fid)
    color = UP_COLOR if v > 0 else DOWN_COLOR if v < 0 else "inherit"
    return f"<span style='color:{color}'>{ctx.fmt(fid, mod)}</span>"


# ---------- 各版块
SRC_STATUS: dict = {}


def build(ctx: Ctx) -> Doc:
    vp = ctx.dir / "verify.json"
    SRC_STATUS.clear()
    if vp.exists():
        SRC_STATUS.update(json.loads(vp.read_text()).get("sources", {}))
    A, N, D = ctx.A, ctx.N, Doc()
    F = ctx.fill

    # 今日要点
    D.h(2, "今日要点")
    if N.get("headline"):
        D.p(f"<strong>{F(N['headline'])}</strong>", "lead")
    if N.get("key_points"):
        D.ul([F(x) for x in N["key_points"]])
    else:
        D.ul(auto_points(ctx))

    # 指数
    D.h(2, "指数表现")
    rows = [[i["name"], ctx.fmt(i["close"]), colored(ctx, i["chg_pct"]), colored(ctx, i["low_pct"]), colored(ctx, i["high_pct"])]
            for i in A["indices"]]
    D.table(["指数", "收盘", "涨跌幅", "盘中最低", "盘中最高"], rows, ["l", "r", "r", "r", "r"])
    b = A["breadth"]
    D.p(f"【事实】个股池 {ctx.fmt(b['total'])} 只股票中，上涨 {ctx.fmt(b['up'])} 只、下跌 {ctx.fmt(b['down'])} 只。", "note")
    for t in N.get("indices", []):
        D.p(F(t))

    # 板块
    D.h(2, "板块轮动")
    D.raw(sector_bars(ctx), "")
    if A.get("chip_vs_software"):
        D.p(f"【事实】半导体（SMH）与软件（IGV）的涨跌幅差为 {ctx.fmt(A['chip_vs_software'])}；最强与最弱板块相差 {ctx.fmt(A['sector_spread'])}。", "note")
    for t in N.get("sectors", []):
        D.p(F(t))

    # 宏观与全球
    D.h(2, "宏观与全球联动")
    for t in N.get("macro", []):
        D.p(F(t))
    fed_section(ctx, D)
    stale = lambda x: f"<br><span class='todo'>数据停在 {x['date'][5:]}</span>" if x.get("stale") else ""
    grp = lambda g: [x for x in A["cross_asset"] if x.get("group", "rates" if x.get("kind") == "yield" else "commodity") == g]
    # 旧数据（没有 group 字段）只有一张表，保持原样
    if not any("group" in x for x in A["cross_asset"]):
        D.h(3, "利率、美元与商品")
        D.table(["品种", "收盘", "变动"], [[x["name"] + stale(x), ctx.fmt(x["close"]), colored(ctx, x["chg"])] for x in A["cross_asset"]], ["l", "r", "r"])
        if A.get("curve"):
            D.p(f"【事实】10 年期与 3 个月美债利差为 {ctx.fmt(A['curve'])}。", "note")
    else:
        period = lambda x: [colored(ctx, x["chg"]), colored(ctx, x.get("wtd_pct")), colored(ctx, x.get("mtd_pct"))]
        def link_cell(x):
            parts = []
            for l in x.get("linked", []):
                c = f"（相关 {ctx.fmt(l['corr60'])}）" if l.get("corr60") in ctx.facts else ""
                parts.append(f"{l['name']} {colored(ctx, l['chg_pct'])}{c}")
            return "<br>".join(parts) or "—"
        D.h(3, "利率")
        D.table(["品种", "收益率", "变动"], [[x["name"] + stale(x), ctx.fmt(x["close"]), colored(ctx, x["chg"])] for x in grp("rates")], ["l", "r", "r"])
        if A.get("curve"):
            D.p(f"【事实】10 年期与 3 个月美债利差为 {ctx.fmt(A['curve'])}。", "note")
        D.h(3, "外汇")
        D.table(["品种", "收盘", "当日", "本周", "本月"], [[x["name"] + stale(x), ctx.fmt(x["close"]), *period(x)] for x in grp("fx")],
                ["l", "r", "r", "r", "r"])
        D.p("美元/日元、美元/人民币上涨表示美元走强；欧元/美元上涨表示美元走弱。", "note")
        for t in N.get("fx", []):
            D.p(F(t))
        D.h(3, "大宗商品")
        D.table(["品种", "收盘", "当日", "本周", "本月", "联动美股（当日涨跌，60 日相关系数）"],
                [[x["name"] + stale(x), ctx.fmt(x["close"]), *period(x), link_cell(x)] for x in grp("commodity")],
                ["l", "r", "r", "r", "r", "l"])
        R = A.get("ratios", {})
        if R:
            bits = [f"布伦特与 WTI 价差 {ctx.fmt(R['brent_wti'])}" if R.get("brent_wti") else "",
                    f"金银比 {ctx.fmt(R['gold_silver'])}" if R.get("gold_silver") else "",
                    f"铜金比（×1000）{ctx.fmt(R['copper_gold'])}" if R.get("copper_gold") else ""]
            D.p("【事实】" + "；".join(b for b in bits if b) + "。金银比走高、铜金比走低通常对应避险情绪升温和增长预期转弱。", "note")
        for t in N.get("commodities", []):
            D.p(F(t))
        gold_section(ctx, D)
    D.h(3, "海外市场")
    if any(g.get("stale") for g in A["global"]):
        D.p("<span class='todo'>部分海外市场尚未取到当天收盘，下表显示的是最近一个交易日的数据。</span>", "note")
    D.raw(hbars(ctx, [(g["name"] + (f"（{g['date'][5:]}）" if g.get("stale") else ""), g["chg_pct"]) for g in A["global"]],
                "海外主要指数当日涨跌幅（括号内为非当日数据的交易日）"),
          "\n".join(f"- {g['name']}（{g['date'][5:]}）收盘 {ctx.fmt(g['close'])}，{ctx.fmt(g['chg_pct'])}" for g in A["global"]))
    for t in N.get("global", []):
        D.p(F(t))

    cr = [x for x in A["cross_asset"] if x.get("group") == "crypto"]
    if cr:
        D.h(3, "加密资产")
        D.table(["品种", "收盘", "当日", "本周", "本月"],
                [[x["name"], ctx.fmt(x["close"]), colored(ctx, x["chg"]), colored(ctx, x.get("wtd_pct")), colored(ctx, x.get("mtd_pct"))] for x in cr],
                ["l", "r", "r", "r", "r"])
        btc = next((x for x in cr if x["symbol"] == "BTC-USD"), None)
        if btc and btc.get("linked"):
            rows = []
            for l in btc["linked"]:
                extra = []
                if l.get("vol_ratio") in ctx.facts:
                    extra.append(f"量比 {ctx.fmt(l['vol_ratio'])}")
                if l.get("turnover") in ctx.facts:
                    extra.append(f"成交额 {ctx.fmt(l['turnover'])}")
                rows.append([l["name"], colored(ctx, l["chg_pct"]), ctx.fmt(l["corr60"]), "；".join(extra) or "—"])
            D.table(["加密相关美股", "当日", "与比特币 60 日相关系数", "交易情况"], rows, ["l", "r", "r", "l"])
            D.p("加密资产和外汇均取美东 16:00（美股收盘）时点的报价；IBIT 成交额反映交易活跃度，不等于资金净流入。", "note")
        for t in N.get("crypto", []):
            D.p(F(t))

    # 个股异动
    D.h(2, "个股异动")
    D.p(f"筛选规则：涨跌幅绝对值最大的前 {C.MOVER_EACH} 只（≥ {C.MOVER_MIN_ABS_PCT}%），加上剔除大盘贝塔后超额涨跌最大的前 {C.MOVER_EACH} 只（≥ {C.MOVER_MIN_ABNORMAL} 个百分点），按涨跌幅排序。", "note")
    D.raw(hbars(ctx, [(m["name"], m["chg_pct"]) for m in A["movers"]], "异动个股当日涨跌幅", sort=True), "")
    mv = N.get("movers", {})
    rows = []
    for m in A["movers"]:
        n = mv.get(m["symbol"], {})
        rows.append([f"{m['name']}（{m['symbol']}）", colored(ctx, m["chg_pct"]), colored(ctx, m["abn_pp"]),
                     ctx.fmt(m["vol_ratio"]), F(n.get("why", "<span class='todo'>原因待补</span>")), F(n.get("view", ""))])
    D.table(["个股", "涨跌幅", "超额涨跌", "量比", "【事实】直接原因", "【本报判断】"], rows, ["l", "r", "r", "r", "l", "l"])

    # 当日财报速览
    ET_ = A.get("earnings_today", [])
    if ET_:
        D.h(2, "当日财报速览")
        D.p("范围：个股池内今天有财报反应的公司（今天盘前发布、或上一交易日盘后发布），以及今晚盘后发布的公司。"
            "EPS 和预期来自雅虎；收入、指引和要点由写稿环节从公司公告原文整理，并经程序核对。", "note")
        rows = []
        for e in ET_:
            eps = "—"
            if e.get("eps_actual"):
                eps = f"{ctx.fmt(e['eps_actual'])} vs 预期 {ctx.fmt(e.get('eps_yahoo_est'))}（{colored(ctx, e.get('eps_surprise'))}）"
            react = colored(ctx, e["reaction"]) if e.get("reaction") else (
                f"盘后 {colored(ctx, e['post_market'])}" if e.get("post_market") else "待明日")
            imp = f"±{ctx.fmt(e['implied_move'])}" if e.get("implied_move") else "—"
            if e.get("vs_implied"):
                imp += f"<br><span class='todo'>实际为定价的 {ctx.fmt(e['vs_implied'])}</span>"
            rows.append([f"{e['name']}（{e['symbol']}）", f"{e['date'][5:]} {e.get('timing') or ''}", eps,
                         ctx.fmt(e.get("rev_est")) if e.get("rev_est") else "—", react, imp])
        D.table(["公司", "发布", "EPS 实际 vs 预期", "收入一致预期（发布前）", "股价反应", "期权定价波动"], rows,
                ["l", "l", "r", "r", "r", "r"])
        for e in ET_:
            x = N.get("earnings_today", {}).get(e["symbol"])
            if not x:
                if e["phase"] == "今日反应":
                    D.p(f"<span class='todo'>{e['name']}：公告要点待整理。</span>")
                continue
            parts = [f"<strong>{e['name']}</strong>"]
            for key, label in (("results", "业绩"), ("guidance", "指引"), ("highlights", "要点"), ("view", "")):
                if x.get(key):
                    parts.append((f"{label}：" if label else "") + F(x[key]))
            D.p("　".join(parts))

    # 财报
    if N.get("earnings"):
        D.h(2, "财报预期差")
        for t in N["earnings"].get("text", []):
            D.p(F(t))
        if N["earnings"].get("table"):
            tb = N["earnings"]["table"]
            D.table(tb["head"], [[F(c) for c in r] for r in tb["rows"]])

    # 历史对照
    D.h(2, "历史对照")
    if not A["history"]:
        D.p("今天的走势没有触发历史对照条件（只在大涨大跌或盘中大幅反转时启用）。", "note")
    for h in A["history"]:
        D.h(3, h["label"])
        if h.get("fwd1_mean"):
            D.table(["样本数", "次日平均", "次日上涨概率", "5 日平均", "5 日中位数", "5 日上涨概率"],
                    [[ctx.fmt(h["n"]), colored(ctx, h["fwd1_mean"]), ctx.fmt(h["fwd1_win"]), colored(ctx, h["fwd5_mean"]),
                      colored(ctx, h["fwd5_median"]), ctx.fmt(h["fwd5_win"])]], ["r"] * 6)
            D.p(f"对比基准：1990 年以来所有交易日的 5 日上涨概率为 {ctx.fmt('HIST.base.fwd5_win')}，5 日平均涨跌 {ctx.fmt('HIST.base.fwd5_mean')}。", "note")
        else:
            D.p(f"样本只有 {ctx.fmt(h['n'])} 个，少于 {C.HISTORY_MIN_SAMPLES} 个，不计算平均值，只列个例。", "note")
        if h["recent"]:
            D.p("最近几次：" + "；".join(f"{r['date']}（当天 {r['ret']:+.2f}%，之后 5 日 {r['fwd5']:+.2f}%）" for r in h["recent"]), "note")
    for t in N.get("history", []):
        D.p(F(t))

    # 多空
    if N.get("bull_bear"):
        D.h(2, "多空观点")
        D.table(["", "看多的理由", "看空的理由"], [[F(c) for c in r] for r in N["bull_bear"]])
        if N.get("pivot"):
            D.p(F(N["pivot"]))

    # 明日关注
    D.h(2, "下一交易日关注")
    exp = lambda e: "，".join(x for x in (
        f"EPS {ctx.fmt(e['eps_est'])}" if e.get("eps_est") in ctx.facts else "",
        f"收入 {ctx.fmt(e['rev_est'])}" if e.get("rev_est") in ctx.facts else "",
        f"期权隐含波动 ±{ctx.fmt(e['implied_move'])}" if e.get("implied_move") in ctx.facts else "") if x) or "—"
    rows = [[e["date"][5:], f"{e['name']}（{e['symbol']}）财报", exp(e) + "<sup class='src'><a href='#Y'>Y</a></sup>",
             e.get("note", "—")] for e in A["earnings"]]
    for m in A.get("macro", {}).get("upcoming", []):
        if (pd_days(m["date"], A["date"])) <= 7:
            rows.append([m["date"][5:], f"{m['event']}（美东 {m['time']}）", "—", "<span class='todo'>宏观日程</span>"])
    named = {r[1] for r in N.get("next_day", [])}
    rows = [r for r in rows if r[1] not in named]
    rows += [[F(c) for c in r] for r in N.get("next_day", [])]
    rows.sort(key=lambda r: r[0])
    D.table(["日期", "事项", "预期", "看点"], rows)

    # 观察池
    wp = ctx.dir / "watchlist.json"
    if wp.exists() or N.get("watchlist"):
        D.h(2, "观察池")
    if wp.exists():
        W = json.loads(wp.read_text())
        flagged = [r for r in W["rows"] if r["alerts"]]
        if flagged:
            D.table(["股票", "主题", "状态", "当日", "本周", "本月", "提示"],
                    [[f"{r['name']}（{r['symbol']}）", "、".join(r["themes"]), r["status"], colored(ctx, r["facts"]["chg_pct"]),
                      colored(ctx, r["facts"]["wtd_pct"]), colored(ctx, r["facts"]["mtd_pct"]), "、".join(r["alerts"])] for r in flagged],
                    ["l", "l", "l", "r", "r", "r", "l"])
        if W.get("review") and "WL.excess" in ctx.facts:
            R = W["review"]
            T = R["theses"]
            D.p(f"【事实】复盘：观察池等权组合自 {R['start']} 以来 {colored(ctx, 'WL.pool_ret')}，同期标普 500 {colored(ctx, 'WL.spx_ret')}，"
                f"超额 {colored(ctx, 'WL.excess')}；本周超额 {colored(ctx, 'WL.excess_wtd')}。"
                f"判断已检验 {ctx.fmt('WL.thesis_checked')} 条、成立 {ctx.fmt('WL.thesis_hit')} 条"
                + (f"，下一条 {T['pending'][0][0]} 到期" if T["pending"] else "") + "。")
        D.p(f"观察池共 {len(W['rows'])} 只，上表只列今天有提示的（财报临近、超额涨跌异常、放量、判断到期）。完整名单、入选理由、判断检验和调整记录见<a href='https://claude.ai/artifact/S6VeK8EpzUGo1aK4eXx5ox'>观察池页面</a>。", "note")
        for l in W.get("log_today", []):
            D.p(f"【观察池调整】{l['symbol']} {l['action']}：{l.get('note', '')}")
    if N.get("watchlist"):
        D.p(F(N["watchlist"]))

    # 来源
    D.h(2, "来源")
    src = [f"<span id='Y'>Y</span> 行情与财报日历：雅虎财经（{len(ctx.facts)} 条事实，取数时间 {next(iter(ctx.facts.values()))['fetched_at']} UTC）"]
    if A.get("fed", {}).get("effr") or A.get("macro", {}).get("latest"):
        src.append("<span id='F'>F</span> 政策利率、宏观数据、实际利率：<a href='https://fred.stlouisfed.org/'>FRED（圣路易斯联储）</a>；"
                   "议息会议日期：<a href='https://www.federalreserve.gov/monetarypolicy/fomccalendars.htm'>美联储官网</a>；"
                   "数据发布日期：<a href='https://fred.stlouisfed.org/releases/calendar'>FRED 发布日历</a>")
    for s in N.get("sources", []):
        vs = SRC_STATUS.get(s["id"])
        label = {"一手官方": "", "引文已核对": "，引文已核对", "仅定性引用": "，定性引用", "引文不符": "，引文不符", "缺引文": "，缺引文"}.get(vs, "" if s.get("type") == "一手官方" else "，待核")
        src.append(f"<span id='{s['id']}'>{s['id']}</span> <a href='{html.escape(s['url'])}'>{html.escape(s['title'])}</a>（{s.get('type', '媒体')}{label}）")
    D.ul(src)
    return D


def pd_days(a: str, b: str) -> int:
    from datetime import date
    return (date.fromisoformat(a) - date.fromisoformat(b)).days


def fed_section(ctx: Ctx, D: Doc) -> None:
    A, N, F = ctx.A, ctx.N, ctx.fill
    fed, mac = A.get("fed") or {}, A.get("macro") or {}
    if not fed.get("effr") and not mac.get("latest"):
        return
    D.h(3, "美联储政策")
    if fed.get("effr"):
        lm = fed.get("last_move")
        last = (f"；最近一次调整：{lm['date']} 起{'上调' if lm['bp'] > 0 else '下调'} {ctx.fmt(fed['last_move_bp'], 'abs')}"
                if lm else "")
        D.p(f"【事实】联邦基金目标区间 {ctx.fmt(fed['target_lo'])}–{ctx.fmt(fed['target_hi'])}，"
            f"有效联邦基金利率 {ctx.fmt(fed['effr'])}（{fed.get('effr_date', '')[5:]}）{last}。"
            + (f"距下次议息会议决议 {ctx.fmt(fed['days_to_next'])} 天。" if fed.get("days_to_next") else "")
            + "<sup class='src'><a href='#F'>F</a></sup>")
    if fed.get("path"):
        rows = []
        for p in fed["path"]:
            pr = ctx.facts.get(p["prob"], {}).get("value", 0)
            if pr < 5:
                prob = f"维持不变 {100 - pr:.0f}%"
            else:
                prob = f"{p['dir']} 25 个基点 {ctx.fmt(p['prob'])}"
                if p.get("prob_extra"):
                    prob = f"{p['dir']} 25 个基点已完全定价，再{p['dir']} 25 个基点 {ctx.fmt(p['prob_extra'])}"
            d1 = colored(ctx, p["cum_chg_1d"]) if p.get("cum_chg_1d") else "—"
            rows.append([p["date"] + ("（含经济预测）" if p.get("sep") else ""), ctx.fmt(p["rate"]), prob,
                         colored(ctx, p["cum_bp"]), d1])
        D.raw(cols(ctx, {"title": "联邦基金期货隐含的累计利率调整（相对当前有效利率，按议息会议）",
                         "cats": [f"{int(p['date'][5:7])} 月 {int(p['date'][8:10])} 日" for p in fed["path"]],
                         "series": [{"name": "累计隐含调整（红为加息方向，绿为降息方向）", "ids": [p["cum_bp"] for p in fed["path"]],
                                     "style": "main", "signed": True}]}), "")
        D.table(["议息会议（决议日）", "会后隐含利率", "市场定价", "累计隐含调整", "较前一日"], rows, ["l", "r", "l", "r", "r"])
        D.p("由联邦基金期货（CME，雅虎报价）按 FedWatch 方法换算：期货价格 = 100 − 当月平均有效利率，"
            "把有会议月份的平均利率拆成会前和会后两段，会后减会前除以 25 个基点即为该次调整的概率。"
            "累计隐含调整相对当前有效利率；“较前一日”为正，表示市场比前一天更倾向加息或更少降息。", "note")
    for t in N.get("fed", []):
        D.p(F(t))
    if mac.get("latest") or mac.get("upcoming"):
        D.h(3, "宏观数据与日程")
    if mac.get("latest"):
        D.table(["指标", "最新一期", "数值", "前值"],
                [[m["name"], m["period"], ctx.fmt(m["value"]), ctx.fmt(m["prev"])] for m in mac["latest"]], ["l", "l", "r", "r"])
    if mac.get("upcoming"):
        D.table(["日期", "美东时间", "事项"], [[m["date"][5:], m["time"], m["event"]] for m in mac["upcoming"]], ["l", "l", "l"])
        D.p("未来两周的数据发布和议息会议。日期取自 FRED 发布日历和美联储官网；统计机构尚未公布的日期不会出现在这里。", "note")
    elif mac.get("calendar_through"):
        D.p("未来两周没有已公布日期的主要数据发布（FRED 发布日历中，"
            + "、".join(f"{k}排到 {v}" for k, v in mac["calendar_through"].items() if v) + "）。", "note")
    for t in N.get("macro_data", []):
        D.p(F(t))


def gold_section(ctx: Ctx, D: Doc) -> None:
    G, N, F = ctx.A.get("gold") or {}, ctx.N, ctx.fill
    if not G.get("off_52w"):
        return
    D.h(3, "黄金")
    pos = [f"年内 {colored(ctx, G['ytd'])}" if G.get("ytd") else "",
           f"距 52 周高点 {colored(ctx, G['off_52w'])}",
           f"距历史最高收盘（{G.get('ath_date', '')}）{colored(ctx, G['off_ath'])}" if G.get("off_ath") else "",
           f"相对 50 日均线 {colored(ctx, G['vs_ma50'])}" if G.get("vs_ma50") else "",
           f"相对 200 日均线 {colored(ctx, G['vs_ma200'])}" if G.get("vs_ma200") else ""]
    D.p("【事实】位置：" + "，".join(x for x in pos if x) + "。")
    if G.get("chg16"):
        D.p(f"上表商品价格是结算价（美东 13:30），当日 {colored(ctx, 'GCF.chg_pct')}；按美东 16:00、与美股同一时点计算为 {colored(ctx, G['chg16'])}。"
            "下面的拆解和以其他货币计价都用 16:00 的价格。", "note")
    M = G.get("model")
    if M:
        D.table(["今日黄金涨跌（16:00）", "美元的贡献", "利率的贡献", "美元和利率解释不了的部分"],
                [[colored(ctx, G.get("chg16") or "GCF.chg_pct"), colored(ctx, M["c_dxy"]), colored(ctx, M["c_tnx"]), colored(ctx, M["resid"])]],
                ["r", "r", "r", "r"])
        D.p(f"拆解方法：用过去 250 个交易日回归，黄金日涨跌对美元指数日涨跌和 10 年期美债收益率日变动。"
            f"美元每涨 1%，黄金平均 {ctx.fmt(M['beta_dxy'])}；收益率每升 10 个基点，黄金平均 {ctx.fmt(M['beta_tnx'])}；"
            f"这两项能解释黄金日波动的 {ctx.fmt(M['r2'])}。解释不了的部分通常来自避险需求、央行购金和 ETF 资金流，"
            "数值大说明今天的金价不是美元或利率推动的。用名义收益率是因为实际利率数据要晚一两天公布。", "note")
    rows = []
    for k, lab in (("real10", "10 年期实际利率（TIPS）"), ("be10", "10 年期通胀预期")):
        if G.get(k):
            rows.append([lab, G[k]["date"][5:], ctx.fmt(G[k]["level"]), colored(ctx, G[k]["chg20"])])
    if rows:
        D.table(["利率背景", "日期", "水平", "20 个交易日变动"], rows, ["l", "l", "r", "r"])
    if G.get("ccy"):
        D.table(["以其他货币计价", "当日", "年内"], [[c["name"], colored(ctx, c["chg_pct"]), colored(ctx, c["ytd"])] for c in G["ccy"]],
                ["l", "r", "r"])
        D.p("以美元计价涨、以其他货币计价也涨，说明是黄金本身走强；只有美元计价在涨，多半是美元走弱带动。", "note")
    for t in N.get("gold", []):
        D.p(F(t))


def auto_points(ctx: Ctx) -> list[str]:
    """没有 AI 解读稿时，按规则生成的要点（纯数据版）。"""
    A = ctx.A
    spx = next(i for i in A["indices"] if i["symbol"] == "^GSPC")
    pts = [f"【事实】标普 500 收于 {ctx.fmt(spx['close'])}，涨跌幅 {ctx.fmt(spx['chg_pct'])}，盘中最低 {ctx.fmt(spx['low_pct'])}。"]
    s0, s1 = A["sectors"][0], A["sectors"][-1]
    pts.append(f"【事实】最强板块为{s0['name']}（{ctx.fmt(s0['chg_pct'])}），最弱为{s1['name']}（{ctx.fmt(s1['chg_pct'])}）。")
    if A["movers"]:
        m = A["movers"][0]
        pts.append(f"【事实】超额涨跌最大的个股是{m['name']}（{ctx.fmt(m['chg_pct'])}，量比 {ctx.fmt(m['vol_ratio'])}）。")
    return pts


def sector_bars(ctx: Ctx) -> str:
    rows = ctx.A["sectors"] + ctx.A["themes"]
    mx = max(abs(r["chg"]) for r in rows) or 1
    out = ["<div class='bars'>"]
    for r in rows:
        v = r["chg"]
        w = abs(v) / mx * 48
        color = UP_COLOR if v > 0 else DOWN_COLOR
        left = 50 if v >= 0 else 50 - w
        cls = " theme" if r["group"] == "theme" else ""
        out.append(f"<div class='bar{cls}'><span class='bl'>{r['name']}</span><span class='bt'>"
                   f"<i style='left:{left}%;width:{w}%;background:{color}'></i><b class='axis'></b></span>"
                   f"<span class='bv' style='color:{color}'>{(0.0 if round(v, 2) == 0 else v):+.2f}%</span></div>".replace("+0.00%", "0.00%"))
    out.append("</div>")
    return "".join(out)


# ---------------------------------------------------------------- 图表（内联 SVG，数值一律取自事实库，不手填）
SERIES_STYLE = {
    "main": ("#3b6fd8", "#3b6fd8", ""),          # 实际值：实心蓝
    "proj": ("#c9d8f5", "#3b6fd8", "4 3"),       # 推算 / 指引：浅蓝填充、虚线边
    "gray": ("#b8bec6", "#b8bec6", ""),          # 对照（指数等）
}


def cols(ctx: Ctx, spec: dict) -> str:
    """分组柱状图。spec：title, cats（类目，可用 \n 换行）, series[{name, ids, style}], marks{name, ids}（横线标记，如指引）, signed（正负着色）。"""
    cats, series, marks = spec["cats"], spec["series"], spec.get("marks")
    val = lambda f: ctx.facts[f]["value"] if f and f in ctx.facts else None  # noqa: E731
    vs = [val(f) for s_ in series for f in s_["ids"]] + ([val(f) for f in marks["ids"]] if marks else [])
    for rf in spec.get("refs", []):
        if val(rf["id"]) is not None:
            vs += [val(rf["id"]), -val(rf["id"])] if rf.get("sym") else [val(rf["id"])]
    if spec.get("band"):
        vs += [x * sg for f in spec["band"]["ids"] for x in [val(f)] if x is not None for sg in (1, -1)]
    vs = [v for v in vs if v is not None]
    hi, lo = max(max(vs), 0), min(min(vs), 0)
    W, H, top, bot, padl = 680, 250, 34, 46, 8
    span = (hi - lo) or 1
    ph = H - top - bot
    y = lambda v: top + (hi - v) / span * ph * 0.86 + ph * 0.07  # noqa: E731
    gw = (W - padl * 2) / len(cats)
    bw = min(46, gw * 0.7 / len(series))
    out = [f"<figure class='chart'>" + (f"<figcaption>{html.escape(spec['title'])}</figcaption>" if spec.get("title") else ""),
           f"<svg viewBox='0 0 {W} {H}' role='img' aria-label='{html.escape(spec.get('title', ''))}'>"]
    # 图例
    lx = padl
    legend = spec.get("legend") or (series + ([{"name": marks["name"], "style": "mark"}] if marks else [])
                                    + ([{"name": spec["band"]["name"], "style": "band"}] if spec.get("band") else [])
                                    + [{"name": rf["name"], "style": "ref"} for rf in spec.get("refs", [])])
    for s_ in legend:
        if s_["style"] == "mark":
            out.append(f"<line x1='{lx}' y1='14' x2='{lx + 16}' y2='14' stroke='#1f2328' stroke-width='2.5'/>")
        elif s_["style"] == "ref":
            out.append(f"<line x1='{lx}' y1='14' x2='{lx + 16}' y2='14' stroke='#8c959f' stroke-width='1' stroke-dasharray='5 4'/>")
        elif s_["style"] == "band":
            out.append(f"<path d='M{lx + 3} 7h10M{lx + 8} 7v14M{lx + 3} 21h10' stroke='#1f2328' stroke-width='1.2' fill='none'/>")
        elif s_.get("signed"):
            out.append(f"<rect x='{lx}' y='8' width='7' height='12' fill='{UP_COLOR}'/><rect x='{lx + 8}' y='8' width='7' height='12' fill='{DOWN_COLOR}'/>")
        else:
            f_, st, da = SERIES_STYLE[s_["style"]]
            out.append(f"<rect x='{lx}' y='8' width='16' height='12' fill='{f_}' stroke='{st}' stroke-dasharray='{da}'/>")
        out.append(f"<text x='{lx + 21}' y='18' class='lg'>{html.escape(s_['name'])}</text>")
        lx += 30 + 13 * len(s_["name"])
    y0 = y(0)
    for rf in spec.get("refs", []):   # 贯穿全图的参考线；sym=True 画 ±v 两条
        rv = val(rf["id"])
        if rv is None:
            continue
        for sg in ((1, -1) if rf.get("sym") else (1,)):
            ry = y(rv * sg)
            out.append(f"<line x1='{padl}' y1='{ry:.1f}' x2='{W - padl}' y2='{ry:.1f}' stroke='#8c959f' stroke-width='1' stroke-dasharray='5 4'/>"
                       f"<text x='{W - padl}' y='{ry - 4:.1f}' class='bd' text-anchor='end'>{'±' if rf.get('sym') and sg > 0 else ''}"
                       f"{html.escape(strip(ctx.fmt(rf['id']))) if sg > 0 else ''}</text>")
    out.append(f"<line x1='{padl}' y1='{y0:.1f}' x2='{W - padl}' y2='{y0:.1f}' stroke='#8c959f' stroke-width='1'/>")
    for ci, cat in enumerate(cats):
        gx = padl + gw * ci + (gw - bw * len(series)) / 2
        for si, s_ in enumerate(series):
            f = s_["ids"][ci]
            v = val(f)
            if v is None:
                continue
            x0 = gx + si * bw
            yt, yb = (y(v), y0) if v >= 0 else (y0, y(v))
            if s_.get("signed"):
                fill_ = stroke = UP_COLOR if v > 0 else DOWN_COLOR
                da = ""
            else:
                fill_, stroke, da = SERIES_STYLE[(s_.get("styles") or [s_["style"]] * len(cats))[ci]]
            out.append(f"<rect x='{x0 + 2:.1f}' y='{yt:.1f}' width='{bw - 4:.1f}' height='{max(yb - yt, 1):.1f}' "
                       f"fill='{fill_}' stroke='{stroke}' stroke-dasharray='{da}'/>")
            ly = yt - 5 if v >= 0 else yb + 13
            lab = strip(ctx.fmt(f))
            if spec.get("bare"):   # 单位已写在标题里，柱上只标数字
                lab = re.sub(r"\s*(亿美元|美元|个基点|个百分点|倍)$", "", lab)
            out.append(f"<text x='{x0 + bw / 2:.1f}' y='{ly:.1f}' class='vl'>{html.escape(lab)}</text>")
        band = spec.get("band")       # 误差线：以 0 为中心 ±v（如期权隐含波动），画在第一组系列的柱上
        if band and val(band["ids"][ci]) is not None:
            bv = val(band["ids"][ci])
            cx = gx + bw / 2
            ya, yb_ = y(bv), y(-bv)
            lab_ = "" if band.get("once") and ci != band["ids"].index(band["ids"][ci]) else f"±{html.escape(strip(ctx.fmt(band['ids'][ci])))}"
            out.append(f"<line x1='{cx:.1f}' y1='{ya:.1f}' x2='{cx:.1f}' y2='{yb_:.1f}' stroke='#1f2328' stroke-width='1.2'/>"
                       f"<line x1='{cx - 9:.1f}' y1='{ya:.1f}' x2='{cx + 9:.1f}' y2='{ya:.1f}' stroke='#1f2328' stroke-width='1.2'/>"
                       f"<line x1='{cx - 9:.1f}' y1='{yb_:.1f}' x2='{cx + 9:.1f}' y2='{yb_:.1f}' stroke='#1f2328' stroke-width='1.2'/>"
                       f"<text x='{cx + 12:.1f}' y='{ya + 4:.1f}' class='bd'>{lab_}</text>")
        if marks and val(marks["ids"][ci]) is not None:
            my = y(val(marks["ids"][ci]))
            x1 = gx - 4
            x2 = gx + bw * len(series) + 4
            out.append(f"<line x1='{x1:.1f}' y1='{my:.1f}' x2='{x2:.1f}' y2='{my:.1f}' stroke='#1f2328' stroke-width='2.5'/>")
        for li, line in enumerate(cat.split("\n")):
            out.append(f"<text x='{padl + gw * ci + gw / 2:.1f}' y='{H - bot + 18 + li * 15}' class='cl'>{html.escape(line)}</text>")
    out.append("</svg>")
    if spec.get("caption"):
        out.append(f"<p class='note'>{tags(ctx.fill(spec['caption']))}</p>")
    return "".join(out) + "</figure>"


def heat_bg(v: float, scale: float = 60) -> str:
    """相对现价涨跌幅着色：红涨绿跌，深浅按幅度。"""
    a = min(abs(v) / scale, 1) * 0.55 + 0.08
    rgb = "217,48,37" if v > 0 else "24,128,56"
    return f"background:rgba({rgb},{a:.2f})"

def hbars(ctx, items: list, title: str = "", sort: bool = False) -> str:
    """横向正负条形图：items = [(标签, 事实 id)]，红涨绿跌；sort=True 按数值从高到低排列。"""
    vals = [(lab, ctx.facts[f]["value"], f) for lab, f in items if f in ctx.facts]
    if sort:
        vals.sort(key=lambda x: -x[1])
    if not vals:
        return ""
    mx = max(abs(v) for _, v, _ in vals) or 1
    out = ["<div class='bars wide'>" + (f"<div class='bt-title'>{html.escape(title)}</div>" if title else "")]
    for lab, v, f in vals:
        w = abs(v) / mx * 48
        color = UP_COLOR if v > 0 else DOWN_COLOR
        left = 50 if v >= 0 else 50 - w
        out.append(f"<div class='bar'><span class='bl'>{html.escape(lab)}</span><span class='bt'>"
                   f"<i style='left:{left}%;width:{w}%;background:{color}'></i><b class='axis'></b></span>"
                   f"<span class='bv' style='color:{color}'>{ctx.fmt(f)}</span></div>")
    return "".join(out) + "</div>"


CSS = """
:root{--ink:#1f2328;--muted:#656d76;--line:#e6e8eb;--bg:#fff;--soft:#f6f8fa}
*{box-sizing:border-box}body{margin:0;background:var(--soft);color:var(--ink);font:15px/1.7 -apple-system,"PingFang SC","Noto Sans SC","Microsoft YaHei",sans-serif}
main{max-width:860px;margin:0 auto;background:var(--bg);padding:40px 44px 56px;border-left:1px solid var(--line);border-right:1px solid var(--line)}
header{border-bottom:2px solid var(--ink);padding-bottom:14px;margin-bottom:8px}
header .kicker{color:var(--muted);font-size:13px;letter-spacing:.08em}
h1{font-size:28px;margin:4px 0 6px}h2{font-size:19px;margin:34px 0 10px;padding-top:14px;border-top:1px solid var(--line)}h3{font-size:15px;margin:20px 0 6px;color:#333}
.status{display:inline-block;font-size:12px;padding:2px 8px;border-radius:10px;margin-right:6px}
.ok{background:#e6f4ea;color:#137333}.bad{background:#fce8e6;color:#c5221f}.warn{background:#fef7e0;color:#8a6100}
p.lead{font-size:17px;margin:10px 0}p.note{color:var(--muted);font-size:13px}
.tag{display:inline-block;font-size:11px;padding:0 6px;border-radius:4px;margin-right:4px;vertical-align:1px;font-weight:600}
.tag.fact{background:#e8f0fe;color:#1a56c4}.tag.view{background:#fef3e0;color:#a15c00}.tag.ours{background:#f3e8fd;color:#7b2cbf}
sup.src a{font-size:10px;color:#1a56c4;text-decoration:none;margin-left:2px}
.tw{overflow-x:auto}table{border-collapse:collapse;width:100%;font-size:13.5px;margin:8px 0}
th,td{border-bottom:1px solid var(--line);padding:7px 8px;vertical-align:top}th{background:var(--soft);font-weight:600;text-align:left}
td.r,th.r{text-align:right;white-space:nowrap}
.todo{color:#b06000;font-style:italic}
.bars{margin:10px 0 4px}.bar{display:flex;align-items:center;gap:10px;height:24px;font-size:13px}
.bar.theme .bl{font-style:italic}.bl{width:84px;text-align:right;color:#333}.bt{position:relative;flex:1;height:14px}
.bt i{position:absolute;top:0;height:14px;border-radius:2px;opacity:.85}.bt .axis{position:absolute;left:50%;top:-4px;bottom:-4px;border-left:1px solid #999}
.bv{width:64px;font-variant-numeric:tabular-nums}
footer{margin-top:36px;padding-top:12px;border-top:1px solid var(--line);color:var(--muted);font-size:12.5px}
footer li{margin:2px 0}
@media(max-width:640px){main{padding:24px 16px}.bl{width:64px}}
figure.chart{margin:16px 0 6px;padding:0}figure.chart figcaption{font-size:13px;color:#656d76;margin:0 0 2px}
figure.chart svg{width:100%;height:auto;display:block}figure.chart .lg{font-size:12px;fill:#33393f}
figure.chart .vl{font-size:11.5px;fill:#1f2328;text-anchor:middle}figure.chart .bd{font-size:11px;fill:#33393f}figure.chart .cl{font-size:12px;fill:#656d76;text-anchor:middle}
td.heat{font-variant-numeric:tabular-nums}
.bt-title{font-size:13px;color:#656d76;margin:0 0 4px}
.bars.wide .bl{width:120px;white-space:nowrap}
"""


def render(day_dir: Path, force: bool = False) -> Path:
    v = validate(day_dir)
    if v["errors"] and not force:
        print("✗ 校验未通过，拒绝发布：")
        for e in v["errors"]:
            print("  ", e)
        sys.exit(1)
    # 来源门槛：有解读稿就必须先跑 verify.py，且结果对应当前稿件、没有阻断项
    if (day_dir / "narrative.json").exists() and not force:
        import hashlib
        vp = day_dir / "verify.json"
        if not vp.exists():
            print("✗ 没有 verify.json：先运行 python verify.py", day_dir)
            sys.exit(1)
        g = json.loads(vp.read_text()).get("gate", {})
        sha = hashlib.sha256((day_dir / "narrative.json").read_bytes()).hexdigest()
        if g.get("narrative_sha") != sha:
            print("✗ verify.json 不是当前稿件的核对结果（稿件改过），重新运行 python verify.py", day_dir)
            sys.exit(1)
        if not g.get("passed"):
            print("✗ 来源核对未通过，拒绝发布：")
            for b in g.get("blocking", []):
                print("  ", b)
            sys.exit(1)
    ctx = Ctx(day_dir)
    D = build(ctx)
    A = ctx.A
    if v["errors"]:
        status = f"<span class='status bad'>校验未通过 {len(v['errors'])} 处 · 草稿</span>"
    else:
        status = "<span class='status ok'>数字校验通过</span>"
    ext = len(v["external_numbers"])
    vp = day_dir / "verify.json"
    ver, cit, VJ = {}, {}, {}
    if vp.exists():
        VJ = json.loads(vp.read_text())
        ver = {it["sentence"]: it for it in VJ["items"]}
        cit = {c["sentence"]: c for c in VJ.get("cited", [])}

    def ext_status(x):
        p = ver.get(x["sentence"], {}).get("status")
        if p in ("已核", "原文未找到", "部分核到"):
            return p
        c = cit.get(x["sentence"], {}).get("status")
        return c if c in ("多源印证", "引文一致", "引文不符") else "待核"
    st = [ext_status(x) for x in v["external_numbers"]]
    n_ok, n_bad = st.count("已核"), st.count("原文未找到") + st.count("引文不符")
    n_quote = st.count("多源印证") + st.count("引文一致")
    n_todo = ext - n_ok - n_bad - n_quote
    if n_ok:
        status += f"<span class='status ok'>对照原始公告已核 {n_ok} 句</span>"
    if n_quote:
        status += f"<span class='status ok'>与媒体原文核对一致 {n_quote} 句</span>"
    if n_bad:
        status += f"<span class='status bad'>与原文不符 {n_bad} 句</span>"
    if n_todo:
        status += f"<span class='status warn'>外部来源数字 {n_todo} 句待核</span>"

    def ext_li(x):
        it = ver.get(x["sentence"], {})
        tag = ext_status(x)
        extra = ""
        if it.get("primary"):
            extra = f" · <a href='{html.escape(it['primary']['url'])}'>{html.escape(it['primary']['label'])}</a>"
        if it.get("missing") and tag in ("部分核到", "原文未找到"):
            extra += f" · 原文未找到：{html.escape('、'.join(it['missing']))}"
        return (f"<li style='margin-left:16px'><b>[{tag}]</b> {html.escape(strip(ctx.fill(x['sentence'])))}{extra}</li>")
    mode = "AI 解读版" if ctx.N else "纯数据版"
    head = (f"<header><div class='kicker'>美股深度日报 · {mode} · 自动生成</div>"
            f"<h1>{A['date'][:4]} 年 {int(A['date'][5:7])} 月 {int(A['date'][8:])} 日（周{A['weekday']}）</h1>"
            f"<p class='byline'>{html.escape(C.BYLINE)}</p>{status}</header>")
    foot = ("<footer><strong>校验报告</strong><ul>"
            f"<li>事实库 {len(ctx.facts)} 条；正文引用事实 {v['tokens']} 处，全部由程序填数。</li>"
            + ("<li>来源门槛：通过（没有与公告原文或来源原文不符的数字和说法，所有媒体来源均存有原文片段）。</li>" if VJ.get("gate", {}).get("passed") else "")
            + f"<li>外部来源数字 {ext} 句（来自新闻或公告）。程序会到公司原始公告（SEC 8-K 及附件）里查找这些数字："
            "已核 = 公司公告原文里找到；引文一致 / 多源印证 = 与所引媒体原文片段一致（一家 / 两家以上）；原文未找到、引文不符 = 需要改写；待核 = 没有可对照的原文：</li>"
            + "".join(ext_li(x) for x in v["external_numbers"])
            + (("<li>来源核对（所有带来源编号的句子）：" + "，".join(f"{k} {n} 句" for k, n in VJ["cited_counts"].items() if n)
                + "。定性陈述没有数字或英文关键词，只能人工核对。</li>") if VJ.get("cited_counts") else "")
            + "".join(f"<li class='todo'>{html.escape(e)}</li>" for e in v["errors"])
            + "<li>标签说明：<span class='tag fact'>事实</span>可核对的数据或公告；<span class='tag view'>解读</span>机构或媒体观点，注明出处；"
              "<span class='tag ours'>本报判断</span>日报自己的推断，日后复盘。</li>"
            "<li>本日报仅做信息整理与解读，不构成投资建议。</li></ul></footer>")
    page = (f"<!DOCTYPE html><html lang='zh-CN'><head><meta charset='utf-8'><meta name='viewport' content='width=device-width,initial-scale=1'>"
            f"<title>美股深度日报 {A['date']}</title>"
            "<meta name='claude:search' content='每日自动生成的中文美股深度日报：指数与板块表现、美联储与跨资产联动、个股异动归因、历史对照统计和下一交易日关注清单。"
            "每个数字来自事实库并经程序校验，事实、解读与本报判断分开标注。类似财经媒体的收盘日报或券商晨报。'>" f"<style>{CSS}{C.brand_css()}</style></head><body><main>{head}{D.html()}{foot}</main></body></html>")
    # 渲染规则 R1（与研究报告共用 selfcheck.RENDER）：方向词后带正负号、单位重复、“-0%”等，阻断
    import selfcheck as SC
    r1 = SC.render_issues(html.unescape(re.sub(r"<[^>]+>", "\n", page)))
    if r1:
        for x in r1:
            print(f"✗ R1 {x['suggest']}：「{x['text']}」")
        if not force:
            print("✗ 渲染规则未通过，拒绝写出（修改 narrative.json 后重跑；确属误报时用 --force 并在 issues.md 记录）")
            sys.exit(2)
    # 自检：模板占位符未替换或页面过小，说明渲染出错，拒绝写出
    if len(page) < 5000 or "{CSS}" in page or "{{" in page:
        print("✗ 渲染自检失败：页面过小或含未替换的占位符")
        sys.exit(2)
    out_html = day_dir / "report.html"
    out_html.write_text(page)
    (day_dir / "report.md").write_text(f"# 美股深度日报 · {A['date']}（{mode}）\n\n*{C.BYLINE}*\n\n" + D.md())
    print(f"[render] {out_html}  （{mode}；错误 {len(v['errors'])}，待核 {ext}）")
    return out_html


if __name__ == "__main__":
    render(Path(sys.argv[1]), "--force" in sys.argv)
