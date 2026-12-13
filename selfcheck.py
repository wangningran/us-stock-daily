"""发布前自查：把人工复核中发现过的问题类型固化为规则，自动执行。

规则来源（每条都对应一次实际发生过的问题）：
  R1 渲染   正负号重复（“高 +132%”）、单位重复（“1.2 倍 个季度”）、未替换的 {{事实 id}}
  R2 书面语 口语化表述（“很说明问题”“说白了”“钱从哪来”），给出替换建议
  R3 检索   每处“未查到”须有检索记录，且检索区间覆盖整个分析窗口
           （曾因只检索 10 月以后，漏掉 9 月 24 日的项目不可抗力通知）
  R4 概括   “多数”“全部”“没有一家”等概括性表述，须有来源、事实 id 或指向表格
           （曾写出“多数目标价按 20 倍以上定价”，没有数据支持）
  R5 时效   数据集最后一条记录距报告日期过久时，正文须写明截止日期
           （雅虎机构评级记录止于 11 月 2 日）
  R6 版式   表格列数、段落长度（警告）
  R7—R12 口径（见 basis.py）：派生数字重算、期间对齐、正文与表格口径、恒等式与双源核对、比率范围

研究报告：R1—R5 为阻断项，进入发布门槛；R6 为警告。
日报：verify.py 调用 R2、R4，作为警告记录，不阻断定时任务。

用法：python selfcheck.py <报告目录>
"""
from __future__ import annotations

import json
import re
import sys
from datetime import date
from pathlib import Path

import basis
from validate import walk

TOKEN = re.compile(r"\{\{[^}]+\}\}")
CITE = re.compile(r"\[S\d+\]")
SENT = re.compile(r"(?<=[。！？；\n])")

# ---------------------------------------------------------------- R1 渲染
RENDER = [
    (re.compile(r"\{\{[^}]*\}\}"), "未替换的事实 id"),
    # “涨跌”不含方向，“最高/最低”指盘中位置，后面带正负号是正常写法
    (re.compile(r"(?:(?<!最)高|(?<!最)低|升|降|涨(?!跌)|(?<!涨)跌|增加|减少|上调|下调|增长|下降|下跌|上涨)[ \t]*(?:约|了)?[ \t]*[+\-−]\d"), "方向词后又带正负号"),
    (re.compile(r"[+\-−]{2}\d"), "正负号重复"),
    (re.compile(r"倍[ \t]*个|%[ \t]*%|美元[ \t]*美元|亿美元[ \t]*亿|个基点[ \t]*个基点"), "单位重复"),
    (re.compile(r"\bnan\b|None|undefined"), "空值"),
    # 来源：甲骨文前瞻敏感性表，-0.04% 四舍五入后渲染为“-0%”
    (re.compile(r"[+\-−]0(?:\.0+)?%"), "四舍五入为零却带正负号"),
    # 来源：博通点评初稿，新覆盖机构的“原目标价”缺失被填成 0，渲染为“0 美元 → 490 美元”
    (re.compile(r"(?<![\d.])0(?:\.0+)?[ \t]*美元[ \t]*→"), "缺失值被填成 0"),
]

# ---------------------------------------------------------------- R2 书面语（口语 → 建议）
COLLOQUIAL = {
    "很说明问题": "值得关注", "说白了": "（删除）", "其实": "（删除）", "大概率": "可能性较大",
    "很直接": "（删除）", "很清楚": "较为清晰", "真正的": "（删除或改为“核心的”）", "本身不是问题": "影响有限",
    "怎么补": "如何弥补", "钱从哪来": "资金来源", "钱从哪里来": "资金来源", "下一笔钱": "后续资金",
    "涨不涨": "是否增长", "赚不赚钱": "盈利能力", "能不能": "能否", "有没有": "是否", "是不是": "是否",
    "要看的": "关注点", "本季要看": "本季关注", "还要注意": "需要指出", "这件事": "该事项",
    "这张表说明": "上表显示", "这么": "如此", "哪怕": "即使", "不算差": "仍属正常", "扣掉": "扣除",
    "用掉": "使用完毕", "一路": "持续", "好几倍": "数倍", "差不多": "大致相当", "粗略地说": "粗略估算",
    "不太会": "不大可能", "没人": "无一家机构", "没动": "基本未变", "调完之后": "下调后", "先看结论": "核心结论",
    "几点读法": "可从以下几方面理解", "跌得最多": "跌幅最大", "站在一起": "表现接近", "一起跌": "同步下跌",
    "一起": "同步/共同", "给买入": "给予买入评级", "考题": "关注点/检验事项", "撑": "支撑", "扛": "承受",
    "砸": "（改写）", "挺": "（删除）", "蛮": "（删除）", "啥": "什么", "咋": "如何", "咱们": "（删除）",
    "我们认为": "本报认为", "吧": "（删除）", "嘛": "（删除）", "啊": "（删除）", "反正": "（删除）",
    "老实说": "（删除）", "说到底": "归根结底", "搞": "（改写）", "弄": "（改写）", "借多少钱": "借款规模",
    "花钱": "支出", "缺钱": "资金缺口", "这笔钱": "该笔资金", "钱": "资金",
}
EXCEPT = {"撑": "(?<!支)撑", "钱": "(?<!价)钱", "一起": "一起(?!诉)"}   # 避免误伤“支撑”等正式用语
COLLOQ_RE = re.compile("|".join(EXCEPT.get(k, re.escape(k)) for k in sorted(COLLOQUIAL, key=len, reverse=True)))

# ---------------------------------------------------------------- R4 概括性表述
SWEEPING = re.compile(r"多数|大多数|普遍|全部|均已|所有|一致认为|没有一家|无一家|无一例外|一律|始终|从未|绝大部分")
POINTS_TO_TABLE = re.compile(r"见上表|见下表|上表|下表|表中|表格|见第.部分")

NOT_FOUND = re.compile(r"未查到|未能核实|没有查到|未检索到")


def prose(nar: dict):
    """正文字符串（不含来源清单、表格对齐、条形图的事实 id）。"""
    for path, text in walk({k: v for k, v in nar.items() if k not in ("sources", "window")}):
        if path.endswith(".align") or re.search(r"\.align\[\d+\]$", path) or re.search(r"\.bars\[\d+\]\[1\]$", path) or re.search(r"\.(ids|heat)\[\d+\](\[\d+\])?$", path):
            continue
        yield path, text


def style_issues(nar: dict) -> list[dict]:
    out = []
    for path, text in prose(nar):
        for m in COLLOQ_RE.finditer(TOKEN.sub("", text)):
            out.append({"rule": "R2", "where": path, "text": m.group(0), "suggest": COLLOQUIAL[m.group(0)]})
    return out


def sweeping_issues(nar: dict) -> list[dict]:
    out = []
    for path, text in prose(nar):
        for sent in SENT.split(text):
            if SWEEPING.search(sent) and not (CITE.search(sent) or TOKEN.search(sent) or POINTS_TO_TABLE.search(sent)):
                out.append({"rule": "R4", "where": path, "text": sent.strip()[:80],
                            "suggest": "补来源 [Sn]、事实 id，或写明“见上表”；无法支持则改为具体陈述"})
    return out


def notfound_issues(nar: dict, log: list[dict], window: dict) -> list[dict]:
    out = []
    for path, text in prose(nar):
        for sent in SENT.split(text):
            if not NOT_FOUND.search(sent):
                continue
            hits = [e for e in log if any(k in sent for k in e.get("keywords", []))]
            if not hits:
                out.append({"rule": "R3", "where": path, "text": sent.strip()[:80],
                            "suggest": "在 search_log.json 中登记该主题的检索（keywords 需出现在本句）"})
                continue
            if not any(e.get("scope") == "claim" or (e["from"] <= window["start"] and e["to"] >= window["end"]) for e in hits):
                rng = "；".join(f"{e['from']}—{e['to']}" for e in hits)
                out.append({"rule": "R3", "where": path, "text": sent.strip()[:80],
                            "suggest": f"检索区间 {rng} 未覆盖分析窗口 {window['start']}—{window['end']}，需补查"})
    return out


def freshness_issues(nar: dict, facts: dict, asof: str) -> list[dict]:
    out = []
    body = "".join(t for _, t in prose(nar))
    for name, c in facts.get("coverage", {}).items():
        gap = (date.fromisoformat(asof) - date.fromisoformat(c["last"])).days
        if gap > c.get("max_gap_days", 14):
            m, d = int(c["last"][5:7]), int(c["last"][8:10])
            if not re.search(rf"{m} ?月 ?{d} ?日|{c['last']}", body):
                out.append({"rule": "R5", "where": name, "text": f"最后一条记录 {c['last']}，距 {asof} 已 {gap} 天",
                            "suggest": f"正文须写明“{m} 月 {d} 日之后没有新记录”并说明补充来源"})
    return out


def layout_issues(nar: dict) -> list[dict]:
    out = []
    for path, text in prose(nar):
        if re.search(r"\.p$|\.note$", path) and len(TOKEN.sub("〇〇〇〇", text)) > 280:
            out.append({"rule": "R6", "where": path, "text": text[:40], "suggest": "段落过长，拆分"})
    def tables(node, path=""):
        if isinstance(node, dict):
            if "head" in node and "rows" in node:
                yield path, node
            for k, v in node.items():
                yield from tables(v, f"{path}.{k}")
        elif isinstance(node, list):
            for i, v in enumerate(node):
                yield from tables(v, f"{path}[{i}]")
    for path, t in tables(nar.get("sections", [])):
        if len(t["head"]) > 5:
            out.append({"rule": "R6", "where": path, "text": f"{len(t['head'])} 列", "suggest": "窄屏会横向滚动，合并列"})
    return out


def render_issues(text: str) -> list[dict]:
    out = []
    for rx, msg in RENDER:
        for m in rx.finditer(text):
            ctx = text[max(0, m.start() - 15):m.end() + 10].replace("\n", " ")
            out.append({"rule": "R1", "where": "成品", "text": ctx, "suggest": msg})
    return out


def run(d: Path, rendered_text: str | None = None) -> dict:
    nar = json.loads((d / "narrative.json").read_text())
    F = json.loads((d / "facts.json").read_text())
    window = nar.get("window") or {"start": F.get("asof"), "end": F.get("asof")}
    logp = d / "search_log.json"
    log = json.loads(logp.read_text()) if logp.exists() else []
    blocking = (style_issues(nar) + sweeping_issues(nar) + notfound_issues(nar, log, window)
                + freshness_issues(nar, F, F["asof"]) + (render_issues(rendered_text) if rendered_text else []))
    bi, bstats = basis.run(nar, F)
    blocking += bi
    warnings = layout_issues(nar)
    res = {"passed": not blocking, "blocking": blocking, "warnings": warnings,
           "rules": ["R1 渲染", "R2 书面语", "R3 检索覆盖", "R4 概括性表述", "R5 数据时效", "R6 版式（警告）",
                     "R7 重算", "R8 期间对齐", "R9 正文口径", "R10 表格口径", "R11 恒等式与双源", "R12 范围"],
           "basis": bstats}
    (d / "selfcheck.json").write_text(json.dumps(res, ensure_ascii=False, indent=1))
    return res


def show(res: dict) -> None:
    for x in res["blocking"]:
        print(f"  ✗ {x['rule']} {x['where']}：「{x['text']}」 → {x['suggest']}")
    for x in res["warnings"]:
        print(f"  · {x['rule']} {x['where']}：{x['text']} → {x['suggest']}")


if __name__ == "__main__":
    r = run(Path(sys.argv[1]))
    show(r)
    print("自查通过" if r["passed"] else f"自查未通过：{len(r['blocking'])} 处")
