"""核对层：把“外部来源数字”拿去和公司原始公告（SEC 8-K 及其附件）比对。

做法
1. 取校验器列出的每一句外部来源数字；
2. 找出句子提到的个股池公司，下载它最近 30 天的 8-K 公告及附件（雅虎财经镜像）；
3. 把句子里的数字换算成英文公告里可能的写法（1,250 亿美元 → $125 billion / 125.0 billion / 125,000 million），
   在原文里查找；
4. 每一句得到一个状态：
   - 已核：句中所有数字都在原文找到，附原文链接；
   - 部分核到：找到一部分，没找到的列出来；
   - 原文未找到：有公告但数字不在里面（可能来自电话会、媒体估算或写错），需要改写或删除；
   - 无可核原文：没有提到个股池公司，或该公司近期没有公告（如国会投票、宏观数据）。
结果写入 data/<日期>/verify.json，出稿时显示在徽章和校验报告里。

不自动改正文：句子的口径（财年、单位、是否含某项）只有读原文才能确定，
程序只负责找出不一致，由写稿环节改写并记入 issues.md。

用法：python verify.py data/2026-12-11
"""
from __future__ import annotations

import html as H
import json
import re
import sys
import urllib.request
from pathlib import Path

import pandas as pd
import yfinance as yf

import config as C
from validate import mentioned, validate

CACHE = Path(__file__).parent / ".cache" / "filings"
UA = {"User-Agent": "Mozilla/5.0 (us-stock-daily verifier)"}
NUM_UNIT = re.compile(r"(\d[\d,]*(?:\.\d+)?)\s*(亿美元|亿|万|美元|%|个百分点)?")
CJK_NUM_SKIP = re.compile(r"\[S\d+\]|\{\{[^}]+\}\}")


def fetch(url: str) -> str:
    CACHE.mkdir(parents=True, exist_ok=True)
    f = CACHE / re.sub(r"[^A-Za-z0-9]+", "_", url)[-150:]
    if f.exists():
        return f.read_text()
    req = urllib.request.Request(url, headers=UA)
    raw = urllib.request.urlopen(req, timeout=30).read().decode("utf-8", "ignore")
    text = re.sub(r"<[^>]+>", " ", raw)
    text = H.unescape(text).replace("\xa0", " ")
    text = re.sub(r"\s+", " ", text)
    f.write_text(text)
    return text


def filings(sym: str, day: pd.Timestamp) -> list[dict]:
    out = []
    try:
        items = yf.Ticker(sym).get_sec_filings() or []
    except Exception:
        return out
    for it in items:
        d = pd.Timestamp(it.get("date"))
        if not (day - pd.Timedelta(days=30) <= d <= day + pd.Timedelta(days=1)):
            continue
        for name, url in (it.get("exhibits") or {}).items():
            if name.upper().startswith(("8-K", "EX-99")):
                out.append({"symbol": sym, "date": d.strftime("%Y-%m-%d"), "type": it.get("type"),
                            "exhibit": name, "url": url})
    return out


def variants(raw: str, unit: str | None) -> list[str]:
    """中文数字 → 英文公告里可能出现的写法（全部小写比较）。"""
    v = float(raw.replace(",", ""))
    def nums(x):
        s = {f"{x:,.0f}" if x == int(x) else f"{x:,.2f}".rstrip("0").rstrip("."), f"{x:g}"}
        s |= {f"{x:,.1f}", f"{x:.1f}"} if x != int(x) or x < 1000 else set()
        return {t for t in s}
    if unit in ("亿美元", "亿"):
        out = set()
        bn, mn = v / 10, v * 100
        for n in nums(bn):
            out |= {f"${n} billion", f"{n} billion", f"${n}b"}
        for n in nums(mn):
            out |= {f"${n} million", f"{n} million"}
        return sorted(out)
    if unit == "万":
        return sorted({f"{n}" for n in nums(v * 1e4)})
    if unit == "美元":
        return sorted({f"${n}" for n in nums(v)} | {f"{n}" for n in nums(v)})
    if unit in ("%", "个百分点"):
        return sorted({f"{n}%" for n in nums(v)} | {f"{n} percent" for n in nums(v)})
    return sorted(nums(v))


def check(sentence: str, docs: list[dict]) -> dict:
    clean = CJK_NUM_SKIP.sub("", sentence)
    targets = [(m.group(1), m.group(2)) for m in NUM_UNIT.finditer(clean)]
    # 年份、财年等不是要核的数
    targets = [(r, u) for r, u in targets
               if not re.fullmatch(r"(19|20)\d{2}", r.replace(",", "")) or u]
    if not targets:
        return {"status": "无可核原文", "found": [], "missing": []}
    if not docs:
        return {"status": "无可核原文", "found": [], "missing": [r + (u or "") for r, u in targets]}
    found, missing, where = [], [], None
    texts = []
    for d in docs:
        try:
            texts.append((d, fetch(d["url"]).lower()))
        except Exception as e:
            d["error"] = str(e)[:80]
    for raw, unit in targets:
        hit = None
        for d, t in texts:
            if any(re.search(rf"(?<![\d.,]){re.escape(x.lower())}(?![\d])", t) for x in variants(raw, unit)):
                hit = d
                break
        (found if hit else missing).append(raw + (unit or ""))
        if hit and not where:
            where = hit
    if not texts:
        status = "无可核原文"
    elif not missing:
        status = "已核"
    elif found:
        status = "部分核到"
    else:
        status = "原文未找到"
    r = {"status": status, "found": found, "missing": missing}
    if where:
        r["primary"] = {"url": where["url"], "label": f"{where['symbol']} {where['type']} {where['exhibit']}（{where['date']}）"}
    return r


# ---------------------------------------------------------------- 来源引文核对
# 新闻网站在本环境打不开，所以写稿时要把每个来源里实际用到的原文片段存进 sources[].quote。
# 这里检查正文里的数字和英文关键词是否真的出现在所引来源的原文片段里，并统计有几家不同网站印证。
GENERIC = {"ETF", "AI", "CEO", "CFO", "EPS", "GDP", "CPI", "FOMC", "Q1", "Q2", "Q3", "Q4", "USD", "THE", "AND"}
CITE = re.compile(r"\[(S\d+)\]")


def anchors(sentence: str) -> tuple[list[tuple[str, str | None]], list[str]]:
    clean = CJK_NUM_SKIP.sub("", sentence)
    nums = [(m.group(1), m.group(2)) for m in NUM_UNIT.finditer(clean)
            if (not re.fullmatch(r"(19|20)\d{2}", m.group(1).replace(",", "")) or m.group(2))
            and not re.match(r"\s*[月日年季周个位]", clean[m.end():m.end() + 2])]
    words = [w for w in re.findall(r"[A-Za-z][A-Za-z0-9\-]*[A-Za-z0-9]", clean)
             if len(w) >= 3 and w.upper() not in GENERIC and not w.isupper() or (w.isupper() and len(w) >= 4 and w not in GENERIC)]
    return nums, sorted(set(words))


def domain(url: str) -> str:
    m = re.match(r"https?://(?:www\.)?([^/]+)", url or "")
    return m.group(1) if m else ""


def quote_has(q: str, nums, words) -> tuple[list[str], list[str]]:
    q = q.lower()
    hit, miss = [], []
    for raw, unit in nums:
        ok = any(re.search(rf"(?<![\d.,]){re.escape(x.lower())}(?![\d])", q) for x in variants(raw, unit) + [raw])
        (hit if ok else miss).append(raw + (unit or ""))
    for w in words:
        (hit if w.lower() in q else miss).append(w)
    return hit, miss


def source_check(sentence: str, sources: dict) -> dict:
    ids = CITE.findall(sentence)
    nums, words = anchors(sentence)
    if not nums and not words:
        return {"status": "定性陈述", "detail": "没有数字或英文关键词可自动核对", "matched": []}
    matched, missing, no_quote = [], {}, []
    for sid in ids:
        src = sources.get(sid, {})
        q = src.get("quote", "")
        if not q:
            no_quote.append(sid)
            continue
        hit, miss = quote_has(q, nums, words)
        if not miss:
            matched.append(sid)
        elif src.get("quote_kind") == "标题":
            no_quote.append(sid)        # 只有标题，没提到不等于说法不符
        else:
            missing[sid] = miss
    doms = {domain(sources[s].get("url", "")) for s in matched}
    if len(doms) >= 2:
        st = "多源印证"
    elif matched:
        st = "引文一致"
    elif missing:
        st = "引文不符"
    else:
        st = "缺引文"
    return {"status": st, "matched": matched, "missing": missing, "no_quote": no_quote,
            "anchors": [r + (u or "") for r, u in nums] + words}


def verify(day_dir: Path) -> dict:
    day = pd.Timestamp(day_dir.name)
    v = validate(day_dir)
    cache: dict[str, list] = {}
    out = []
    for x in v["external_numbers"]:
        # 句子里提到的公司，加上所在字段属于哪只股票（如 .movers.AVGO.reason）
        syms = [s for s, (n, _) in C.STOCKS.items()
                if mentioned(x["sentence"], [n, s]) or re.search(rf"[.\[]{re.escape(s)}[.\]]", x["where"])]
        docs = []
        for s in syms:
            if s not in cache:
                cache[s] = filings(s, day)
            docs += cache[s]
        r = check(x["sentence"], docs)
        r.update({"where": x["where"], "sentence": x["sentence"], "companies": syms})
        out.append(r)
    counts = {k: sum(1 for r in out if r["status"] == k) for k in ("已核", "部分核到", "原文未找到", "无可核原文")}

    # 来源引文核对：所有带 [Sn] 的句子
    from validate import SENT_SPLIT, walk
    nar = json.loads((day_dir / "narrative.json").read_text())
    sources = {x["id"]: x for x in nar.get("sources", [])}
    prim = {it["sentence"]: it for it in out}
    cited = []
    for path, text in walk({k: v for k, v in nar.items() if k != "sources"}):
        for sent in SENT_SPLIT.split(text):
            if CITE.search(sent):
                r = source_check(sent.strip(), sources)
                p = prim.get(sent.strip())
                if p and p["status"] == "已核":
                    r["status"], r["primary"] = "一手已核", p.get("primary")
                r.update({"where": path, "sentence": sent.strip()})
                cited.append(r)
    per_source = {}
    for sid, src in sources.items():
        rs = [r for r in cited if f"[{sid}]" in r["sentence"]]
        if src.get("type") == "一手官方":
            st = "一手官方"
        elif any(sid in r.get("missing", {}) and r["status"] == "引文不符" for r in rs):
            st = "引文不符"
        elif not src.get("quote"):
            st = "缺引文"
        elif any(sid in r.get("matched", []) for r in rs):
            st = "引文已核对"
        else:
            st = "仅定性引用"
        per_source[sid] = st
    res = {"counts": counts, "items": out, "cited": cited, "sources": per_source,
           "cited_counts": {k: sum(1 for r in cited if r["status"] == k)
                            for k in ("一手已核", "多源印证", "引文一致", "定性陈述", "引文不符", "缺引文")}}
    # 发布门槛：以下任何一项存在，render.py 拒绝出稿
    blocking = []
    for it in out:
        if it["status"] in ("原文未找到", "部分核到"):
            blocking.append(f"公告原文找不到 {it.get('missing', '')}：「{it['sentence'][:50]}」")
    for c in cited:
        if c["status"] == "引文不符":
            blocking.append(f"与所引来源原文不符 {c['missing']}：「{c['sentence'][:50]}」")
        elif c["status"] == "缺引文":
            blocking.append(f"所引来源 {c['no_quote']} 没有原文片段：「{c['sentence'][:50]}」")
    for sid, src in sources.items():
        if src.get("type") != "一手官方" and not src.get("quote"):
            blocking.append(f"来源 {sid} 没有原文片段（quote）")
    import hashlib
    res["gate"] = {"passed": not blocking, "blocking": sorted(set(blocking)),
                   "narrative_sha": hashlib.sha256((day_dir / "narrative.json").read_bytes()).hexdigest()}
    # 自查（selfcheck.py）：日报只记录书面语与概括性表述提示，不阻断定时任务
    import selfcheck as SC
    nar = json.loads((day_dir / "narrative.json").read_text())
    res["selfcheck"] = SC.style_issues(nar) + SC.sweeping_issues(nar)
    (day_dir / "verify.json").write_text(json.dumps(res, ensure_ascii=False, indent=1))
    if res["selfcheck"]:
        print(f"[自查] 书面语 / 概括性表述提示 {len(res['selfcheck'])} 处（不阻断，建议改写）：")
        for x in res["selfcheck"][:15]:
            print(f"  · {x['rule']} {x['where']}：「{x['text']}」 → {x['suggest']}")
    return res


def show_filings(sym: str, day: str, chars: int = 6000) -> None:
    """写稿用：列出公司最近 30 天的 8-K 及附件，并打印业绩公告（EX-99.1）正文开头。"""
    docs = filings(sym, pd.Timestamp(day))
    if not docs:
        print(f"{sym}：最近 30 天没有 8-K")
        return
    for d in docs:
        print(f"{d['date']} {d['type']} {d['exhibit']}  {d['url']}")
    main = next((d for d in docs if d["exhibit"].upper().startswith("EX-99")), docs[0])
    print(f"\n==== {main['exhibit']} 正文（前 {chars} 字）====\n")
    print(fetch(main["url"])[:chars])


if __name__ == "__main__":
    if sys.argv[1] == "--filing":       # python verify.py --filing ORCL 2026-12-14
        show_filings(sys.argv[2], sys.argv[3] if len(sys.argv) > 3 else pd.Timestamp.now().strftime("%Y-%m-%d"))
        sys.exit(0)
    d = Path(sys.argv[1])
    r = verify(d)
    if "--record" in sys.argv:          # 记入 validation.json，第一次的结果单独保留，用于成绩单
        vp = d / "validation.json"
        rec = json.loads(vp.read_text()) if vp.exists() else {}
        n = len(r["gate"]["blocking"])
        rec.setdefault("source_first_pass", n)
        rec["source_final"] = n
        rec["source_passes"] = rec.get("source_passes", 0) + 1
        vp.write_text(json.dumps(rec, ensure_ascii=False, indent=1))
    print("公告核对：" + "，".join(f"{k} {n}" for k, n in r["counts"].items()))
    print("来源核对：" + "，".join(f"{k} {n}" for k, n in r["cited_counts"].items()))
    for c in r["cited"]:
        if c["status"] in ("引文不符", "缺引文"):
            print(f"  [{c['status']}] {c['sentence'][:60]} 缺：{c.get('missing') or c.get('no_quote')}")
    print("来源状态：" + "；".join(f"{k} {v}" for k, v in r["sources"].items()))
    g = r["gate"]
    print("发布门槛：" + ("通过" if g["passed"] else f"未通过，{len(g['blocking'])} 处问题"))
    for b in g["blocking"]:
        print("  ✗", b)
    for it in r["items"]:
        extra = f" 缺：{it['missing']}" if it["missing"] and it["status"] != "无可核原文" else ""
        src = f" ← {it['primary']['label']}" if it.get("primary") else ""
        print(f"  [{it['status']}] {it['sentence'][:70]}{extra}{src}")
    sys.exit(0 if r["gate"]["passed"] else 1)
