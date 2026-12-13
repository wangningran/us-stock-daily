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

(HERE / "facts.json").write_text(json.dumps({"asof": ASOF, "fetched_at": NOW, "facts": facts, "tranches": TRANCHES,
                                            "coverage": {"雅虎机构评级变动表": {"last": AR[-1]["date"], "max_gap_days": 14}}},
                                            ensure_ascii=False, indent=1))
print(f"[build] {len(facts)} 条事实 → {HERE / 'facts.json'}")
for k, v in facts.items():
    print(f"  {k:22s} {v['value']:>14,.2f} {v['unit']:9s} {v['label']}")
