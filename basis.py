"""口径检验：数字本身对不上之外，更常见的错误是“数字对、口径错”。本模块把口径做成事实库的元数据，自动检验。

事实库（facts.json）中每条事实可带以下字段（由各报告的 build.py 写入）：
  period  统计期。FY26Q4（财年季度）、CY26Q3（自然季度）、FY26（财年）；行情、一致预期等不标。
  kind    比较方式。yoy（同比）、qoq（环比）。
  calc    派生数字的算式：{"expr": "({R.ai}/{P.ai}-1)*100", "align": "same|yoy|qoq|span|mixed", "note": "..."}
facts.json 顶层可带 checks：[{"desc", "lhs", "rhs", "tol_pct" 或 "tol"}]，用于恒等式与双源核对。

规则（研究报告中均为阻断项）：
  R7  重算     按 calc.expr 用事实库中的输入值重算，须与存储值一致（防止输入更新后派生数字未同步）
  R8  期间对齐 派生数字的输入须口径一致：same 同期、yoy 相隔四个季度、qoq 相隔一个季度、
               span 同一财年内的季度汇总（加总或平均）；输入跨期而未声明，或跨财年/自然年口径（mixed）而未写明说明，均拦截
  R9  正文口径 环比数字出现在只写“同比”的句子里（反之亦然）；混合口径的数字所在句子或表注须有披露用语；
               同一句同时引用财年季度与自然季度数字须有披露用语
  R10 表格口径 表头或行首写明的期间（“2026 财年第三季度”“2025 年三季度”“本季/上季/去年同期”）
               须与单元格数字的 period 一致；同一列（或同一行）不得混用不同期间
  R11 恒等式与双源 checks 中的等式须在容差内成立（如分部收入之和 = 总收入、公告自由现金流 = 计算值、
               公告数字与雅虎财务报表一致）
  R12 范围     比率类数字（标签含“率”“比例”“占”且非增速）须在 0—100 之间；倍数须为正

来源：博通点评中“博通 AI 收入（财年 5—7 月）÷ 云厂商资本开支（自然季度 7—9 月）”的口径错位，
      以及雅虎“营业成本”与公告“不含摊销的营业成本”定义不同导致的毛利率差异。
"""
from __future__ import annotations

import math
import re

TOK = re.compile(r"\{\{([^}|]+)(?:\|[^}]*)?\}\}")
REF = re.compile(r"\{([A-Za-z][\w.]*)\}")
QP = re.compile(r"(FY|CY)(\d\d)Q([1-4])$")
YP = re.compile(r"(FY|CY)(\d\d)$")
DISCLOSE = re.compile(r"口径|错开|仅作|量级参考|不可直接比较|统计期|自然季度|自然年|财年截止")
CN_Q = {"一": 1, "二": 2, "三": 3, "四": 4}
REL = {"本季": 0, "上季": -1, "去年同期": -4}


def qindex(p: str | None):
    m = QP.match(p or "")
    return (m.group(1), int(m.group(2)) * 4 + int(m.group(3)) - 1) if m else None


def _eval(expr: str, F: dict):
    vals = {}
    for fid in REF.findall(expr):
        if fid not in F:
            raise KeyError(fid)
        vals[fid] = F[fid]["value"]
    code = REF.sub(lambda m: repr(vals[m.group(1)]), expr)
    return eval(code, {"__builtins__": {}}, {"max": max, "min": min, "sum": sum, "abs": abs})


def recompute_issues(F: dict) -> list[dict]:
    out = []
    for fid, f in F.items():
        c = f.get("calc")
        if not c:
            continue
        try:
            v = _eval(c["expr"], F)
        except KeyError as e:
            out.append({"rule": "R7", "where": fid, "text": c["expr"], "suggest": f"算式引用了不存在的事实 {e}"})
            continue
        if not math.isclose(v, f["value"], rel_tol=1e-4, abs_tol=1e-4):
            out.append({"rule": "R7", "where": fid, "text": f"存储值 {f['value']:.4f}，按算式重算 {v:.4f}",
                        "suggest": "输入事实已更新而派生数字未同步，重新运行 build.py"})
    return out


def align_issues(F: dict) -> list[dict]:
    out = []
    for fid, f in F.items():
        c = f.get("calc")
        if not c:
            continue
        pers = sorted({F[i].get("period") for i in REF.findall(c["expr"]) if F.get(i, {}).get("period")})
        al = c.get("align")
        q = [qindex(p) for p in pers]
        bad = None
        if al == "mixed":
            if not c.get("note"):
                bad = "声明为混合口径但未写明说明（note）"
        elif al == "span":
            yr = YP.match(f.get("period") or "")
            if not yr or any(p is None or p[0] != yr.group(1) or p[1] // 4 != int(yr.group(2)) for p in q):
                bad = f"加总口径要求输入均为 {f.get('period')} 内的季度，实际为 {pers}"
        elif len(pers) > 1:
            if al not in ("yoy", "qoq"):
                bad = f"输入跨期 {pers}，未声明比较口径"
            elif any(p is None for p in q) or len({p[0] for p in q}) > 1:
                bad = f"输入混用财年与自然年口径 {pers}"
            else:
                gap = {"yoy": 4, "qoq": 1}[al]
                if len(q) != 2 or abs(q[0][1] - q[1][1]) != gap:
                    bad = f"声明为 {al}，但输入期间为 {pers}"
        if bad:
            out.append({"rule": "R8", "where": fid, "text": f"{f['label']}：{c['expr']}", "suggest": bad})
    return out


def _blocks(nar: dict):
    """逐块产出 (路径, 文本列表, 表格或 None, 表注)。"""
    for k in ("headline", "summary_zh"):
        if nar.get(k):
            yield k, [nar[k]], None, ""
    for i, x in enumerate(nar.get("key_points", [])):
        yield f"key_points[{i}]", [x], None, ""
    for si, s in enumerate(nar.get("sections", [])):
        bl = s.get("blocks", [])
        for bi, b in enumerate(bl):
            path = f"sections[{si}].blocks[{bi}]"
            if "table" in b:
                nxt = bl[bi + 1].get("note", "") if bi + 1 < len(bl) else ""
                yield path, [], b["table"], nxt
            elif "ul" in b:
                yield path, b["ul"], None, ""
            else:
                txt = b.get("p") or b.get("note")
                if txt:
                    yield path, [txt], None, ""
    for i, j in enumerate(nar.get("judgments", [])):
        yield f"judgments[{i}]", [j.get("text", ""), j.get("why", "")], None, ""


SENT = re.compile(r"(?<=[。；！？])")


def text_issues(nar: dict, F: dict) -> list[dict]:
    out = []

    def check(path, sent, context=""):
        ids = [i for i in TOK.findall(sent) if i in F]
        for i in ids:
            k = F[i].get("kind")
            if k == "qoq" and "同比" in sent and "环比" not in sent:
                out.append({"rule": "R9", "where": path, "text": sent[:60], "suggest": f"{i} 为环比数字，句中却只写“同比”"})
            if k == "yoy" and "环比" in sent and "同比" not in sent and "去年同期" not in sent:
                out.append({"rule": "R9", "where": path, "text": sent[:60], "suggest": f"{i} 为同比数字，句中却只写“环比”"})
            c = F[i].get("calc") or {}
            if c.get("align") == "mixed" and not DISCLOSE.search(sent + context):
                out.append({"rule": "R9", "where": path, "text": sent[:60],
                            "suggest": f"{i} 为混合口径（{c.get('note')}），所在句子或表注须写明"})
        cals = {qindex(F[i].get("period"))[0] for i in ids if qindex(F[i].get("period"))}
        if len(cals) > 1 and not DISCLOSE.search(sent + context):
            out.append({"rule": "R9", "where": path, "text": sent[:60], "suggest": "同一句混用财年季度与自然季度数字，须写明口径差异"})

    for path, texts, table, note in _blocks(nar):
        for t in texts:
            for s in SENT.split(t):
                if s.strip():
                    check(path, s)
        if table:
            for r in table["rows"]:
                for c in r:
                    for s in SENT.split(c):
                        if s.strip():
                            check(path, s, note)
    return out


def _period_of_label(s: str, top: int | None, cal: str | None):
    m = re.search(r"(\d{4}) ?财年第([一二三四])季度", s)
    if m:
        return f"FY{m.group(1)[2:]}Q{CN_Q[m.group(2)]}"
    m = re.search(r"(\d{4}) ?年([一二三四])季度", s)
    if m:
        return f"CY{m.group(1)[2:]}Q{CN_Q[m.group(2)]}"
    for w, d in REL.items():
        if s.strip() == w and top is not None:
            n = top + d
            return f"{cal}{n // 4:02d}Q{n % 4 + 1}"
    return None


def table_issues(nar: dict, F: dict) -> list[dict]:
    out = []
    for path, _, t, _ in _blocks(nar):
        if not t:
            continue
        grid = [[[F[i].get("period") for i in TOK.findall(c) if F.get(i, {}).get("period")]
                 for c in r] for r in t["rows"]]
        qs = [qindex(p) for row in grid for cell in row for p in cell if qindex(p)]
        top = max((q[1] for q in qs), default=None)
        cal = qs[0][0] if qs else None
        # 表头与行首写明的期间
        for ci, h in enumerate(t["head"]):
            want = _period_of_label(h, top, cal)
            if not want:
                continue
            for ri, row in enumerate(grid):
                for p in row[ci] if ci < len(row) else []:
                    if p != want:
                        out.append({"rule": "R10", "where": f"{path} 列「{h}」第 {ri + 1} 行", "text": p,
                                    "suggest": f"表头为 {want}，单元格数字的统计期为 {p}"})
        for ri, r in enumerate(t["rows"]):
            want = _period_of_label(r[0], None, None)
            if want:
                for ci, cell in enumerate(grid[ri][1:], 1):
                    for p in cell:
                        if p != want:
                            out.append({"rule": "R10", "where": f"{path} 第 {ri + 1} 行「{r[0]}」", "text": p,
                                        "suggest": f"行首为 {want}，单元格数字的统计期为 {p}"})
        # 同列或同行须统一：仅对表头或行首写明期间的“期间矩阵”式表格检查（“指标 / 数值 / 说明”式清单表各行口径本就不同）
        declared = any(_period_of_label(h, top, cal) for h in t["head"]) or any(_period_of_label(r[0], None, None) for r in t["rows"])
        if not declared:
            continue
        ncol = max(len(r) for r in grid)
        col_ok = all(len({p for row in grid if ci < len(row) for p in row[ci]}) <= 1 for ci in range(1, ncol))
        row_ok = all(len({p for cell in row[1:] for p in cell}) <= 1 for row in grid)
        if not (col_ok or row_ok):
            out.append({"rule": "R10", "where": path, "text": "、".join(t["head"]),
                        "suggest": "表中期间既不按列统一也不按行统一，检查是否混入了其他期间的数字"})
    return out


def check_issues(Fd: dict) -> list[dict]:
    out, F = [], Fd["facts"]
    for c in Fd.get("checks", []):
        try:
            a, b = _eval(c["lhs"], F), _eval(str(c["rhs"]), F)
        except KeyError as e:
            out.append({"rule": "R11", "where": c["desc"], "text": c["lhs"], "suggest": f"引用了不存在的事实 {e}"})
            continue
        tol = c.get("tol", abs(b) * c.get("tol_pct", 0.5) / 100)
        if abs(a - b) > tol:
            out.append({"rule": "R11", "where": c["desc"], "text": f"{a:.3f} vs {b:.3f}",
                        "suggest": f"差异超过容差 {tol:.3f}（{c.get('source', '')}）"})
    return out


def range_issues(F: dict) -> list[dict]:
    out = []
    for fid, f in F.items():
        lab, v, u = f["label"], f["value"], f["unit"]
        if u == "pct_plain" and re.search(r"率|比例|占", lab) and not re.search(r"增|变化|超出|较", lab) and not 0 <= v <= 100:
            out.append({"rule": "R12", "where": fid, "text": f"{lab} = {v}", "suggest": "比率超出 0—100"})
        if u == "x" and v <= 0:
            out.append({"rule": "R12", "where": fid, "text": f"{lab} = {v}", "suggest": "倍数应为正"})
    return out


def run(nar: dict, Fd: dict) -> tuple[list[dict], dict]:
    F = Fd["facts"]
    issues = (recompute_issues(F) + align_issues(F) + text_issues(nar, F) + table_issues(nar, F)
              + check_issues(Fd) + range_issues(F))
    stats = {"标注统计期": sum(1 for f in F.values() if f.get("period")),
             "带算式的派生数字": sum(1 for f in F.values() if f.get("calc")),
             "恒等式与双源核对": len(Fd.get("checks", [])), "事实总数": len(F)}
    return issues, stats
