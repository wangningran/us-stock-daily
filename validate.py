"""校验层：在发布前拦下“编出来的数字”。

规则
1. 解读稿（narrative.json）里引用事实必须写成 {{事实 id}}，渲染时由事实库填数，
   AI 自己不打数字，从根上避免抄错。
2. {{id}} 必须在事实库里存在。
3. 解读稿里出现的“裸数字”（不是 {{id}}）只允许两种情况：
   - 日期、时间、年份、季度等（白名单）；
   - 同一句话带了外部来源编号 [S1]，表示来自新闻或公告，标记为“待核”。
   其它裸数字一律视为错误，阻止发布。
4. 【解读】必须带来源编号，因为解读一定是“某人说的”。
5. 带来源的数字如果其实就是事实库里的数（同一句提到了该指数或个股，数值一致），
   说明是从新闻抄了行情数据：应改写成 {{事实 id}}。带小数的判为错误，整数只提示。

用法：python validate.py data/2026-12-09
返回码：0 = 通过，1 = 有错误
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

TOKEN = re.compile(r"\{\{([A-Za-z0-9_.]+)(\|[a-z]+)?\}\}")
SRC = re.compile(r"\[S\d+\]")
WHITELIST = [
    r"\d{4} ?年(?:\d{1,2} ?月(?:\d{1,2} ?日)?)?",
    r"\d{1,2} ?月 ?\d{1,2} ?日",
    r"\d{1,2} ?月",
    r"\d{4}-\d{2}-\d{2}",
    r"\b\d{2}-\d{2}\b",
    r"\d{1,2}:\d{2}",
    r"Q[1-4]",
    r"FY\d{2,4}",
    r"\d{2,4} ?财年",
    r"标普 ?500", r"纳斯达克 ?100", r"罗素 ?2000", r"斯托克 ?50", r"日经 ?225", r"富时 ?100",
    r"\d{1,2} 年期", r"\d{1,2} 个月", r"(?:20|50|60|200|250) 日", r"52 周", r"\d 日",
    r"S&P ?500", r"[A-Z]+\d+", r"\b(?:8-K|10-Q|10-K)\b",
]
WL = re.compile("|".join(WHITELIST))
SENT_SPLIT = re.compile(r"(?<=[。！？\n])")
UNIT_NUM = re.compile(r"(\d[\d,]*(?:\.\d+)?)\s*(%|个百分点|个基点|亿美元|美元)")
UNIT_MAP = {"%": ("pct", "pct_plain", "pctlevel"), "个百分点": ("pp",), "个基点": ("bp",),
            "亿美元": ("usd_yi",), "美元": ("usd",), "万人": ("wanren",)}


def names_by_symbol() -> dict[str, list[str]]:
    import config as C
    out = {}
    for group in (C.INDICES, C.SECTORS, C.THEMES, C.CROSS_ASSET, C.GLOBAL, C.STOCKS, C.LINKED_ETF):
        for sym, v in group.items():
            name = v[0] if isinstance(v, tuple) else v
            out[sym] = [name, sym.lstrip("^")]
    return out


def mentioned(sent: str, names: list[str]) -> bool:
    for n in names:
        if re.fullmatch(r"[A-Z0-9.=\-]+", n):
            if re.search(rf"(?<![A-Za-z]){re.escape(n)}(?![A-Za-z])", sent):
                return True
        elif n and n in sent:
            return True
    return False


def copied_facts(sent: str, facts: dict, names: dict) -> list[tuple[str, str, str, bool]]:
    """找出句子里与事实库数值一致的手打数字：返回 (手打数字, 事实 id, 事实值, 是否带小数)。"""
    hits = []
    syms = {s for s, ns in names.items() if mentioned(sent, ns)}
    if not syms:
        return hits
    for m in UNIT_NUM.finditer(SRC.sub("", TOKEN.sub("", sent))):
        raw, unit = m.group(1), m.group(2)
        num = float(raw.replace(",", ""))
        dec = len(raw.split(".")[1]) if "." in raw else 0
        tol = 0.5 * 10 ** -dec + 1e-9
        for f in facts.values():
            if f["symbol"] in syms and f["unit"] in UNIT_MAP[unit] and abs(abs(f["value"]) - num) <= tol:
                hits.append((raw + unit, f["id"], f"{f['value']:.{f['decimals']}f}", dec > 0))
                break
    return hits


ID_FIELD = re.compile(r"\.(ids|heat)\[\d+\](\[\d+\])?$|\.bars\[\d+\]\[1\]$")


def walk(node, path=""):
    """遍历 narrative 里的所有字符串。"""
    if isinstance(node, str):
        yield path, node
    elif isinstance(node, dict):
        for k, v in node.items():
            if k in ("url", "sources_meta"):
                continue
            yield from walk(v, f"{path}.{k}")
    elif isinstance(node, list):
        for i, v in enumerate(node):
            yield from walk(v, f"{path}[{i}]")


def validate(day_dir: Path) -> dict:
    facts = json.loads((day_dir / "facts.json").read_text())["facts"]
    nar_path = day_dir / "narrative.json"
    if not nar_path.exists():
        return {"errors": [], "warnings": ["没有解读稿，只发布数据版"], "external_numbers": [], "tokens": 0}
    nar = json.loads(nar_path.read_text())
    sources = {s["id"] for s in nar.get("sources", [])}
    errors, warnings, external = [], [], []
    names = names_by_symbol()
    tokens = 0
    for path, text in walk({k: v for k, v in nar.items() if k != "sources"}):
        if ID_FIELD.search(path):   # 图表、热力表里直接写的事实 id：必须存在，不按正文检查裸数字
            tokens += 1
            if text not in facts:
                errors.append(f"{path}: 图表引用的事实 id 不存在 {text}")
            continue
        for m in TOKEN.finditer(text):
            tokens += 1
            if m.group(1) not in facts:
                errors.append(f"{path}: 事实 id 不存在 {{{{{m.group(1)}}}}}")
        for sent in SENT_SPLIT.split(text):
            if not sent.strip():
                continue
            cited = SRC.findall(sent)
            for c in cited:
                if c.strip("[]") not in sources:
                    errors.append(f"{path}: 来源 {c} 不在来源清单里")
            bare = TOKEN.sub("", sent)
            bare = SRC.sub("", bare)
            bare = WL.sub("", bare)
            nums = re.findall(r"\d[\d,.]*", bare)
            if nums:
                if cited:
                    external.append({"where": path, "numbers": nums, "sentence": sent.strip()})
                    for raw, fid_, v, precise in copied_facts(sent, facts, names):
                        msg = (f"{path}: 「{raw}」与事实 {fid_}（{v}）一致，是行情数据，请改写为 {{{{{fid_}}}}}"
                               f"（取绝对值用 {{{{{fid_}|abs}}}}）—— 「{sent.strip()[:60]}」")
                        (errors if precise else warnings).append(msg)
                else:
                    errors.append(f"{path}: 裸数字 {nums} 没有事实 id 也没有来源 —— 「{sent.strip()[:60]}」")
            if "【解读】" in sent and not cited:
                errors.append(f"{path}: 【解读】没有注明来源 —— 「{sent.strip()[:60]}」")
    for src in nar.get("sources", []):
        if src.get("type") != "一手官方" and not src.get("quote"):
            warnings.append(f"来源 {src['id']} 没有 quote（原文片段），无法自动核对引文")
    return {"errors": errors, "warnings": warnings, "external_numbers": external, "tokens": tokens}


def record(day_dir: Path, r: dict) -> None:
    """写入 validation.json；第一次校验的结果单独保留，用于统计试运行的首轮错误率。"""
    p = day_dir / "validation.json"
    prev = json.loads(p.read_text()) if p.exists() else {}
    summary = {"errors": r["errors"], "external": len(r["external_numbers"]), "tokens": r["tokens"]}
    prev.setdefault("first_pass", summary)
    prev["final"] = summary
    prev["passes"] = prev.get("passes", 0) + 1
    p.write_text(json.dumps(prev, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    d = Path(sys.argv[1])
    r = validate(d)
    if "--record" in sys.argv:
        record(d, r)
    print(f"事实引用 {r['tokens']} 处；外部数字（待核）{len(r['external_numbers'])} 句；错误 {len(r['errors'])} 条")
    for e in r["errors"]:
        print("  ✗", e)
    for w in r["warnings"]:
        print("  ! 提示", w)
    for x in r["external_numbers"]:
        print("  ? 待核", x["numbers"], "—", x["sentence"])
    sys.exit(1 if r["errors"] else 0)
