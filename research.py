"""个股研究报告（财报前瞻 / 点评）：校验 → 核对来源 → 出稿。与日报共用同一套规则。

目录 research/<报告>/ 下：
    build.py        取数脚本：公告数字按标签从原文抓取，行情和预期来自雅虎，派生数字在脚本里计算
    facts.json      事实库（build.py 生成）
    narrative.json  正文：数字写 {{事实 id}}；来自公告或媒体的数字带 [S1] 这类来源编号
    report.html     成品（本脚本生成）
    verify.json     来源核对结果（本脚本生成）

发布门槛（不满足就拒绝出稿，--force 只能出草稿）
    1. 数字校验（validate.py）：没有来源的裸数字、不存在的事实 id、没有来源的【解读】都是错误；
    2. 引用公司公告（一手官方）的句子：句中每个数字都要能在公告原文里找到（允许正常四舍五入）；
    3. 引用媒体的句子：数字和英文关键词要出现在存下的原文片段（quote）里；每个媒体来源都必须有 quote。

用法：python research.py research/orcl-fy27q2-preview [--force]
"""
from __future__ import annotations

import hashlib
import html
import json
import re
import sys
from pathlib import Path

import config as C
import render as R
import selfcheck as SC
from validate import SENT_SPLIT, WL, validate, walk
from verify import CITE, anchors, fetch, quote_has, variants

DOC_NUM = re.compile(r"(\$)?\s?\(?(\d[\d,]*(?:\.\d+)?)\s?\)?\s*(billion|million|%|percent|times|x\b)?", re.I)


# ---------------------------------------------------------------- 公告原文核对（允许四舍五入）
def doc_numbers(text: str) -> list[tuple[float, str, bool]]:
    out = []
    for m in DOC_NUM.finditer(text):
        try:
            v = float(m.group(2).replace(",", ""))
        except ValueError:
            continue
        out.append((v, (m.group(3) or "").lower(), bool(m.group(1))))
    return out


def in_doc(raw: str, unit: str | None, text: str, nums: list) -> bool:
    low = text.lower()
    if any(re.search(rf"(?<![\d.,]){re.escape(x.lower())}(?![\d])", low) for x in variants(raw, unit) + [raw]):
        return True
    v = float(raw.replace(",", ""))
    d = len(raw.split(".")[1]) if "." in raw else 0
    tol = 0.5 * 10 ** -d + 1e-9
    for x, u, dollar in nums:
        if unit in ("亿美元", "亿"):
            if u == "billion" and abs(x - v / 10) <= tol / 10:
                return True
            if u in ("million", "") and x >= 100 and abs(x - v * 100) <= tol * 100:
                return True
        elif unit in ("%", "个百分点"):
            if u in ("%", "percent") and abs(x - v) <= tol:
                return True
        elif unit == "美元":
            if dollar and abs(x - v) <= tol:
                return True
    return False


def verify_report(d: Path) -> dict:
    nar = json.loads((d / "narrative.json").read_text())
    sources = {s["id"]: s for s in nar.get("sources", [])}
    docs = {}
    for sid, s in sources.items():
        if s.get("type") == "一手官方" and s.get("url"):
            try:
                t = fetch(s["url"])
                docs[sid] = (t, doc_numbers(t))
            except Exception as e:  # noqa: BLE001
                s["fetch_error"] = str(e)[:100]
    cited, blocking = [], []
    for path, text in walk({k: v for k, v in nar.items() if k != "sources"}):
        for sent in (x for chunk in SENT_SPLIT.split(text) for x in re.split(r"(?<=[a-z0-9\]]\.)\s+", chunk)):
            ids = CITE.findall(sent)
            if not ids:
                continue
            nums = anchors(WL.sub("", sent))[0]
            found_p, found_q, missing = [], [], []
            for raw, unit in nums:
                label = raw + (unit or "")
                if any(in_doc(raw, unit, *docs[i]) for i in ids if i in docs):
                    found_p.append(label)
                elif any(sources.get(i, {}).get("quote") and not quote_has(sources[i]["quote"].lower(), [(raw, unit)], [])[1]
                         for i in ids):
                    found_q.append(label)
                else:
                    missing.append(label)
            if not nums:
                st = "定性陈述"
            elif missing:
                st = "原文未找到"
            elif found_q:
                st = "引文一致"
            else:
                st = "一手已核"
            r = {"where": path, "sentence": sent.strip(), "sources": ids, "status": st,
                 "found": found_p + found_q, "missing": missing}
            cited.append(r)
            if missing:
                blocking.append(f"{path}：{missing} 在所引来源 {ids} 的原文里找不到 ——「{sent.strip()[:50]}」")
    for sid, s in sources.items():
        if s.get("type") != "一手官方" and not s.get("quote"):
            blocking.append(f"来源 {sid} 没有原文片段（quote）")
        if s.get("fetch_error"):
            blocking.append(f"来源 {sid} 原文打不开：{s['fetch_error']}")
    per = {}
    for sid, s in sources.items():
        rs = [r for r in cited if sid in r["sources"]]
        if s.get("type") == "一手官方":
            per[sid] = "公告原文已核" if any(r["status"] == "一手已核" for r in rs) else "一手官方"
        elif any(r["status"] == "原文未找到" for r in rs):
            per[sid] = "引文不符"
        else:
            per[sid] = "引文已核对" if any(r["status"] == "引文一致" for r in rs) else "仅定性引用"
    res = {"cited": cited, "sources": per,
           "counts": {k: sum(r["status"] == k for r in cited) for k in ("一手已核", "引文一致", "定性陈述", "原文未找到")},
           "gate": {"passed": not blocking, "blocking": blocking,
                    "narrative_sha": hashlib.sha256((d / "narrative.json").read_bytes()).hexdigest()}}
    (d / "verify.json").write_text(json.dumps(res, ensure_ascii=False, indent=1))
    return res


# ---------------------------------------------------------------- 排版
class Ctx(R.Ctx):
    def __init__(self, facts):  # noqa: D401  只需要事实库
        self.facts = facts


def bars(ctx: Ctx, items: list, title: str = "") -> str:
    vals = [(lab, ctx.facts[f]["value"], f) for lab, f in items if f in ctx.facts]
    mx = max(abs(v) for _, v, _ in vals) or 1
    out = [f"<div class='bars'>" + (f"<div class='bt-title'>{html.escape(title)}</div>" if title else "")]
    for lab, v, f in vals:
        w = abs(v) / mx * 48
        color = R.UP_COLOR if v > 0 else R.DOWN_COLOR
        left = 50 if v >= 0 else 50 - w
        out.append(f"<div class='bar'><span class='bl'>{html.escape(lab)}</span><span class='bt'>"
                   f"<i style='left:{left}%;width:{w}%;background:{color}'></i><b class='axis'></b></span>"
                   f"<span class='bv' style='color:{color}'>{ctx.fmt(f)}</span></div>")
    return "".join(out) + "</div>"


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
                                    + ([{"name": spec["band"]["name"], "style": "band"}] if spec.get("band") else []))
    for s_ in legend:
        if s_["style"] == "mark":
            out.append(f"<line x1='{lx}' y1='14' x2='{lx + 16}' y2='14' stroke='#1f2328' stroke-width='2.5'/>")
        elif s_["style"] == "band":
            out.append(f"<path d='M{lx + 3} 7h10M{lx + 8} 7v14M{lx + 3} 21h10' stroke='#1f2328' stroke-width='1.2' fill='none'/>")
        elif s_.get("signed"):
            out.append(f"<rect x='{lx}' y='8' width='7' height='12' fill='{R.UP_COLOR}'/><rect x='{lx + 8}' y='8' width='7' height='12' fill='{R.DOWN_COLOR}'/>")
        else:
            f_, st, da = SERIES_STYLE[s_["style"]]
            out.append(f"<rect x='{lx}' y='8' width='16' height='12' fill='{f_}' stroke='{st}' stroke-dasharray='{da}'/>")
        out.append(f"<text x='{lx + 21}' y='18' class='lg'>{html.escape(s_['name'])}</text>")
        lx += 30 + 13 * len(s_["name"])
    y0 = y(0)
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
                fill_ = stroke = R.UP_COLOR if v > 0 else R.DOWN_COLOR
                da = ""
            else:
                fill_, stroke, da = SERIES_STYLE[(s_.get("styles") or [s_["style"]] * len(cats))[ci]]
            out.append(f"<rect x='{x0 + 2:.1f}' y='{yt:.1f}' width='{bw - 4:.1f}' height='{max(yb - yt, 1):.1f}' "
                       f"fill='{fill_}' stroke='{stroke}' stroke-dasharray='{da}'/>")
            ly = yt - 5 if v >= 0 else yb + 13
            out.append(f"<text x='{x0 + bw / 2:.1f}' y='{ly:.1f}' class='vl'>{html.escape(R.strip(ctx.fmt(f)))}</text>")
        band = spec.get("band")       # 误差线：以 0 为中心 ±v（如期权隐含波动），画在第一组系列的柱上
        if band and val(band["ids"][ci]) is not None:
            bv = val(band["ids"][ci])
            cx = gx + bw / 2
            ya, yb_ = y(bv), y(-bv)
            out.append(f"<line x1='{cx:.1f}' y1='{ya:.1f}' x2='{cx:.1f}' y2='{yb_:.1f}' stroke='#1f2328' stroke-width='1.2'/>"
                       f"<line x1='{cx - 9:.1f}' y1='{ya:.1f}' x2='{cx + 9:.1f}' y2='{ya:.1f}' stroke='#1f2328' stroke-width='1.2'/>"
                       f"<line x1='{cx - 9:.1f}' y1='{yb_:.1f}' x2='{cx + 9:.1f}' y2='{yb_:.1f}' stroke='#1f2328' stroke-width='1.2'/>"
                       f"<text x='{cx + 12:.1f}' y='{ya + 4:.1f}' class='bd'>±{html.escape(R.strip(ctx.fmt(band['ids'][ci])))}</text>")
        if marks and val(marks["ids"][ci]) is not None:
            my = y(val(marks["ids"][ci]))
            x1 = gx - 4
            x2 = gx + bw * len(series) + 4
            out.append(f"<line x1='{x1:.1f}' y1='{my:.1f}' x2='{x2:.1f}' y2='{my:.1f}' stroke='#1f2328' stroke-width='2.5'/>")
        for li, line in enumerate(cat.split("\n")):
            out.append(f"<text x='{padl + gw * ci + gw / 2:.1f}' y='{H - bot + 18 + li * 15}' class='cl'>{html.escape(line)}</text>")
    out.append("</svg>")
    if spec.get("caption"):
        out.append(f"<p class='note'>{R.tags(ctx.fill(spec['caption']))}</p>")
    return "".join(out) + "</figure>"


def heat_bg(v: float, scale: float = 60) -> str:
    """相对现价涨跌幅着色：红涨绿跌，深浅按幅度。"""
    a = min(abs(v) / scale, 1) * 0.55 + 0.08
    rgb = "217,48,37" if v > 0 else "24,128,56"
    return f"background:rgba({rgb},{a:.2f})"


EXTRA_CSS = """
.meta{color:var(--muted);font-size:13px;margin:4px 0 0}
.en{background:#f6f8fa;border-left:3px solid #8c959f;padding:10px 14px;font-size:14px;color:#33393f;margin:14px 0}
.en b{display:block;font-size:12px;letter-spacing:.06em;color:#656d76;margin-bottom:2px}
.kp{background:#fff8e6;border:1px solid #f0dca8;border-radius:6px;padding:10px 16px;margin:12px 0}
.kp li{margin:4px 0}
.bt-title{font-size:13px;color:#656d76;margin:0 0 4px}
.bars .bl{width:110px}
figure.chart{margin:16px 0 6px;padding:0}figure.chart figcaption{font-size:13px;color:#656d76;margin:0 0 2px}
figure.chart svg{width:100%;height:auto;display:block}figure.chart .lg{font-size:12px;fill:#33393f}
figure.chart .vl{font-size:11.5px;fill:#1f2328;text-anchor:middle}figure.chart .bd{font-size:11px;fill:#33393f}figure.chart .cl{font-size:12px;fill:#656d76;text-anchor:middle}
td.heat{font-variant-numeric:tabular-nums}
table.judge td:first-child{width:30%}table.judge td:nth-child(2){width:34%}\ntable:not(.judge) td:first-child,table.judge td:nth-child(3),table.judge td:nth-child(5),table.judge th{white-space:nowrap}
"""


def build_html(d: Path, v: dict, vr: dict, sc: dict) -> str:
    F = json.loads((d / "facts.json").read_text())
    ctx = Ctx(F["facts"])
    N = json.loads((d / "narrative.json").read_text())
    fill = ctx.fill
    D = R.Doc()
    if N.get("summary_zh"):
        D.raw(f"<div class='en'><b>摘要</b>{R.tags(fill(N['summary_zh']))}</div>", "> " + R.strip(fill(N["summary_zh"])))
    if N.get("summary_en"):
        en = R.strip(fill(N["summary_en"]))
        D.raw(f"<div class='en'><b>SUMMARY</b>{html.escape(en)}</div>", "> " + en)
    if N.get("key_points"):
        D.raw("<div class='kp'><strong>核心结论</strong><ul>" + "".join(f"<li>{R.tags(fill(x))}</li>" for x in N["key_points"]) + "</ul></div>",
              "**核心结论**\n\n" + "\n".join(f"- {R.strip(fill(x))}" for x in N["key_points"]))
    for sec in N.get("sections", []):
        D.h(2, html.escape(sec["h"]))
        for b in sec.get("blocks", []):
            if "h3" in b:
                D.h(3, html.escape(b["h3"]))
            elif "p" in b:
                D.p(fill(b["p"]))
            elif "note" in b:
                D.p(fill(b["note"]), "note")
            elif "ul" in b:
                D.ul([fill(x) for x in b["ul"]])
            elif "table" in b:
                t = b["table"]
                if t.get("heat"):   # 热力表：heat 与 rows 同形，给出着色依据的事实 id（第一列为行标签，取 null）
                    hd = "".join(f"<th>{html.escape(R.strip(fill(h)))}</th>" for h in t["head"])
                    body = "".join("<tr>" + "".join(
                        f"<td class='heat' style='text-align:right;{heat_bg(ctx.facts[hid]['value'])}'>{R.tags(fill(c))}</td>" if hid
                        else f"<td>{R.tags(fill(c))}</td>" for c, hid in zip(r, hr)) + "</tr>" for r, hr in zip(t["rows"], t["heat"]))
                    D.raw(f"<div class='tw'><table><thead><tr>{hd}</tr></thead><tbody>{body}</tbody></table></div>",
                          "\n".join("| " + " | ".join(R.strip(fill(c)) for c in r) + " |" for r in [t["head"]] + t["rows"]))
                else:
                    D.table([R.strip(fill(h)) for h in t["head"]], [[fill(c) for c in r] for r in t["rows"]], t.get("align"))
            elif "cols" in b:
                D.raw(cols(ctx, b["cols"]), "")
            elif "bars" in b:
                D.raw(bars(ctx, b["bars"], b.get("title", "")), "")
    if N.get("judgments"):
        D.h(2, "本报判断（财报后检验）")
        D.p("各项判断在发布时即确定检验方法与日期，财报后依据实际结果评定，不作事后修改。", "note")
        rows = [[fill(j["text"]), fill(j.get("why", "")), j["check_by"], fill(j["method"]), j.get("result", "待检验")] for j in N["judgments"]]
        D.raw("<div class='tw'><table class='judge'><thead><tr><th>判断</th><th>理由</th><th>检验日</th><th>检验方法</th><th>结果</th></tr></thead><tbody>"
              + "".join("<tr>" + "".join(f"<td>{R.tags(c)}</td>" for c in r) + "</tr>" for r in rows) + "</tbody></table></div>",
              "\n".join(f"- {R.strip(r[0])}理由：{R.strip(r[1])}（{r[2]} 检验：{R.strip(r[3])}）" for r in rows))
    # 来源
    D.h(2, "来源")
    labels = {"公告原文已核": "，正文数字已与原文核对", "引文已核对": "，引文已核对", "仅定性引用": "，定性引用", "引文不符": "，引文不符"}
    src = []
    for s in N.get("sources", []):
        st = vr["sources"].get(s["id"], "")
        src.append(f"<span id='{s['id']}'>{s['id']}</span> <a href='{html.escape(s['url'])}'>{html.escape(s['title'])}</a>"
                   f"（{s.get('type', '媒体')}{labels.get(st, '')}）")
    used = {}
    for f in F["facts"].values():
        used.setdefault(f["source"], f["url"])
    src.append("事实库数字出处：" + "；".join(f"<a href='{html.escape(u)}'>{html.escape(k)}</a>" if u else html.escape(k) for k, u in used.items()))
    D.ul(src)

    c = vr["counts"]
    badges = ["<span class='status ok'>数字校验通过</span>" if not v["errors"] else f"<span class='status bad'>校验未通过 {len(v['errors'])} 处 · 草稿</span>"]
    if c["一手已核"]:
        badges.append(f"<span class='status ok'>对照公司公告已核 {c['一手已核']} 句</span>")
    if c["引文一致"]:
        badges.append(f"<span class='status ok'>与媒体原文核对一致 {c['引文一致']} 句</span>")
    badges.append("<span class='status ok'>来源门槛通过</span>" if vr["gate"]["passed"] else "<span class='status bad'>来源门槛未通过 · 草稿</span>")
    badges.append("<span class='status ok'>自查通过</span>" if sc["passed"] else f"<span class='status bad'>自查未通过 {len(sc['blocking'])} 处 · 草稿</span>")
    head = (f"<header><div class='kicker'>{html.escape(N['kicker'])}</div><h1>{html.escape(N['title'])}</h1>"
            f"<p class='byline'>{html.escape(C.BYLINE)}</p>{''.join(badges)}"
            f"<p class='meta'>{html.escape(N.get('meta', ''))}</p></header>")
    lead = f"<p class='lead'><strong>{R.tags(fill(N['headline']))}</strong></p>" if N.get("headline") else ""
    foot = ("<footer><strong>校验报告</strong><ul>"
            f"<li>事实库 {len(F['facts'])} 条：公告数字由程序按表格标签从 SEC 公告原文抓取，行情与一致预期来自雅虎财经，派生数字在取数脚本中计算（见 build.py）。正文引用事实 {v['tokens']} 处，全部由程序填数。</li>"
            f"<li>引用来源的句子 {len(vr['cited'])} 句：对照公司公告原文已核 {c['一手已核']} 句，与媒体原文片段一致 {c['引文一致']} 句，定性陈述 {c['定性陈述']} 句，找不到 {c['原文未找到']} 句。</li>"
            f"<li>发布前自查（自动）：渲染错误、书面语规范、“未查到”须有覆盖整个窗口期（{html.escape(N.get('window', {}).get('start', ''))} 至 {html.escape(N.get('window', {}).get('end', ''))}）的检索记录、概括性表述须有依据、数据集时效。阻断项 {len(sc['blocking'])} 处，提示 {len(sc['warnings'])} 处；检索记录见 search_log.json。</li>"
            + (f"<li>口径检验（自动）：{sc['basis']['标注统计期']} 条事实标注统计期，{sc['basis']['带算式的派生数字']} 个派生数字按算式重算，"
               f"{sc['basis']['恒等式与双源核对']} 项恒等式与双源核对（公告与雅虎财务报表）；同时检查同比与环比用语、财年与自然年口径披露、表头期间与数字是否一致。</li>"
               if sc.get('basis', {}).get('标注统计期') else "")
            + "<li>标签：<span class='tag fact'>事实</span>可核对的数据或公告；<span class='tag view'>解读</span>机构或媒体观点，必有来源；<span class='tag ours'>本报判断</span>本报推断，写成日后可检验的句子。</li>"
            "<li>本报告为研究样本，仅做信息整理与分析，不构成投资建议。</li></ul></footer>")
    css = R.CSS + EXTRA_CSS + C.brand_css()
    page = (f"<!DOCTYPE html><html lang='zh-CN'><head><meta charset='utf-8'><meta name='viewport' content='width=device-width,initial-scale=1'>"
            f"<title>{html.escape(N['title'])}</title><style>{css}</style></head><body><main>{head}{lead}{D.html()}{foot}</main></body></html>")
    (d / "report.md").write_text(f"# {N['title']}\n\n*{C.BYLINE}*\n\n" + (R.strip(fill(N.get('headline', ''))) + "\n\n") + D.md())
    return page


def main(d: Path, force: bool) -> None:
    v = validate(d)
    vr = verify_report(d)
    page = build_html(d, v, vr, {"passed": True, "blocking": [], "warnings": []})
    sc = SC.run(d, html.unescape(re.sub(r"<[^>]+>", "\n", page)))     # 自查：成品文字 + 正文规则
    SC.show(sc)
    print(f"[research] 事实引用 {v['tokens']} 处；数字校验错误 {len(v['errors'])} 条；来源核对 {vr['counts']}")
    for e in v["errors"]:
        print("  ✗", e)
    for b in vr["gate"]["blocking"]:
        print("  ✗ 来源：", b)
    if (v["errors"] or not vr["gate"]["passed"] or not sc["passed"]) and not force:
        print("✗ 未通过发布门槛，拒绝出稿")
        sys.exit(1)
    (d / "report.html").write_text(build_html(d, v, vr, sc))
    print(f"[research] → {d / 'report.html'}")


if __name__ == "__main__":
    main(Path(sys.argv[1]), "--force" in sys.argv)
