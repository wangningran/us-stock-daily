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
    res = {"counts": counts, "items": out}
    (day_dir / "verify.json").write_text(json.dumps(res, ensure_ascii=False, indent=1))
    return res


if __name__ == "__main__":
    d = Path(sys.argv[1])
    r = verify(d)
    print("核对结果：" + "，".join(f"{k} {n}" for k, n in r["counts"].items()))
    for it in r["items"]:
        extra = f" 缺：{it['missing']}" if it["missing"] and it["status"] != "无可核原文" else ""
        src = f" ← {it['primary']['label']}" if it.get("primary") else ""
        print(f"  [{it['status']}] {it['sentence'][:70]}{extra}{src}")
