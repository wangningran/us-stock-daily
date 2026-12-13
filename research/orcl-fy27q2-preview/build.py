"""甲骨文 2027 财年第二季度财报前瞻：事实库。

所有数字由程序取得：
- 公司公告（SEC 8-K）里的数字按表格标签用正则抓取，抓不到就报错，不会静默填错；
- 行情、一致预期、估值来自雅虎财经；
- 美联储定价取自日报事实库（data/2026-12-11/facts.json）。
派生数字（扣除客户预付后的自由现金流、RPO 相当于几年收入等）在这里计算，并写明算法。

用法：python research/orcl-fy27q2-preview/build.py
"""
from __future__ import annotations

import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd
import yfinance as yf

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from verify import fetch  # noqa: E402

HERE = Path(__file__).parent
ASOF = "2026-12-11"          # 最近一个收盘日
LAST_EARN = "2026-09-10"     # 上次财报（盘后发布）当天
NOW = datetime.now(timezone.utc).isoformat(timespec="seconds")

DOCS = {
    "q1":   ("甲骨文 8-K 2027 财年第一季度业绩公告（2026-09-10）",
             "https://cdn.yahoofinance.com/prod/sec-filings/0001341439/000119312526387905/orcl-ex99_1.htm"),
    "iday": ("甲骨文 8-K 投资者日新闻稿（2026-10-28）",
             "https://cdn.yahoofinance.com/prod/sec-filings/0001341439/000119312526435853/d75538dex991.htm"),
    "offer": ("甲骨文 8-K 增发股票与发行债券（2026-11-04）",
              "https://cdn.yahoofinance.com/prod/sec-filings/0001341439/000119312526447507/d131790d8k.htm"),
    "amzn": ("亚马逊 8-K 2026 年第三季度业绩公告（2026-10-29）",
             "https://cdn.yahoofinance.com/prod/sec-filings/0001018724/000101872426000038/amzn-20260930xex991.htm"),
    "goog": ("Alphabet 8-K 2026 年第三季度业绩公告（2026-10-28）", None),
    "msft": ("微软 8-K 2026 财年重编财务报表（2026-10-28）", None),
    "avgo": ("博通 8-K 2026 财年第四季度业绩公告（2026-12-09）",
             "https://cdn.yahoofinance.com/prod/sec-filings/0001730168/000173016826000089/avgo-11012026x8kxex99.htm"),
}
HIST = {"fy26q4": ("甲骨文 8-K 2026 财年第四季度业绩公告（2026-06-10）", "https://cdn.yahoofinance.com/prod/sec-filings/0001341439/000119312526265848/orcl-ex99_1.htm"),
        "fy26q3": ("甲骨文 8-K 2026 财年第三季度业绩公告（2026-03-10）", "https://cdn.yahoofinance.com/prod/sec-filings/0001341439/000119312526100148/orcl-ex99_1.htm"),
        "fy26q2": ("甲骨文 8-K 2026 财年第二季度业绩公告（2025-12-10）", "https://cdn.yahoofinance.com/prod/sec-filings/0001341439/000119312525314207/orcl-ex99_1.htm"),
        "fy26q1": ("甲骨文 8-K 2026 财年第一季度业绩公告（2025-09-09）", "https://cdn.yahoofinance.com/prod/sec-filings/0001341439/000119312525199175/orcl-ex99_1.htm")}
DOCS.update(HIST)
DOCS["q1q"] = ("甲骨文 10-Q 2027 财年第一季度（2026-09-11）", "https://cdn.yahoofinance.com/prod/sec-filings/0001341439/000119312526389274/orcl-20260831.htm")
peer = json.loads((ROOT / "research" / "peer_8k.json").read_text())
DOCS["goog"] = (DOCS["goog"][0], peer["GOOG"]["url"])
DOCS["msft"] = (DOCS["msft"][0], peer["MSFT"]["url"])

facts: dict[str, dict] = {}


def add(fid, label, value, unit, source, url, date=ASOF, decimals=1, how=""):
    facts[fid] = {"id": fid, "label": label, "value": round(float(value), 6), "unit": unit, "decimals": decimals,
                  "symbol": "ORCL", "date": date, "source": source, "url": url, "fetched_at": NOW, "how": how}


def num(s: str) -> float:
    s = s.strip().replace(",", "")
    return -float(s.strip("()")) if s.startswith("(") else float(s)


def grab(doc: str, pattern: str, n: int = 1) -> list[float]:
    """在公告原文里按标签抓数；抓不到直接报错。"""
    text = fetch(DOCS[doc][1])
    m = re.search(pattern, text)
    if not m:
        raise SystemExit(f"✗ 在 {DOCS[doc][0]} 里找不到：{pattern}")
    return [num(g) for g in m.groups()[:n]]


def from_doc(doc, fid, label, pattern, unit, scale=1.0, idx=0, decimals=1, n=1):
    v = grab(doc, pattern, n)[idx] * scale
    add(fid, label, v, unit, DOCS[doc][0], DOCS[doc][1], decimals=decimals, how=f"公告原文抓取：{pattern[:60]}")
    return v


N = r"\(?[\d,]+(?:\.\d+)? ?\)?"     # 表格里的数，负数带括号
Y = "雅虎财经"

# ---------------------------------------------------------------- 上次财报：经营结果与指引
from_doc("q1", "Q1.rev", "上季（2027 财年第一季度）总收入", r"Total Revenues up \d+% in USD and constant currency to \$(\d+(?:\.\d+)?) billion", "usd_yi", 10)
from_doc("q1", "Q1.rev_g", "上季总收入同比增速", r"Total Revenues up (\d+)% in USD", "pct_plain", decimals=0)
from_doc("q1", "Q1.iaas", "上季云基础设施（IaaS）收入", r"Cloud Infra \(IaaS\) Revenue up \d+% in USD & up \d+% in constant currency to \$(\d+(?:\.\d+)?) billion", "usd_yi", 10)
from_doc("q1", "Q1.iaas_g", "上季云基础设施收入同比增速", r"Cloud Infra \(IaaS\) Revenue up (\d+)% in USD", "pct_plain", decimals=0)
from_doc("q1", "Q1.rpo", "上季末剩余履约义务（RPO）", r"increasing its RPO to \$(\d+) billion", "usd_yi", 10, decimals=0)
from_doc("q1", "Q1.new_contracts", "上季新签 AI 云合同（至少）", r"booked more than \$(\d+) billion of additional AI cloud contracts", "usd_yi", 10, decimals=0)
from_doc("q1", "G.rev_lo", "本季收入增速指引下限", r"Total revenues are expected to grow between (\d+)% and (\d+)%", "pct_plain", idx=0, n=2, decimals=0)
from_doc("q1", "G.rev_hi", "本季收入增速指引上限", r"Total revenues are expected to grow between (\d+)% and (\d+)%", "pct_plain", idx=1, n=2, decimals=0)
from_doc("q1", "G.cloud_lo", "本季云收入增速指引下限（美元口径）", r"between (\d+)% and (\d+)% in USD\. • Non-GAAP", "pct_plain", idx=0, n=2, decimals=0)
from_doc("q1", "G.cloud_hi", "本季云收入增速指引上限（美元口径）", r"between (\d+)% and (\d+)% in USD\. • Non-GAAP", "pct_plain", idx=1, n=2, decimals=0)
from_doc("q1", "G.eps_lo", "本季调整后 EPS 指引下限（美元口径）", r"between \$(\d+(?:\.\d+)?) and \$(\d+(?:\.\d+)?) in USD", "usd", idx=0, n=2, decimals=2)
from_doc("q1", "G.eps_hi", "本季调整后 EPS 指引上限（美元口径）", r"between \$(\d+(?:\.\d+)?) and \$(\d+(?:\.\d+)?) in USD", "usd", idx=1, n=2, decimals=2)
from_doc("q1", "G.fy_rev", "2027 财年收入指引（至少）", r"total revenue to be at least \$(\d+) billion", "usd_yi", 10, decimals=0)
from_doc("q1", "G.fy_eps", "2027 财年调整后 EPS 指引", r"non-GAAP EPS to be at \$(\d+(?:\.\d+)?)", "usd", decimals=2)

# ---------------------------------------------------------------- 上次财报：现金流、负债、融资
ocf = grab("q1", rf"GAAP Operating Cash Flow \$ ({N}) \$ ({N}) \$ ({N}) \$ ({N}) \$ ({N}) \$ ({N})", 6)
capex = grab("q1", rf"Capital Expenditures ({N}) ({N}) ({N}) ({N}) ({N}) ({N}) {N} Free Cash Flow", 6)   # 表格：2026 财年四季 + 合计 + 2027 财年第一季度 + 合计
prepay = grab("q1", rf"Customer Prepayments with Significant Financing Component for Capital Expenditures \(3\) — — — ({N}) ({N}) ({N})", 3)
q = lambda doc: (DOCS[doc][0], DOCS[doc][1])
add("Q1.ocf", "上季经营现金流", ocf[5] / 100, "usd_yi", *q("q1"), decimals=0)
add("Q1.capex", "上季资本开支", -capex[5] / 100, "usd_yi", *q("q1"), decimals=0)
add("Q1.fcf", "上季自由现金流（公司口径）", (ocf[5] + capex[5]) / 100, "usd_yi", *q("q1"), decimals=0)
add("Q1.prepay", "上季经营现金流中客户为资本开支预付的款项", -prepay[2] / 100, "usd_yi", *q("q1"), decimals=0)
add("Q1.fcf_ex", "上季自由现金流（扣除客户预付）", (ocf[5] + capex[5] + prepay[2]) / 100, "usd_yi", *q("q1"), decimals=0,
    how="经营现金流 − 资本开支 − 客户为资本开支预付的款项（公告表格三项相减）")
ttm_ocf = ocf[4] - ocf[0] + ocf[5]
ttm_capex = -(capex[4] - capex[0] + capex[5])
ttm_prepay = -(prepay[1] + prepay[2])     # 2026 财年合计（只在第四季度有）+ 2027 财年第一季度
add("TTM.ocf", "过去 12 个月经营现金流", ttm_ocf / 100, "usd_yi", *q("q1"), decimals=0, how="2026 财年合计 − 2026 财年第一季度 + 2027 财年第一季度")
add("TTM.capex", "过去 12 个月资本开支", ttm_capex / 100, "usd_yi", *q("q1"), decimals=0, how="同上")
add("TTM.fcf", "过去 12 个月自由现金流（公司口径）", (ttm_ocf - ttm_capex) / 100, "usd_yi", *q("q1"), decimals=0)
add("TTM.fcf_ex", "过去 12 个月自由现金流（扣除客户预付）", (ttm_ocf - ttm_capex - ttm_prepay) / 100, "usd_yi", *q("q1"), decimals=0)
debt_c, = grab("q1", rf"Notes payable and other borrowings, current \$ ({N})")
debt_n, = grab("q1", rf"Notes payable and other borrowings, non-current ({N})")
cash, = grab("q1", rf"Cash and cash equivalents \$ ({N})")
add("Q1.debt", "上季末借款（流动 + 非流动）", (debt_c + debt_n) / 100, "usd_yi", *q("q1"), decimals=0)
add("Q1.cash", "上季末现金及现金等价物", cash / 100, "usd_yi", *q("q1"), decimals=0)
from_doc("q1", "Q1.atm", "上季通过“按市价增发”出售股票净得", rf"at-the-market program, net of issuance costs ({N})", "usd_yi", 0.01, decimals=0)
basic, = grab("q1", r"WEIGHTED AVERAGE COMMON SHARES OUTSTANDING: Basic ([\d,]+)")

# ---------------------------------------------------------------- 窗口期：投资者日与 11 月融资
from_doc("iday", "ID.fy30_rev", "2030 财年收入目标（至少）", r"FY30 of \$(\d+) billion\+ in total revenue", "usd_yi", 10, decimals=0)
from_doc("iday", "ID.fy30_eps", "2030 财年调整后 EPS 目标（至少）", r"non-GAAP EPS \$(\d+)\+", "usd", decimals=0)
mw, = grab("q1", r"delivery of (\d+)MW additional datacenter capacity")
add("Q1.mw", "上季新交付数据中心容量（兆瓦）", mw, "count", *q("q1"), decimals=0)
gpu, = grab("q1", r"delivered more than ([\d,]+) GPUs")
add("Q1.gpus", "上季以来交付 GPU（超过，万块）", gpu / 1e4, "ratio", *q("q1"), decimals=0)
from_doc("iday", "ID.fy29_fcf", "2029 财年自由现金流目标（至少）", r"free cash flow target of \$(\d+) billion\+ for FY29", "usd_yi", 10, decimals=0)
from_doc("iday", "ID.cap", "2027—2030 财年额外融资上限", r"capital raises through FY30 to \$(\d+) billion", "usd_yi", 10, decimals=0)
from_doc("iday", "ID.lev", "2029 财年净负债 / 调整后 EBITDA 目标（低于）", r"adjusted EBITDA will be below (\d+(?:\.\d+)?) times", "x", decimals=1)
shares, = grab("offer", r"issue and sell ([\d,]+) shares of its common stock")
tr = re.findall(r"\$([\d,]+) principal amount of its (\d+(?:\.\d+)?)% Notes due (\d{4})", fetch(DOCS["offer"][1]))
if len(tr) != 5:
    raise SystemExit(f"✗ 债券分档应为 5 档，抓到 {len(tr)} 档")
amt = [num(a) for a, _, _ in tr]
rate = [float(r) for _, r, _ in tr]
add("OF.shares_m", "11 月增发股数（百万股）", shares / 1e6, "ratio", *q("offer"), decimals=1)
for (a, r, due) in tr:
    add(f"OF.t{due}.amt", f"11 月发行的 {due} 年到期债券金额", num(a) / 1e8, "usd_yi", *q("offer"), decimals=1)
    add(f"OF.t{due}.rate", f"11 月发行的 {due} 年到期债券票息", float(r), "pct_plain", *q("offer"), decimals=3)
add("OF.price", "11 月增发价格（100 亿美元 ÷ 增发股数）", 1e10 / shares, "usd", *q("offer"), decimals=2,
    how="公告标题为 $10 Billion of Common Stock，除以公告中的股数")
add("OF.dilution", "11 月增发股数占上季基本股本", shares / 1e6 / basic * 100, "pct_plain", *q("offer"), decimals=1)
add("OF.notes", "11 月发行债券合计", sum(amt) / 1e8, "usd_yi", *q("offer"), decimals=0)
add("OF.rate_min", "11 月债券最低票息", min(rate), "pct_plain", *q("offer"), decimals=2)
add("OF.rate_max", "11 月债券最高票息", max(rate), "pct_plain", *q("offer"), decimals=2)
add("OF.rate_avg", "11 月债券按金额加权平均票息", sum(a * r for a, r in zip(amt, rate)) / sum(amt), "pct_plain", *q("offer"), decimals=2)
TRANCHES = [{"amount_yi": a / 1e8, "rate": r, "due": d} for (_, _, d), a, r in zip(tr, amt, rate)]

# ---------------------------------------------------------------- 同业（云厂商）与上游
from_doc("amzn", "P.aws", "AWS 第三季度收入", r"AWS segment sales increased \d+% year-over-year to \$(\d+(?:\.\d+)?) billion", "usd_yi", 10)
from_doc("amzn", "P.aws_g", "AWS 第三季度收入同比增速", r"AWS segment sales increased (\d+)% year-over-year", "pct_plain", decimals=0)
from_doc("amzn", "P.amzn_capex", "亚马逊过去 12 个月资本开支（扣除处置和补贴）", rf"net of proceeds from sales and incentives -- TTM \$ {N} \$ {N} \$ {N} \$ {N} \$ {N} \$ ({N})", "usd_yi", 0.01, decimals=0)
from_doc("amzn", "P.amzn_fcf", "亚马逊过去 12 个月自由现金流", rf"Free cash flow -- TTM \(1\) \$ {N} \$ {N} \$ {N} \$ {N} \$ {N} \$ ({N})", "usd_yi", 0.01, decimals=0)
from_doc("goog", "P.gcp", "谷歌云第三季度收入", r"Google Cloud delivered record growth as revenues increased \d+% to \$(\d+(?:\.\d+)?) billion", "usd_yi", 10)
from_doc("goog", "P.gcp_g", "谷歌云第三季度收入同比增速", r"Google Cloud delivered record growth as revenues increased (\d+)%", "pct_plain", decimals=0)
from_doc("goog", "P.goog_capex", "Alphabet 过去 12 个月资本开支", rf"Less: purchases of property and equipment {N} {N} {N} {N} ({N})", "usd_yi", -0.01, decimals=0)
from_doc("goog", "P.goog_fcf", "Alphabet 过去 12 个月自由现金流", rf"Free cash flow \$ {N} \$ {N} \$ {N} \$ {N} \$ ({N})", "usd_yi", 0.01, decimals=0)
from_doc("msft", "P.azure_g", "Azure 2026 财年收入增速", r"Azure revenue increased (\d+)%", "pct_plain", decimals=0)
from_doc("msft", "P.msft_rpo", "微软 2026 财年末商业剩余履约义务", r"Commercial remaining performance obligation increased \d+% to \$(\d+) billion", "usd_yi", 10, decimals=0)
from_doc("msft", "P.msft_rev", "微软 2026 财年收入", rf"Total revenue ({N}) ", "usd_yi", 0.01, decimals=0)
from_doc("msft", "P.msft_capex", "微软 2026 财年资本开支（物业和设备增加）", rf"Additions to property and equipment \( ({N}) \)", "usd_yi", 0.01, decimals=0)
from_doc("avgo", "P.avgo_ai", "博通 2026 财年第四季度 AI 半导体收入", r"AI semiconductor revenue of \$(\d+(?:\.\d+)?) billion", "usd_yi", 10)
from_doc("avgo", "P.avgo_ai_g", "博通 AI 半导体收入同比增速", r"AI semiconductor revenue of \$\d+(?:\.\d+)? billion increased (\d+)%", "pct_plain", decimals=0)
from_doc("avgo", "P.avgo_ai_next", "博通下季 AI 半导体收入指引", r"we expect AI semiconductor revenue of \$(\d+(?:\.\d+)?) billion", "usd_yi", 10)

# ---------------------------------------------------------------- 行情、一致预期、估值（雅虎）
px = yf.download(["ORCL", "^GSPC", "IGV", "SMH", "CRWV", "NBIS", "MSFT", "AMZN", "GOOGL"], start="2026-09-01",
                 auto_adjust=False, progress=False)["Close"]
px.index = pd.to_datetime(px.index).tz_localize(None)
px = px[px.index <= ASOF]
yurl = "https://finance.yahoo.com/quote/ORCL/history"
win = lambda s: (px[s].dropna().iloc[-1] / px[s][px.index <= LAST_EARN].dropna().iloc[-1] - 1) * 100
NAMES = {"ORCL": "甲骨文", "^GSPC": "标普 500", "IGV": "软件 ETF", "SMH": "半导体 ETF", "CRWV": "CoreWeave",
         "NBIS": "Nebius", "MSFT": "微软", "AMZN": "亚马逊", "GOOGL": "谷歌"}
for s, n in NAMES.items():
    add(f"W.{s.strip('^')}", f"{n} 上次财报以来涨跌幅（{LAST_EARN} 收盘至 {ASOF}）", win(s), "pct", Y, yurl, decimals=1)
add("M.close", f"甲骨文收盘价（{ASOF}）", px.ORCL.iloc[-1], "usd", Y, yurl, decimals=2)
add("M.vs_offer", "现价相对 11 月增发价", (px.ORCL.iloc[-1] / facts["OF.price"]["value"] - 1) * 100, "pct", Y, yurl, decimals=1)
r = px.ORCL.pct_change() * 100
rw = r[r.index > LAST_EARN]
add("M.big_days", "上次财报以来单日涨跌超过 5% 的交易日数", (rw.abs() > 5).sum(), "count", Y, yurl, decimals=0)
for d, k in (("2026-10-28", "iday"), ("2026-11-02", "offer_ann"), ("2026-12-04", "dec4"), ("2026-11-23", "nov23")):
    add(f"M.r_{k}", f"甲骨文 {d} 涨跌幅", r.loc[d], "pct", Y, yurl, date=d, decimals=2)
    add(f"M.spx_{k}", f"标普 500 {d} 涨跌幅", (px["^GSPC"].pct_change() * 100).loc[d], "pct", Y, yurl, date=d, decimals=2)

info = yf.Ticker("ORCL").info
hi52 = info["fiftyTwoWeekHigh"]
add("M.off_hi", "距 52 周高点", (px.ORCL.iloc[-1] / hi52 - 1) * 100, "pct", Y, yurl, decimals=0)
add("M.fpe", "远期市盈率（按未来 12 个月预期 EPS，雅虎）", info["forwardPE"], "x", Y, yurl, decimals=1)
est = yf.Ticker("ORCL")
ee = est.earnings_estimate
re_ = est.revenue_estimate
rv = est.eps_revisions
add("C.eps", "本季调整后 EPS 一致预期", ee.loc["0q", "avg"], "usd", Y, yurl, decimals=2)
add("C.eps_n", "本季 EPS 预期分析师人数", ee.loc["0q", "numberOfAnalysts"], "count", Y, yurl, decimals=0)
add("C.rev", "本季收入一致预期", re_.loc["0q", "avg"] / 1e8, "usd_yi", Y, yurl, decimals=1)
add("C.rev_g", "本季收入一致预期隐含同比增速", re_.loc["0q", "growth"] * 100, "pct_plain", Y, yurl, decimals=1)
ya = re_.loc["0q", "yearAgoRevenue"]
lo, hi = ya * (1 + facts["G.rev_lo"]["value"] / 100), ya * (1 + facts["G.rev_hi"]["value"] / 100)
add("C.guide_lo", "公司收入指引折算下限（去年同期收入 × 指引增速）", lo / 1e8, "usd_yi", Y, yurl, decimals=1)
add("C.guide_hi", "公司收入指引折算上限", hi / 1e8, "usd_yi", Y, yurl, decimals=1)
add("C.rev_pos", "收入一致预期在指引区间中的位置（0 = 下限，100 = 上限）", (re_.loc["0q", "avg"] - lo) / (hi - lo) * 100, "pct_plain", Y, yurl, decimals=0)
add("C.eps_pos", "EPS 一致预期在指引区间中的位置", (ee.loc["0q", "avg"] - facts["G.eps_lo"]["value"]) /
    (facts["G.eps_hi"]["value"] - facts["G.eps_lo"]["value"]) * 100, "pct_plain", Y, yurl, decimals=0)
add("C.down30", "过去 30 天下调本季 EPS 预期的分析师数", rv.loc["0q", "downLast30days"], "count", Y, yurl, decimals=0)
add("C.up30", "过去 30 天上调本季 EPS 预期的分析师数", rv.loc["0q", "upLast30days"], "count", Y, yurl, decimals=0)
add("C.fy_rev", "2027 财年收入一致预期", re_.loc["0y", "avg"] / 1e8, "usd_yi", Y, yurl, decimals=0)
add("C.fy_eps", "2027 财年 EPS 一致预期", ee.loc["0y", "avg"], "usd", Y, yurl, decimals=2)
rev_ttm = info["totalRevenue"]
add("M.rev_ttm", "过去 12 个月收入（雅虎）", rev_ttm / 1e8, "usd_yi", Y, yurl, decimals=0)

# 期权定价与历史反应（只作一句话对照）
sch = json.loads((ROOT / "data" / "earnings_schedule.json").read_text())["ORCL"]["2026-12-14"]
add("O.implied", "期权隐含的财报后波动（平值跨式 / 股价，12-11 收盘）", sch["implied_move"], "pct_plain", Y, yurl, decimals=1)
hist = json.loads((ROOT / "research" / "orcl_reactions.json").read_text())[:8]
add("O.hist_mean", "过去 8 次财报后首个交易日涨跌幅绝对值的平均", sum(abs(x[2]) for x in hist) / 8, "pct_plain", Y, yurl, decimals=1)

# ---------------------------------------------------------------- 派生比较
add("X.rpo_years", "甲骨文 RPO 相当于过去 12 个月收入的倍数", facts["Q1.rpo"]["value"] / facts["M.rev_ttm"]["value"], "x", "计算", "", decimals=1,
    how="上季末 RPO ÷ 过去 12 个月收入")
add("X.msft_rpo_years", "微软商业 RPO 相当于 2026 财年收入的倍数", facts["P.msft_rpo"]["value"] / facts["P.msft_rev"]["value"], "x", "计算", "", decimals=1)
add("X.capex_int", "甲骨文过去 12 个月资本开支 ÷ 收入", facts["TTM.capex"]["value"] / facts["M.rev_ttm"]["value"] * 100, "pct_plain", "计算", "", decimals=0)
add("X.msft_capex_int", "微软 2026 财年资本开支 ÷ 收入", facts["P.msft_capex"]["value"] / facts["P.msft_rev"]["value"] * 100, "pct_plain", "计算", "", decimals=0)
for s, k in (("AMZN", "amzn"), ("GOOGL", "goog")):
    rv_ = yf.Ticker(s).info["totalRevenue"] / 1e8
    add(f"X.{k}_capex_int", f"{NAMES[s]}过去 12 个月资本开支 ÷ 收入（收入取雅虎）",
        facts[f"P.{k}_capex"]["value"] / rv_ * 100, "pct_plain", "计算", "", decimals=0)

# ---------------------------------------------------------------- 过去四个季度的走势（只用于对照本季）
QN = {"fy26q1": "2026 财年第一季度", "fy26q2": "2026 财年第二季度", "fy26q3": "2026 财年第三季度", "fy26q4": "2026 财年第四季度"}
for i, (k, nm) in enumerate(QN.items()):
    from_doc(k, f"H.{k}.rev", f"{nm}总收入", r"Total Revenues? \$(\d+(?:\.\d+)?) billion", "usd_yi", 10)
    from_doc(k, f"H.{k}.iaas", f"{nm}云基础设施收入", r"(?:\(IaaS\) Revenue|Revenue \(IaaS\)) \$(\d+(?:\.\d+)?) billion, up (\d+)%", "usd_yi", 10, n=2)
    from_doc(k, f"H.{k}.iaas_g", f"{nm}云基础设施收入同比增速", r"(?:\(IaaS\) Revenue|Revenue \(IaaS\)) \$(\d+(?:\.\d+)?) billion, up (\d+)%", "pct_plain", idx=1, n=2, decimals=0)
    from_doc(k, f"H.{k}.rpo", f"{nm}末 RPO", r"Remaining Performance Obligations (?:grew \$\d+ billion in Q4 from \$\d+ billion to )?\$(\d+) billion", "usd_yi", 10, decimals=0)
    add(f"H.{k}.ocf", f"{nm}经营现金流", ocf[i] / 100, "usd_yi", *q("q1"), decimals=0, how="2027 财年第一季度公告的自由现金流表")
    add(f"H.{k}.capex", f"{nm}资本开支", -capex[i] / 100, "usd_yi", *q("q1"), decimals=0, how="同上")
    add(f"H.{k}.fcf", f"{nm}自由现金流（公司口径）", (ocf[i] + capex[i]) / 100, "usd_yi", *q("q1"), decimals=0)
add("H.fy26q4.prepay", "2026 财年第四季度客户为资本开支预付的款项", -prepay[0] / 100, "usd_yi", *q("q1"), decimals=0)
from_doc("fy26q4", "H.prepaid_hw", "大型 AI 合同中客户预付和客户自带硬件部分合计（2026 财年第四季度末）",
         r"prepaid and customer supplied hardware portions of our large AI contracts now total \$(\d+) billion", "usd_yi", 10, decimals=0)
from_doc("q1", "Q1.oi_ng", "上季非 GAAP 营业利润", r"non-GAAP operating income rose to \$(\d+(?:\.\d+)?) billion", "usd_yi", 10)
prev = "fy26q4"
for k, nxt in (("fy26q2", "fy26q1"), ("fy26q3", "fy26q2"), ("fy26q4", "fy26q3")):
    add(f"H.{k}.rpo_inc", f"{QN[k]} RPO 环比增加", facts[f"H.{k}.rpo"]["value"] - facts[f"H.{nxt}.rpo"]["value"], "usd_yi", "计算", "", decimals=0)
add("Q1.rpo_inc", "上季 RPO 环比增加", facts["Q1.rpo"]["value"] - facts["H.fy26q4.rpo"]["value"], "usd_yi", "计算", "", decimals=0)
add("Q1.fcf_ex_pos", "上季扣除预付后的资金缺口", -facts["Q1.fcf_ex"]["value"], "usd_yi", "计算", "", decimals=0)
add("X.margin", "上季非 GAAP 营业利润率", facts["Q1.oi_ng"]["value"] / facts["Q1.rev"]["value"] * 100, "pct_plain", "计算", "", decimals=1)
add("X.prepay_share", "上季经营现金流中客户预付占比", facts["Q1.prepay"]["value"] / facts["Q1.ocf"]["value"] * 100, "pct_plain", "计算", "", decimals=0)
add("X.raise", "11 月融资合计（股票 + 债券）", facts["OF.notes"]["value"] + 100, "usd_yi", *q("offer"), decimals=0,
    how="增发股票 100 亿美元（公告标题）+ 发行债券合计")
add("X.cover_q", "11 月融资可覆盖的季度数（按上季扣除预付后的资金缺口）", facts["X.raise"]["value"] / -facts["Q1.fcf_ex"]["value"], "ratio", "计算", "", decimals=1)
add("X.interest", "11 月新发债券每年利息", facts["OF.notes"]["value"] * facts["OF.rate_avg"]["value"] / 100, "usd_yi", "计算", "", decimals=1)
add("X.interest_q_share", "新增利息相当于上季非 GAAP 营业利润的比例（按季折算）", facts["X.interest"]["value"] / 4 / facts["Q1.oi_ng"]["value"] * 100, "pct_plain", "计算", "", decimals=1)
add("X.pe_fy30", "现价 ÷ 2030 财年 EPS 目标", facts["M.close"]["value"] / facts["ID.fy30_eps"]["value"], "x", "计算", "", decimals=1)
add("O.implied_usd", "期权隐含波动折合每股", facts["M.close"]["value"] * facts["O.implied"]["value"] / 100, "usd", "计算", "", decimals=2)
add("X.rev_q1_to_c", "本季收入一致预期较上季增加", facts["C.rev"]["value"] - facts["Q1.rev"]["value"], "usd_yi", "计算", "", decimals=1)
add("X.capex_x", "上季资本开支是一年前同季的倍数", facts["Q1.capex"]["value"] / facts["H.fy26q1.capex"]["value"], "x", "计算", "", decimals=1)

# ---------------------------------------------------------------- 卖方评级与目标价（雅虎）
tk = yf.Ticker("ORCL")
apt = tk.analyst_price_targets
aurl = "https://finance.yahoo.com/quote/ORCL/analysis"
for k, lab in (("mean", "平均"), ("median", "中位数"), ("high", "最高"), ("low", "最低")):
    add(f"AT.{k}", f"卖方目标价{lab}（雅虎）", apt[k], "usd", Y, aurl, decimals=0 if k != "mean" else 0)
    add(f"AT.{k}_up", f"卖方目标价{lab}相对现价", (apt[k] / facts["M.close"]["value"] - 1) * 100, "pct", "计算", "", decimals=0)
rs = tk.recommendations_summary.set_index("period").loc["0m"]
for k, lab in (("strongBuy", "强烈买入"), ("buy", "买入"), ("hold", "持有"), ("sell", "卖出"), ("strongSell", "强烈卖出")):
    add(f"REC.{k}", f"评级为{lab}的分析师数（雅虎）", rs[k], "count", Y, aurl, decimals=0)
tot = sum(int(rs[k]) for k in ("strongBuy", "buy", "hold", "sell", "strongSell"))
add("REC.total", "给出评级的分析师总数（雅虎）", tot, "count", Y, aurl, decimals=0)
add("REC.buy_share", "买入及强烈买入占比", (rs["strongBuy"] + rs["buy"]) / tot * 100, "pct_plain", "计算", "", decimals=0)
r3 = tk.recommendations_summary.set_index("period").loc["-3m"]
tot3 = sum(int(r3[k]) for k in ("strongBuy", "buy", "hold", "sell", "strongSell"))
add("REC.buy_share_3m", "三个月前买入及强烈买入占比", (r3["strongBuy"] + r3["buy"]) / tot3 * 100, "pct_plain", "计算", "", decimals=0)
ud = tk.upgrades_downgrades.reset_index()
ud = ud[(ud.GradeDate >= LAST_EARN) & (ud.GradeDate <= ASOF + " 23:59")].sort_values("GradeDate")
AR = []
for i, r in enumerate(ud.itertuples()):
    add(f"AR.{i}.to", f"{r.Firm} {r.GradeDate:%Y-%m-%d} 目标价", r.currentPriceTarget, "usd", Y, aurl, decimals=0)
    add(f"AR.{i}.from", f"{r.Firm} 此前目标价", r.priorPriceTarget, "usd", Y, aurl, decimals=0)
    add(f"AR.{i}.chg", f"{r.Firm} 目标价调整幅度", (r.currentPriceTarget / r.priorPriceTarget - 1) * 100 if r.priorPriceTarget else 0, "pct", "计算", "", decimals=0)
    AR.append({"i": i, "date": f"{r.GradeDate:%Y-%m-%d}", "firm": r.Firm, "grade": r.ToGrade, "from_grade": r.FromGrade, "action": r.priceTargetAction})
(HERE / "analyst_actions.json").write_text(json.dumps(AR, ensure_ascii=False, indent=1))

# 美联储（日报事实库）
day = json.loads((ROOT / "data" / ASOF / "facts.json").read_text())["facts"]
for k in ("FED.target_lo", "FED.target_hi", "FED.last_move_bp", "FED.m1.prob", "FED.m4.cum_bp"):
    facts[k] = day[k]


# ================================================================ 深化部分（第一季度 10-Q 及测算）
QQ = q("q1q")
from_doc("q1q", "Q1.rev_x", "上季总收入（10-Q 表格精确值）", rf"Total revenues ({N}) ", "usd_yi", 0.01, decimals=1)
oi_q, oi_p = grab("q1q", rf"Operating income ({N}) ({N}) Interest expense", 2)
int_q, int_p = grab("q1q", rf"Interest expense \( ?({N}) ?\) \( ?({N}) ?\)", 2)
add("Q1.oi", "上季 GAAP 营业利润", oi_q / 100, "usd_yi", *QQ, decimals=1)
add("Q1.oi_p", "去年同期 GAAP 营业利润", oi_p / 100, "usd_yi", *QQ, decimals=1)
add("Q1.int", "上季利息支出", int_q / 100, "usd_yi", *QQ, decimals=1)
add("Q1.int_p", "去年同期利息支出", int_p / 100, "usd_yi", *QQ, decimals=1)
dep_q, dep_p = grab("q1q", rf"Depreciation ({N}) ({N}) Amortization of intangible", 2)
add("Q1.dep", "上季折旧", dep_q / 100, "usd_yi", *QQ, decimals=1)
add("Q1.dep_p", "去年同期折旧", dep_p / 100, "usd_yi", *QQ, decimals=1)
from_doc("q1q", "Q1.div", "上季支付股息", rf"Payments of dividends to stockholders \( ?({N}) ?\)", "usd_yi", 0.01, decimals=1)
from_doc("q1q", "Q1.debt_c", "上季末一年内到期借款", rf"Notes payable and other borrowings, current \$ ({N})", "usd_yi", 0.01, decimals=0)
from_doc("q1q", "Q1.mkt", "上季末有价证券", rf"Marketable securities ({N}) ({N}) Trade receivables", "usd_yi", 0.01, decimals=0)
from_doc("q1q", "Q1.cip", "上季末在建工程（尚未计提折旧）", rf"Construction in progress \(2\) — ({N})", "usd_yi", 0.01, decimals=0)
from_doc("q1q", "Q1.ppe_eq", "上季末计算机、网络及设备原值", rf"Computer, network, machinery and equipment 1 - 6 years \(1\) \$ ({N})", "usd_yi", 0.01, decimals=0)
add("Q1.life", "服务器及网络设备折旧年限（年）", 6, "count", *QQ, decimals=0, how="10-Q 原文：estimated useful life of six years")
for i, (k, lab) in enumerate((("r12", "未来 12 个月"), ("r36", "第 13—36 个月"), ("r60", "第 37—60 个月"))):
    from_doc("q1q", f"RPO.{k}", f"RPO 预计在{lab}确认的比例",
             r"recognize approximately (\d+) % as revenues over the next twelve months , (\d+) % over the subsequent month 13 to month 36 , (\d+) %",
             "pct_plain", idx=i, decimals=0, n=3)
from_doc("q1q", "L.future", "尚未起租的租赁承诺（主要为数据中心）", r"we had \$ (\d+) billion of additional lease commitments", "usd_yi", 10, decimals=0)
ol, fl = grab("q1q", rf"Total lease liability \$ ({N}) \$ ({N})", 2)
olp, flp = grab("q1q", rf"Total lease payments ({N}) ({N})", 2)
add("L.op", "上季末经营租赁负债", ol / 100, "usd_yi", *QQ, decimals=0)
add("L.fin", "上季末融资租赁负债", fl / 100, "usd_yi", *QQ, decimals=0)
add("L.pv_ratio", "现有经营租赁：负债 ÷ 未来租金总额", ol / olp * 100, "pct_plain", *QQ, decimals=0, how="10-Q 租赁到期表")
from_doc("q1q", "L.purchase", "不可撤销采购承诺（一年以上）", rf"Thereafter {N} Total \$ ({N}) 7\. STOCKHOLDERS", "usd_yi", 0.01, decimals=0)

# ---- 一、资金来源与用途（未来五个季度：2027 财年第二季度至 2028 财年第二季度，公司预计 2028 财年下半年转正）
NQ = 5
add("SU.nq", "测算期季度数（至自由现金流预计转正前）", NQ, "count", "本报假设", "", decimals=0,
    how="投资者日：自由现金流预计在 2028 财年下半年转正")
add("SU.cash", "期初现金及有价证券", facts["Q1.cash"]["value"] + facts["Q1.mkt"]["value"], "usd_yi", "计算", "", decimals=0)
add("SU.raise", "11 月融资净额（股票 + 债券）", facts["X.raise"]["value"], "usd_yi", *q("offer"), decimals=0)
add("SU.src", "资金来源合计", facts["SU.cash"]["value"] + facts["SU.raise"]["value"], "usd_yi", "计算", "", decimals=0)
add("SU.div", "测算期股息", facts["Q1.div"]["value"] * NQ, "usd_yi", "计算", "", decimals=0)
add("SU.debt", "一年内到期借款", facts["Q1.debt_c"]["value"], "usd_yi", "计算", "", decimals=0)
add("A.capex_up", "假设：资本开支较上季上升", 20, "pct_plain", "本报假设", "", decimals=0)
CASES = {"a": ("客户预付维持上季水平、资本开支持平", -facts["Q1.fcf"]["value"]),
         "b": ("客户预付维持、资本开支上升", -facts["Q1.fcf"]["value"] + facts["Q1.capex"]["value"] * 0.2),
         "c": ("客户预付停止、资本开支持平", facts["Q1.fcf_ex_pos"]["value"])}
for k, (lab, gap) in CASES.items():
    use = gap * NQ + facts["SU.div"]["value"] + facts["SU.debt"]["value"]
    burn = gap + facts["Q1.div"]["value"] + facts["SU.debt"]["value"] / 4
    add(f"SU.{k}.gap", f"情形{k}：每季经营资金缺口（{lab}）", gap, "usd_yi", "计算", "", decimals=0)
    add(f"SU.{k}.use", f"情形{k}：测算期资金用途合计", use, "usd_yi", "计算", "", decimals=0)
    add(f"SU.{k}.net", f"情形{k}：来源减用途", facts["SU.src"]["value"] - use, "usd_yi", "计算", "", decimals=0)
    add(f"SU.{k}.runway", f"情形{k}：现有资金可支撑的季度数", facts["SU.src"]["value"] / burn, "ratio", "计算", "", decimals=1)

# ---- 二、债务、租赁与杠杆
add("DB.int_g", "利息支出同比增长", (facts["Q1.int"]["value"] / facts["Q1.int_p"]["value"] - 1) * 100, "pct_plain", "计算", "", decimals=0)
add("DB.int_oi", "利息支出 ÷ GAAP 营业利润（上季）", facts["Q1.int"]["value"] / facts["Q1.oi"]["value"] * 100, "pct_plain", "计算", "", decimals=0)
add("DB.int_oi_p", "利息支出 ÷ GAAP 营业利润（去年同期）", facts["Q1.int_p"]["value"] / facts["Q1.oi_p"]["value"] * 100, "pct_plain", "计算", "", decimals=0)
add("DB.rate_book", "现有借款的平均利率（上季利息年化 ÷ 期末借款）", facts["Q1.int"]["value"] * 4 / facts["Q1.debt"]["value"] * 100, "pct_plain", "计算", "", decimals=1,
    how="利息支出含租赁等其他利息，为近似值")
add("DB.netdebt", "净负债（借款 + 租赁负债 − 现金及有价证券，未含供应商融资）",
    facts["Q1.debt"]["value"] + facts["L.op"]["value"] + facts["L.fin"]["value"] - facts["SU.cash"]["value"], "usd_yi", "计算", "", decimals=0)
add("DB.ebitda", "年化调整后 EBITDA（近似：上季非 GAAP 营业利润 + 折旧，×4）",
    (facts["Q1.oi_ng"]["value"] + facts["Q1.dep"]["value"]) * 4, "usd_yi", "计算", "", decimals=0,
    how="未加回经营租赁费用（10-Q 未单列），故 EBITDA 偏低、杠杆偏高")
add("DB.lev", "净负债 ÷ 年化调整后 EBITDA（近似）", facts["DB.netdebt"]["value"] / facts["DB.ebitda"]["value"], "x", "计算", "", decimals=1)
add("DB.lease_add", "未起租租赁承诺起租后新增的租赁负债（估算）",
    facts["L.future"]["value"] * facts["L.pv_ratio"]["value"] / 100, "usd_yi", "计算", "", decimals=0,
    how="未来租金 × 现有经营租赁的负债/租金比例；新租约期限 15—19 年，实际折现更深，此为上限附近的估计")
add("DB.lev_pro", "租赁全部起租后的杠杆（EBITDA 不变）", (facts["DB.netdebt"]["value"] + facts["DB.lease_add"]["value"]) / facts["DB.ebitda"]["value"], "x", "计算", "", decimals=1)
add("DB.ebitda_need", "租赁全部起租后，杠杆降至目标所需的 EBITDA",
    (facts["DB.netdebt"]["value"] + facts["DB.lease_add"]["value"]) / facts["ID.lev"]["value"], "usd_yi", "计算", "", decimals=0)
add("DB.ebitda_x", "所需 EBITDA 是当前年化水平的倍数", facts["DB.ebitda_need"]["value"] / facts["DB.ebitda"]["value"], "x", "计算", "", decimals=1)

# ---- 三、OpenAI 依赖度（合同规模与收入来自媒体报道，正文引用时注明来源）
OAI, OAI_YRS, OAI_REV, OAI_COMMIT = 3000.0, 5, 500.0, 7200.0
add("OA.share", "OpenAI 合同（报道值）占上季末 RPO 比例", OAI / facts["Q1.rpo"]["value"] * 100, "pct_plain", "计算", "", decimals=0,
    how="3000 亿美元（媒体报道）÷ RPO；公司未披露客户构成")
add("OA.annual", "OpenAI 合同年均金额（报道值 ÷ 5 年）", OAI / OAI_YRS, "usd_yi", "计算", "", decimals=0)
add("OA.vs_rev", "OpenAI 合同年均金额 ÷ OpenAI 年化收入（报道值）", OAI / OAI_YRS / OAI_REV * 100, "pct_plain", "计算", "", decimals=0)
add("OA.commit_x", "OpenAI 算力承诺合计 ÷ 年化收入（报道值）", OAI_COMMIT / OAI_REV, "x", "计算", "", decimals=0)
add("OA.ex", "剔除 OpenAI 合同后的 RPO", facts["Q1.rpo"]["value"] - OAI, "usd_yi", "计算", "", decimals=0)
add("OA.r12", "未来 12 个月预计确认的 RPO", facts["Q1.rpo"]["value"] * facts["RPO.r12"]["value"] / 100, "usd_yi", "计算", "", decimals=0)
for cut in (25, 50):
    add(f"A.oa{cut}", f"假设：OpenAI 合同缩减 {cut}%", cut, "pct_plain", "本报假设", "", decimals=0)
    add(f"OA.rpo{cut}", f"OpenAI 合同缩减 {cut}% 后的 RPO", facts["Q1.rpo"]["value"] - OAI * cut / 100, "usd_yi", "计算", "", decimals=0)
    add(f"OA.rev{cut}", f"OpenAI 合同缩减 {cut}% 对应的年收入减少", OAI / OAI_YRS * cut / 100, "usd_yi", "计算", "", decimals=0)
    add(f"OA.fy30_{cut}", f"年收入减少额占 2030 财年收入目标", OAI / OAI_YRS * cut / 100 / facts["ID.fy30_rev"]["value"] * 100, "pct_plain", "计算", "", decimals=0)

# ---- 四、折旧爬坡
add("DP.g", "折旧同比增长", (facts["Q1.dep"]["value"] / facts["Q1.dep_p"]["value"] - 1) * 100, "pct_plain", "计算", "", decimals=0)
add("DP.rev", "折旧 ÷ 收入（上季）", facts["Q1.dep"]["value"] / facts["Q1.rev_x"]["value"] * 100, "pct_plain", "计算", "", decimals=0)
add("DP.cip_q", "在建工程全部投入使用后每季新增折旧（按 6 年）", facts["Q1.cip"]["value"] / facts["Q1.life"]["value"] / 4, "usd_yi", "计算", "", decimals=0)
add("DP.capex_q", "上季资本开支全部为设备时每季新增折旧（按 6 年）", facts["Q1.capex"]["value"] / facts["Q1.life"]["value"] / 4, "usd_yi", "计算", "", decimals=0)
add("DP.run", "在建工程投入使用后的季度折旧", facts["Q1.dep"]["value"] + facts["DP.cip_q"]["value"], "usd_yi", "计算", "", decimals=0)
add("DP.run_g", "季度折旧较上季增加", (facts["DP.run"]["value"] / facts["Q1.dep"]["value"] - 1) * 100, "pct_plain", "计算", "", decimals=0)
add("DP.vs_oi", "新增折旧相当于上季非 GAAP 营业利润", facts["DP.cip_q"]["value"] / facts["Q1.oi_ng"]["value"] * 100, "pct_plain", "计算", "", decimals=0)

# ---- 五、财报日历史反应与一致预期分歧
for i, x in enumerate(hist):
    add(f"HR.{i}.r", f"{x[0]} 财报后首日甲骨文涨跌幅", x[2], "pct", Y, yurl, date=x[1], decimals=1)
    add(f"HR.{i}.spx", f"{x[0]} 财报后首日标普 500 涨跌幅", x[3], "pct", Y, yurl, date=x[1], decimals=1)
add("HR.n_over", "过去 8 次中首日涨跌幅绝对值超过本次期权隐含波动的次数", sum(abs(x[2]) > facts["O.implied"]["value"] for x in hist), "count", "计算", "", decimals=0)
srt = sorted(abs(x[2]) for x in hist)
add("HR.median", "过去 8 次首日涨跌幅绝对值的中位数", (srt[3] + srt[4]) / 2, "pct_plain", "计算", "", decimals=1)
for per, lab in (("0q", "本季"), ("+1y", "2028 财年")):
    k = "q" if per == "0q" else "y28"
    add(f"CD.{k}.lo", f"{lab} EPS 预期最低值", ee.loc[per, "low"], "usd", Y, yurl, decimals=2)
    add(f"CD.{k}.hi", f"{lab} EPS 预期最高值", ee.loc[per, "high"], "usd", Y, yurl, decimals=2)
    add(f"CD.{k}.avg", f"{lab} EPS 一致预期", ee.loc[per, "avg"], "usd", Y, yurl, decimals=2)
    add(f"CD.{k}.n", f"{lab} EPS 预期分析师人数", ee.loc[per, "numberOfAnalysts"], "count", Y, yurl, decimals=0)
    add(f"CD.{k}.spread", f"{lab} EPS 预期（最高 − 最低）÷ 一致预期", (ee.loc[per, "high"] - ee.loc[per, "low"]) / ee.loc[per, "avg"] * 100, "pct_plain", "计算", "", decimals=0)
add("CD.r28.lo", "2028 财年收入预期最低值", re_.loc["+1y", "low"] / 1e8, "usd_yi", Y, yurl, decimals=0)
add("CD.r28.hi", "2028 财年收入预期最高值", re_.loc["+1y", "high"] / 1e8, "usd_yi", Y, yurl, decimals=0)
add("CD.r28.avg", "2028 财年收入一致预期", re_.loc["+1y", "avg"] / 1e8, "usd_yi", Y, yurl, decimals=0)

# ---- 六、情景定价：2028 财年 EPS × 倍数
eps28 = ee.loc["+1y", "avg"]
add("VX.now", "现价对应 2028 财年 EPS 一致预期倍数", facts["M.close"]["value"] / eps28, "x", "计算", "", decimals=1)
for k in ("low", "median", "high"):
    add(f"VX.{k}", f"目标价{k}对应 2028 财年 EPS 倍数", facts[f"AT.{k}"]["value"] / eps28, "x", "计算", "", decimals=1)
for m_ in (8, 12, 16):
    add(f"A.m{m_}", f"假设：估值倍数 {m_} 倍", m_, "x", "本报假设", "", decimals=0)
add("A.e_m20", "假设：盈利预测下调幅度", 20, "pct_plain", "本报假设", "", decimals=0)
add("A.e_p10", "假设：盈利预测上调幅度", 10, "pct_plain", "本报假设", "", decimals=0)
for ek, ef in (("m20", 0.8), ("base", 1.0), ("p10", 1.1)):
    for m_ in (8, 12, 16):
        add(f"VS.{ek}.{m_}", f"2028 财年 EPS×{ef} × {m_} 倍", eps28 * ef * m_, "usd", "计算", "", decimals=0)
        add(f"VS.{ek}.{m_}.up", f"同上相对现价", (eps28 * ef * m_ / facts["M.close"]["value"] - 1) * 100, "pct", "计算", "", decimals=0)

# ================================================================ 口径元数据（供 basis.py 检验）
PERIOD = [
    (r"^Q1\.\w+_p$", "FY26Q1"), (r"^Q1\.", "FY27Q1"), (r"^G\.fy_", "FY27"), (r"^G\.", "FY27Q2"),
    (r"^H\.(fy26q\d)\.", lambda m: "FY26Q" + m.group(1)[-1]), (r"^H\.prepaid_hw$", "FY26Q4"),
    (r"^(RPO|L|SU\.(cash|debt))\.|^RPO\.|^L\.", "FY27Q1"), (r"^DB\.int_oi_p$", "FY26Q1"),
    (r"^DB\.(int_oi|rate_book|netdebt|ebitda|lev)$|^DP\.(rev|cip_q|run|vs_oi)$|^OA\.(r12|ex|share)$", "FY27Q1"),
    (r"^P\.(aws|gcp)", "CY26Q3"),
]
for fid, f in facts.items():
    for rx, p in PERIOD:
        m = re.search(rx, fid)
        if m:
            f["period"] = p(m) if callable(p) else p
            break
KIND = {"yoy": r"^(Q1\.(rev_g|iaas_g)|H\.fy26q\d\.iaas_g|DB\.int_g|DP\.g|P\.(aws_g|gcp_g))$",
        "qoq": r"^(Q1\.rpo_inc|H\.fy26q\d\.rpo_inc)$"}
for fid, f in facts.items():
    for k, rx in KIND.items():
        if re.search(rx, fid):
            f["kind"] = k


def calc(fid, expr, align="same", note=None):
    facts[fid]["calc"] = {"expr": expr, "align": align, **({"note": note} if note else {})}


calc("Q1.fcf", "{Q1.ocf}-{Q1.capex}")
calc("Q1.fcf_ex", "{Q1.ocf}-{Q1.capex}-{Q1.prepay}")
calc("Q1.fcf_ex_pos", "-{Q1.fcf_ex}")
calc("Q1.rpo_inc", "{Q1.rpo}-{H.fy26q4.rpo}", "qoq")
calc("X.margin", "{Q1.oi_ng}/{Q1.rev}*100")
calc("X.prepay_share", "{Q1.prepay}/{Q1.ocf}*100")
calc("X.capex_x", "{Q1.capex}/{H.fy26q1.capex}", "yoy")
calc("X.pe_fy30", "{M.close}/{ID.fy30_eps}")
calc("SU.cash", "{Q1.cash}+{Q1.mkt}")
calc("SU.src", "{SU.cash}+{SU.raise}")
calc("SU.div", "{Q1.div}*{SU.nq}")
for k, gap in (("a", "-{Q1.fcf}"), ("b", "-{Q1.fcf}+{Q1.capex}*{A.capex_up}/100"), ("c", "{Q1.fcf_ex_pos}")):
    calc(f"SU.{k}.gap", gap)
    calc(f"SU.{k}.use", f"{{SU.{k}.gap}}*{{SU.nq}}+{{SU.div}}+{{SU.debt}}")
    calc(f"SU.{k}.net", f"{{SU.src}}-{{SU.{k}.use}}")
    calc(f"SU.{k}.runway", f"{{SU.src}}/({{SU.{k}.gap}}+{{Q1.div}}+{{SU.debt}}/4)")
calc("DB.int_g", "({Q1.int}/{Q1.int_p}-1)*100", "yoy")
calc("DB.int_oi", "{Q1.int}/{Q1.oi}*100")
calc("DB.int_oi_p", "{Q1.int_p}/{Q1.oi_p}*100")
calc("DB.rate_book", "{Q1.int}*4/{Q1.debt}*100")
calc("DB.netdebt", "{Q1.debt}+{L.op}+{L.fin}-{SU.cash}")
calc("DB.ebitda", "({Q1.oi_ng}+{Q1.dep})*4")
calc("DB.lev", "{DB.netdebt}/{DB.ebitda}")
calc("DB.lease_add", "{L.future}*{L.pv_ratio}/100")
calc("DB.lev_pro", "({DB.netdebt}+{DB.lease_add})/{DB.ebitda}")
calc("DB.ebitda_need", "({DB.netdebt}+{DB.lease_add})/{ID.lev}")
calc("DB.ebitda_x", "{DB.ebitda_need}/{DB.ebitda}")
calc("OA.share", "3000/{Q1.rpo}*100")
calc("OA.ex", "{Q1.rpo}-3000")
calc("OA.r12", "{Q1.rpo}*{RPO.r12}/100")
for c_ in (25, 50):
    calc(f"OA.rpo{c_}", f"{{Q1.rpo}}-3000*{{A.oa{c_}}}/100")
    calc(f"OA.fy30_{c_}", f"{{OA.rev{c_}}}/{{ID.fy30_rev}}*100")
calc("DP.g", "({Q1.dep}/{Q1.dep_p}-1)*100", "yoy")
calc("DP.rev", "{Q1.dep}/{Q1.rev_x}*100")
calc("DP.cip_q", "{Q1.cip}/{Q1.life}/4")
calc("DP.capex_q", "{Q1.capex}/{Q1.life}/4")
calc("DP.run", "{Q1.dep}+{DP.cip_q}")
calc("DP.run_g", "({DP.run}/{Q1.dep}-1)*100")
calc("DP.vs_oi", "{DP.cip_q}/{Q1.oi_ng}*100")
calc("VX.now", "{M.close}/{CD.y28.avg}")
for k in ("low", "median", "high"):
    calc(f"VX.{k}", f"{{AT.{k}}}/{{CD.y28.avg}}")
for ek, ef in (("m20", 0.8), ("base", 1.0), ("p10", 1.1)):
    for m_ in (8, 12, 16):
        calc(f"VS.{ek}.{m_}", f"{{CD.y28.avg}}*{ef}*{{A.m{m_}}}")
        calc(f"VS.{ek}.{m_}.up", f"({{VS.{ek}.{m_}}}/{{M.close}}-1)*100")
for k in ("q", "y28"):
    calc(f"CD.{k}.spread", f"({{CD.{k}.hi}}-{{CD.{k}.lo}})/{{CD.{k}.avg}}*100")

# 恒等式与双源核对
yq = yf.Ticker("ORCL")
yi, ycf = yq.quarterly_income_stmt, yq.quarterly_cashflow
yi.columns = [f"{c:%Y-%m}" for c in yi.columns]
ycf.columns = [f"{c:%Y-%m}" for c in ycf.columns]
yc = "2026-08"   # 雅虎季度报表最新一列 = 2027 财年第一季度
CHECKS = [
    {"desc": "公告文字中的上季收入 = 10-Q 表格收入", "lhs": "{Q1.rev}", "rhs": "{Q1.rev_x}", "tol_pct": 0.3, "source": "业绩公告与 10-Q"},
    {"desc": "RPO 确认节奏三段之和不超过 100%", "lhs": "min({RPO.r12}+{RPO.r36}+{RPO.r60}, 100)", "rhs": "{RPO.r12}+{RPO.r36}+{RPO.r60}", "tol": 0.01, "source": "10-Q"},
    {"desc": "业绩公告 RPO = 10-Q 披露的 RPO", "lhs": "{Q1.rpo}", "rhs": str(grab("q1q", r"Remaining performance obligations were \$ ?(\d+) billion")[0] * 10), "tol": 0.5, "source": "10-Q"},
    {"desc": "双源：上季收入（10-Q vs 雅虎）", "lhs": "{Q1.rev_x}", "rhs": str(yi.loc["Operating Revenue", yc] / 1e8), "tol_pct": 0.1, "source": Y},
    {"desc": "双源：上季经营现金流（公告 vs 雅虎）", "lhs": "{Q1.ocf}", "rhs": str(ycf.loc["Operating Cash Flow", yc] / 1e8), "tol_pct": 0.1, "source": Y},
    {"desc": "双源：上季资本开支（公告 vs 雅虎）", "lhs": "{Q1.capex}", "rhs": str(-ycf.loc["Capital Expenditure", yc] / 1e8), "tol_pct": 0.1, "source": Y},
    {"desc": "双源：上季折旧（10-Q vs 雅虎）", "lhs": "{Q1.dep}", "rhs": str(ycf.loc["Depreciation", yc] / 1e8), "tol_pct": 0.5, "source": Y},
    {"desc": "双源：上季利息支出（10-Q vs 雅虎）", "lhs": "{Q1.int}", "rhs": str(yi.loc["Interest Expense", yc] / 1e8), "tol_pct": 0.5, "source": Y},
    {"desc": "双源：上季股息（10-Q vs 雅虎）", "lhs": "{Q1.div}", "rhs": str(-ycf.loc["Cash Dividends Paid", yc] / 1e8), "tol_pct": 0.5, "source": Y},
]

(HERE / "facts.json").write_text(json.dumps({"asof": ASOF, "fetched_at": NOW, "facts": facts, "tranches": TRANCHES, "checks": CHECKS,
                                            "coverage": {"雅虎机构评级变动表": {"last": AR[-1]["date"], "max_gap_days": 14}}},
                                            ensure_ascii=False, indent=1))
print(f"[build] {len(facts)} 条事实 → {HERE / 'facts.json'}")
for k, v in facts.items():
    print(f"  {k:22s} {v['value']:>14,.2f} {v['unit']:9s} {v['label']}")
