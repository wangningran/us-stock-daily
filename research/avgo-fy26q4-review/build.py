"""博通 2026 财年第四季度财报点评：事实库。

- 公司公告（8-K 业绩公告、10 月 26 日担保 8-K、第三季度 10-Q）中的数字按标签从原文抓取，抓不到即报错；
- 行情、评级、目标价、盈利预测修正来自雅虎财经；
- 派生数字（毛利率、自由现金流率、应收账款周转天数等）在此计算并写明算法。

用法：python research/avgo-fy26q4-review/build.py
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
ASOF = "2026-12-11"
LAST_EARN = "2026-09-02"     # 上次财报（盘后）
EARN = "2026-12-09"          # 本次财报（盘后）
NOW = datetime.now(timezone.utc).isoformat(timespec="seconds")
CDN = "https://cdn.yahoofinance.com/prod/sec-filings/0001730168/"
DOCS = {
    "q4": ("博通 8-K 2026 财年第四季度业绩公告（2026-12-09）", CDN + "000173016826000089/avgo-11012026x8kxex99.htm"),
    "q3": ("博通 8-K 2026 财年第三季度业绩公告（2026-09-02）", CDN + "000173016826000076/avgo-08022026x8kxex99.htm"),
    "bs": ("博通 8-K 设立 AI 机架租赁担保（2026-10-27）", CDN + "000119312526434271/d148323d8k.htm"),
    "q3q": ("博通 10-Q 2026 财年第三季度（2026-09）", CDN + "000173016826000080/avgo-20260802.htm"),
    "q25": ("博通 8-K 2025 财年第四季度业绩公告（2025-12-11）", CDN + "000173016825000116/avgo-11022025x8kxex99.htm"),
    "q1": ("博通 8-K 2026 财年第一季度业绩公告（2026-03-04）", CDN + "000173016826000011/avgo-02012026x8kxex99.htm"),
    "q2": ("博通 8-K 2026 财年第二季度业绩公告（2026-06-03）", CDN + "000173016826000051/avgo-05032026x8kxex99.htm"),
}
facts: dict = {}
Y = "雅虎财经"


def add(fid, label, value, unit, source, url, date=ASOF, decimals=1, how=""):
    facts[fid] = {"id": fid, "label": label, "value": round(float(value), 6), "unit": unit, "decimals": decimals,
                  "symbol": "AVGO", "date": date, "source": source, "url": url, "fetched_at": NOW, "how": how}


def num(s) -> float:
    s = str(s).strip().replace(",", "")
    return -float(s.strip("() ")) if s.startswith("(") else float(s)


def grab(doc, pattern, n=1):
    m = re.search(pattern, fetch(DOCS[doc][1]))
    if not m:
        raise SystemExit(f"✗ 在 {DOCS[doc][0]} 里找不到：{pattern}")
    return [num(g) for g in m.groups()[:n]]


def from_doc(doc, fid, label, pattern, unit, scale=1.0, idx=0, decimals=1, n=1):
    v = grab(doc, pattern, n)[idx] * scale
    add(fid, label, v, unit, *DOCS[doc], decimals=decimals, how=f"公告原文抓取：{pattern[:60]}")
    return v


q = lambda doc: DOCS[doc]
N = r"\(?[\d,]+(?:\.\d+)? ?\)?"
D = r"(\d+(?:\.\d+)?)"

# ---------------------------------------------------------------- 本季业绩（2026 财年第四季度）
pass
from_doc("q4", "R.rev_g", "本季收入同比增速", r"for the fourth quarter, up (\d+) percent", "pct_plain", decimals=0)
from_doc("q4", "R.ai", "本季 AI 半导体收入", rf"AI semiconductor revenue of \${D} billion increased", "usd_yi", 10)
from_doc("q4", "R.ai_g", "本季 AI 半导体收入同比增速", r"AI semiconductor revenue of \$[\d.]+ billion increased (\d+)%", "pct_plain", decimals=0)
from_doc("q4", "R.eps", "本季非 GAAP 摊薄 EPS", rf"Non-GAAP diluted EPS of \${D} for the fourth quarter", "usd", decimals=2)
semi, soft = grab("q4", rf"Semiconductor solutions \$ ({N}) \d+ % \$ {N} \d+ % \+\d+ % Infrastructure software ({N}) ", 2)
add("R.semi", "本季半导体业务收入", semi / 100, "usd_yi", *q("q4"), decimals=1)
add("R.soft", "本季基础设施软件收入", soft / 100, "usd_yi", *q("q4"), decimals=1)
from_doc("q4", "R.soft_g", "本季基础设施软件收入同比增速", rf"Infrastructure software {N} \d+ {N} \d+ \+(\d+) %", "pct_plain", decimals=0)
add("R.nonai", "本季非 AI 半导体收入", semi / 100 - facts["R.ai"]["value"], "usd_yi", "计算", "", decimals=1,
    how="半导体业务收入 − AI 半导体收入")
rev_q4, rev_q3, rev_q4p = grab("q4", rf"Revenue \$ ({N}) \$ ({N}) \$ ({N}) \$ {N} \$ {N} Cost of revenue", 3)
add("R.rev", "本季收入", rev_q4 / 100, "usd_yi", *q("q4"), decimals=1)
add("R.rev_q3", "上季收入（表格精确值）", rev_q3 / 100, "usd_yi", *q("q4"), decimals=1)
add("R.rev_p", "去年同期收入（表格精确值）", rev_q4p / 100, "usd_yi", *q("q4"), decimals=1)
cor_q4, cor_q3, cor_q4p = grab("q4", rf"Cost of revenue: Cost of revenue ({N}) ({N}) ({N}) ", 3)
for k, rv, cr, nm in (("q4", rev_q4, cor_q4, "本季"), ("q3", rev_q3, cor_q3, "上季"), ("q4p", rev_q4p, cor_q4p, "去年同期")):
    add(f"GM.{k}", f"{nm}毛利率（不含无形资产摊销和重组费用）", (1 - cr / rv) * 100, "pct_plain", *q("q4"), decimals=1,
        how="1 − 营业成本（不含收购无形资产摊销、重组费用）÷ 收入")
oi, = grab("q4", rf"Operating income \$ {N} \$ {N} \+\d+ % \$ ({N}) ")
add("R.opm", "本季非 GAAP 营业利润率", oi / rev_q4 * 100, "pct_plain", *q("q4"), decimals=1)
ocf_q4, ocf_q3, ocf_q4p = grab("q4", rf"Net cash provided by operating activities \$ ({N}) \$ ({N}) \$ ({N})", 3)
cap_q4, cap_q3, cap_q4p = grab("q4", rf"Purchases of property, plant and equipment ({N}) ({N}) ({N})", 3)
for k, o, c, rv, nm in (("q4", ocf_q4, cap_q4, rev_q4, "本季"), ("q3", ocf_q3, cap_q3, rev_q3, "上季"), ("q4p", ocf_q4p, cap_q4p, rev_q4p, "去年同期")):
    add(f"CF.{k}.ocf", f"{nm}经营现金流", o / 100, "usd_yi", *q("q4"), decimals=1)
    add(f"CF.{k}.fcf", f"{nm}自由现金流", (o + c) / 100, "usd_yi", *q("q4"), decimals=1)
    add(f"CF.{k}.fcf_m", f"{nm}自由现金流率", (o + c) / rv * 100, "pct_plain", *q("q4"), decimals=0)
ar_q4, ar_q3, ar_q4p = grab("q4", rf"Trade accounts receivable, net \(({N})\) \(({N})\) \(({N})\)", 3)
add("WC.ar_chg_q4", "本季应收账款增加（现金流量表）", ar_q4 / 100, "usd_yi", *q("q4"), decimals=1)
add("WC.ar_chg_q3", "上季应收账款增加（现金流量表）", ar_q3 / 100, "usd_yi", *q("q4"), decimals=1)
inv_q4, inv_q3 = grab("q4", rf"Changes in assets.*?Inventory \(({N})\) \(({N})\)", 2)
add("WC.inv_chg_q4", "本季存货增加（现金流量表）", inv_q4 / 100, "usd_yi", *q("q4"), decimals=1)
ar_end, ar_beg = grab("q4", rf"Trade accounts receivable, net ({N}) ({N}) Inventory", 2)
inv_end, inv_beg = grab("q4", rf"Inventory ({N}) ({N}) Other current assets", 2)
add("BS.ar", "本季末应收账款", ar_end / 100, "usd_yi", *q("q4"), decimals=0)
add("BS.ar_p", "一年前应收账款（2025 财年末）", ar_beg / 100, "usd_yi", *q("q4"), decimals=0)
add("BS.inv", "本季末存货", inv_end / 100, "usd_yi", *q("q4"), decimals=0)
add("BS.inv_p", "一年前存货（2025 财年末）", inv_beg / 100, "usd_yi", *q("q4"), decimals=0)
add("BS.dso", "本季应收账款周转天数", ar_end / rev_q4 * 91, "count", "计算", "", decimals=0, how="期末应收账款 ÷ 季度收入 × 91")
add("BS.dso_p", "去年同期应收账款周转天数", ar_beg / rev_q4p * 91, "count", "计算", "", decimals=0)
from_doc("q4", "BS.cash", "本季末现金及现金等价物", rf"cash and cash equivalents at the end of the fiscal quarter were \${D} billion", "usd_yi", 10)
from_doc("q4", "R.div", "季度股息（每股）", rf"to \${D} per share", "usd", decimals=2)
from_doc("q4", "R.div_g", "股息较上季提高", r"dividend increased by (\d+) percent", "pct_plain", decimals=0)
from_doc("q4", "R.buyback", "回购授权（至 2027 年底）", r"share repurchases of up to \$(\d+) billion", "usd_yi", 10, decimals=0)

# 下季指引
from_doc("q4", "G.rev", "下季（2027 财年第一季度）收入指引", rf"revenue guidance of approximately \${D} billion, an increase", "usd_yi", 10)
from_doc("q4", "G.rev_g", "下季收入指引同比增速", r"an increase of (\d+) percent from the prior year period • First", "pct_plain", decimals=0)
from_doc("q4", "G.ai", "下季 AI 半导体收入指引", rf"we expect AI semiconductor revenue of \${D} billion", "usd_yi", 10)
from_doc("q4", "G.opm", "下季非 GAAP 营业利润率指引", r"operating income guidance of approximately (\d+) percent", "pct_plain", decimals=0)

# 上次财报给出的本季指引与上季业绩
from_doc("q3", "P.rev_guide", "上次财报给出的本季收入指引", rf"Fourth quarter fiscal year 2026 revenue guidance of approximately \${D} billion", "usd_yi", 10)
from_doc("q3", "P.ai_guide", "上次财报给出的本季 AI 半导体收入指引", rf"expect AI semiconductor revenue to accelerate to \${D} billion", "usd_yi", 10)
from_doc("q3", "P.rev", "上季收入", rf"Revenue of \${D} billion for the third quarter", "usd_yi", 10)
from_doc("q3", "P.ai", "上季 AI 半导体收入", rf"Q3 AI semiconductor revenue of \${D} billion", "usd_yi", 10)
from_doc("q3", "P.cash", "上季末现金及现金等价物", rf"cash and cash equivalents at the end of the fiscal quarter were \${D} billion", "usd_yi", 10)
add("X.rev_vs_guide", "本季收入较公司指引", (facts["R.rev"]["value"] / facts["P.rev_guide"]["value"] - 1) * 100, "pct", "计算", "", decimals=1)
add("X.ai_vs_guide", "本季 AI 收入较公司指引", (facts["R.ai"]["value"] / facts["P.ai_guide"]["value"] - 1) * 100, "pct", "计算", "", decimals=1)
add("X.ai_qoq", "本季 AI 收入环比增速", (facts["R.ai"]["value"] / facts["P.ai"]["value"] - 1) * 100, "pct", "计算", "", decimals=0)
add("X.gai_qoq", "下季 AI 收入指引环比增速", (facts["G.ai"]["value"] / facts["R.ai"]["value"] - 1) * 100, "pct", "计算", "", decimals=0)
add("X.ai_share", "本季 AI 收入占总收入比例", facts["R.ai"]["value"] / facts["R.rev"]["value"] * 100, "pct_plain", "计算", "", decimals=0)
add("X.gm_chg", "本季毛利率同比变化", facts["GM.q4"]["value"] - facts["GM.q4p"]["value"], "pp", "计算", "", decimals=1)
add("X.ar_x", "本季末应收账款是一年前的倍数", ar_end / ar_beg, "x", "计算", "", decimals=1)

# ---------------------------------------------------------------- 担保与融资安排（10-Q、8-K）
from_doc("q3q", "BK.q3_max", "第三季度 10-Q 披露的担保最大潜在负债", r"maximum potential liability under the Backstop upon the deployment of all AI racks, on an undiscounted basis, was approximately \$ ?(\d+) billion", "usd_yi", 10, decimals=0)
from_doc("q3q", "BK.q3_pct", "第三季度担保触发比例（未偿租金的百分比）", r"difference between (\d+) ?% of the outstanding amounts owed", "pct_plain", decimals=1)
from_doc("q3q", "BK.notes", "客户可向博通发行的可转换票据上限", r"aggregate principal amount of \$ ?(\d+) billion", "usd_yi", 10, decimals=0)
from_doc("bs", "BK.oct_max", "10 月 26 日担保最大潜在负债", r"Backstop upon the deployment of the AI racks, on an undiscounted basis, is approximately \$(\d+) billion", "usd_yi", 10, decimals=0)
from_doc("bs", "BK.oct_pct", "10 月 26 日担保触发比例", r"difference between (\d+(?:\.\d+)?)% of the outstanding amounts owed", "pct_plain", decimals=1)
add("BK.oct_x_cash", "10 月担保最大潜在负债 ÷ 本季末现金", facts["BK.oct_max"]["value"] / facts["BS.cash"]["value"], "x", "计算", "", decimals=1)

# ---------------------------------------------------------------- 行情（雅虎）
SY = {"AVGO": "博通", "NVDA": "英伟达", "MRVL": "Marvell", "SMH": "半导体 ETF", "^GSPC": "标普 500", "ORCL": "甲骨文"}
px = yf.download(list(SY), start="2026-08-25", auto_adjust=False, progress=False)["Close"]
px.index = pd.to_datetime(px.index).tz_localize(None)
px = px[px.index <= ASOF]
yurl = "https://finance.yahoo.com/quote/AVGO/history"
r = px.pct_change() * 100
for s, n in SY.items():
    k = s.strip("^")
    add(f"W.{k}", f"{n} 上次财报以来涨跌幅（{LAST_EARN} 收盘至 {ASOF}）", (px[s].iloc[-1] / px[s].loc[LAST_EARN] - 1) * 100, "pct", Y, yurl, decimals=1)
    add(f"W0.{k}", f"{n} 窗口期至财报前（{LAST_EARN} 至 {EARN} 收盘）", (px[s].loc[EARN] / px[s].loc[LAST_EARN] - 1) * 100, "pct", Y, yurl, decimals=1)
    for d in ("2026-09-03", "2026-11-05", "2026-11-20", "2026-12-04", "2026-12-10", "2026-12-11"):
        add(f"D.{k}.{d[5:].replace("-","")}", f"{n} {d} 涨跌幅", r[s].loc[d], "pct", Y, yurl, date=d, decimals=2)
    add(f"E2.{k}", f"{n} 财报后两个交易日涨跌幅（{EARN} 至 {ASOF}）", (px[s].iloc[-1] / px[s].loc[EARN] - 1) * 100, "pct", Y, yurl, decimals=1)
add("M.close", f"博通收盘价（{ASOF}）", px.AVGO.iloc[-1], "usd", Y, yurl, decimals=2)
add("M.pre", f"博通财报前收盘价（{EARN}）", px.AVGO.loc[EARN], "usd", Y, yurl, decimals=2)
w = px.AVGO[px.index >= LAST_EARN]
add("M.hi", "窗口期最高收盘价", w.max(), "usd", Y, yurl, date=f"{w.idxmax():%Y-%m-%d}", decimals=2)
add("M.lo", "窗口期最低收盘价", w.min(), "usd", Y, yurl, date=f"{w.idxmin():%Y-%m-%d}", decimals=2)
add("M.big_days", "窗口期单日涨跌超过 4% 的交易日数", (r.AVGO[r.index > LAST_EARN].abs() > 4).sum(), "count", Y, yurl, decimals=0)
add("X.rel_smh", "窗口期博通相对半导体 ETF 的超额收益", facts["W.AVGO"]["value"] - facts["W.SMH"]["value"], "pp", "计算", "", decimals=1)
add("X.rel_e2", "财报后两日博通相对半导体 ETF 的超额收益", facts["E2.AVGO"]["value"] - facts["E2.SMH"]["value"], "pp", "计算", "", decimals=1)

tk = yf.Ticker("AVGO")
info = tk.info
add("M.off_hi", "距 52 周高点", (px.AVGO.iloc[-1] / info["fiftyTwoWeekHigh"] - 1) * 100, "pct", Y, yurl, decimals=0)
et = tk.eps_trend
aurl = "https://finance.yahoo.com/quote/AVGO/analysis"
for per, nm in (("0q", "2027 财年第一季度"), ("0y", "2027 财年")):
    add(f"C.eps_{per}", f"{nm} EPS 一致预期（当前）", et.loc[per, "current"], "usd", Y, aurl, decimals=2)
    add(f"C.eps_{per}_7d", f"{nm} EPS 一致预期（7 天前，即财报前）", et.loc[per, "7daysAgo"], "usd", Y, aurl, decimals=2)
    add(f"C.eps_{per}_rev", f"{nm} EPS 一致预期财报后上调幅度", (et.loc[per, "current"] / et.loc[per, "7daysAgo"] - 1) * 100, "pct", "计算", "", decimals=1)
add("C.eps_1y", "2028 财年 EPS 一致预期", et.loc["+1y", "current"], "usd", Y, aurl, decimals=2)
add("X.pe_fy27", "现价 ÷ 2027 财年 EPS 一致预期", px.AVGO.iloc[-1] / et.loc["0y", "current"], "x", "计算", "", decimals=1)
add("X.pe_fy28", "现价 ÷ 2028 财年 EPS 一致预期", px.AVGO.iloc[-1] / et.loc["+1y", "current"], "x", "计算", "", decimals=1)
eh = tk.earnings_history
row = eh.iloc[-1]
add("C.eps_q4_est", "本季 EPS 一致预期（雅虎，财报前）", row["epsEstimate"], "usd", Y, aurl, decimals=2)
add("C.eps_q4_sur", "本季 EPS 超出雅虎一致预期", row["surprisePercent"] * 100, "pct", Y, aurl, decimals=1)

apt = tk.analyst_price_targets
for k, lab in (("mean", "平均"), ("median", "中位数"), ("high", "最高"), ("low", "最低")):
    add(f"AT.{k}", f"卖方目标价{lab}（雅虎）", apt[k], "usd", Y, aurl, decimals=0)
    add(f"AT.{k}_up", f"卖方目标价{lab}相对现价", (apt[k] / px.AVGO.iloc[-1] - 1) * 100, "pct", "计算", "", decimals=0)
rs = tk.recommendations_summary.set_index("period")
for per, tag in (("0m", ""), ("-3m", "_3m")):
    x = rs.loc[per]
    tot = sum(int(x[k]) for k in ("strongBuy", "buy", "hold", "sell", "strongSell"))
    add(f"REC.total{tag}", "给出评级的分析师总数", tot, "count", Y, aurl, decimals=0)
    add(f"REC.buy{tag}", "买入及强烈买入人数", x["strongBuy"] + x["buy"], "count", Y, aurl, decimals=0)
    add(f"REC.hold{tag}", "持有人数", x["hold"], "count", Y, aurl, decimals=0)
    add(f"REC.sell{tag}", "卖出及强烈卖出人数", x["sell"] + x["strongSell"], "count", Y, aurl, decimals=0)
ud = tk.upgrades_downgrades.reset_index()
ud = ud[(ud.GradeDate >= LAST_EARN) & (ud.GradeDate <= ASOF + " 23:59")].sort_values("GradeDate")
AR = []
for i, x in enumerate(ud.itertuples()):
    add(f"AR.{i}.to", f"{x.Firm} {x.GradeDate:%Y-%m-%d} 目标价", x.currentPriceTarget, "usd", Y, aurl, decimals=0)
    add(f"AR.{i}.from", f"{x.Firm} 此前目标价", x.priorPriceTarget, "usd", Y, aurl, decimals=0)
    AR.append({"i": i, "date": f"{x.GradeDate:%Y-%m-%d}", "firm": x.Firm, "grade": x.ToGrade, "from_grade": x.FromGrade,
               "action": x.priceTargetAction})

# ================================================================ 深化部分
# ---- 一、AI 收入：历次指引与实际（各季业绩公告原文）
HIST = [  # (季度键, 给出指引的公告, 指引句式, 公布实际的公告, 实际句式, 总收入指引句式, 总收入实际句式)
    ("fy26q1", "q25", r"expect AI semiconductor revenue to double year-over-year to \$(\d+\.\d) billion",
     "q1", r"Q1 AI revenue of \$(\d+\.\d) billion", r"We forecast Q1.26 total revenue of \$(\d+\.\d) billion",
     r"Consolidated revenue grew \d+% year-over-year to a record \$(\d+\.\d) billion"),
    ("fy26q2", "q1", r"expect AI semiconductor revenue to be \$(\d+\.\d) billion in Q2",
     "q2", r"Q2 semiconductor revenue from AI of \$(\d+\.\d) billion", r"In Q2 we expect revenue growth to increase \d+% year-over-year to \$(\d+\.\d) billion",
     r"Q2 consolidated revenue grew \d+% year-over-year to a record \$(\d+\.\d) billion"),
    ("fy26q3", "q2", r"in Q3 we expect semiconductor revenue from AI to grow over 200 percent year-over-year to \$(\d+\.\d) billion",
     "q3", r"Q3 AI semiconductor revenue of \$(\d+\.\d) billion", r"In Q3 we expect consolidated revenue growth to increase \d+% year-over-year to \$(\d+\.\d) billion",
     r"consolidated revenue grew \d+% year-over-year to \$(\d+\.\d) billion"),
    ("fy26q4", "q3", r"expect AI semiconductor revenue to accelerate to \$(\d+\.\d) billion",
     "q4", r"In Q4, AI semiconductor revenue of \$(\d+\.\d) billion", r"Q4 consolidated revenue growth is forecasted to increase \d+% year-over-year to \$(\d+\.\d) billion",
     r"Consolidated revenue grew \d+% year-over-year to \$(\d+\.\d) billion"),
]
ai_fy26 = 0.0
for k, gd, gp, ad, ap, rgp, rap in HIST:
    g = from_doc(gd, f"H.{k}.ai_g", f"{k} AI 收入指引（上一季公告给出）", gp, "usd_yi", 10)
    a = from_doc(ad, f"H.{k}.ai", f"{k} AI 收入实际", ap, "usd_yi", 10)
    rg = from_doc(gd, f"H.{k}.rev_g", f"{k} 总收入指引", rgp, "usd_yi", 10)
    ra = from_doc(ad, f"H.{k}.rev", f"{k} 总收入实际", rap, "usd_yi", 10)
    add(f"H.{k}.ai_beat", f"{k} AI 收入较指引", (a / g - 1) * 100, "pct", "计算", "", decimals=1)
    add(f"H.{k}.rev_beat", f"{k} 总收入较指引", (ra / rg - 1) * 100, "pct", "计算", "", decimals=1)
    ai_fy26 += a
add("T.ai_fy26", "2026 财年 AI 半导体收入合计（四个季度相加）", ai_fy26, "usd_yi", "计算", "", decimals=0,
    how="各季业绩公告 AI 收入相加")
T27 = 1250.0  # 2027 财年 AI 收入目标，来自电话会报道 [S6]，正文引用时注明出处
add("T.fy27_g", "2027 财年 AI 收入目标较 2026 财年增长", (T27 / ai_fy26 - 1) * 100, "pct_plain", "计算", "", decimals=0,
    how="1250 亿美元（电话会报道）÷ 2026 财年 AI 收入合计 − 1")
rest = T27 - facts["G.ai"]["value"]
add("T.rest", "扣除一季度指引后，后三个季度需完成的 AI 收入", rest, "usd_yi", "计算", "", decimals=0)
add("T.rest_avg", "后三个季度平均每季需完成的 AI 收入", rest / 3, "usd_yi", "计算", "", decimals=0)
add("T.rest_vs_q1", "后三季平均较一季度指引高", (rest / 3 / facts["G.ai"]["value"] - 1) * 100, "pct_plain", "计算", "", decimals=0)
lo, hi = 0.0, 1.0
for _ in range(60):  # 求恒定环比增速 x：26×(1+(1+x)+(1+x)²+(1+x)³)=1250
    x = (lo + hi) / 2
    tot = sum(facts["G.ai"]["value"] * (1 + x) ** i for i in range(4))
    lo, hi = (x, hi) if tot < T27 else (lo, x)
add("T.qoq", "达成全年目标所需的恒定环比增速（自一季度指引起）", x * 100, "pct_plain", "计算", "", decimals=0,
    how="二分法求解 26×Σ(1+x)^i (i=0..3) = 1250")
add("T.q4_27", "按恒定环比增速推算的 2027 财年第四季度 AI 收入", facts["G.ai"]["value"] * (1 + x) ** 3, "usd_yi", "计算", "", decimals=0)
for i, lab in ((1, "第二"), (2, "第三")):
    add(f"T.q{i+1}_27", f"按恒定环比增速推算的 2027 财年{lab}季度 AI 收入", facts["G.ai"]["value"] * (1 + x) ** i, "usd_yi", "计算", "", decimals=0)

# 财报后首个交易日反应：发布日取自各季业绩公告 8-K 的提交日（均为盘后发布），涨跌幅为次一交易日收盘相对发布日收盘
EARN_DAYS = [("fy26q1", "2026-03-04", "q1"), ("fy26q2", "2026-06-03", "q2"), ("fy26q3", "2026-09-02", "q3"), ("fy26q4", "2026-12-09", "q4")]
hx = yf.download(["AVGO", "^GSPC"], start="2026-02-25", end="2026-12-12", auto_adjust=False, progress=False)["Close"]
hx.index = pd.to_datetime(hx.index).tz_localize(None)
for k, d0, doc in EARN_DAYS:
    i0 = hx.index.get_loc(pd.Timestamp(d0))
    d1 = f"{hx.index[i0 + 1]:%Y-%m-%d}"
    for s_, n_, tag in (("AVGO", "博通", "r"), ("^GSPC", "标普 500", "spx")):
        add(f"RX.{k}.{tag}", f"{k} 财报后首个交易日{n_}涨跌幅（{d0} 盘后发布，{d1} 收盘）",
            (hx[s_].iloc[i0 + 1] / hx[s_].iloc[i0] - 1) * 100, "pct", Y, yurl, date=d1, decimals=1,
            how=f"发布日取自 {DOCS[doc][0]}")
    add(f"RX.{k}.ex", f"{k} 财报后首个交易日博通相对标普 500 的超额涨跌",
        facts[f"RX.{k}.r"]["value"] - facts[f"RX.{k}.spx"]["value"], "pp", "计算", "", date=d1, decimals=1)
# 财报前期权隐含波动：雅虎无历史期权数据，取媒体报道值（正文图注逐条引用来源 [S17][S18][S19]）；第一季度未查到
IMPLIED = {"fy26q2": (8.6, "tastylive 财报前瞻（2026-06）", "https://www.tastylive.com/news-insights/broadcom-earnings-preview-ai-demand-guidance-and-an-8-6-expected-move"),
           "fy26q3": (7.0, "Invezz（2026-09-02）", "https://invezz.com/news/2026/09/02/broadcom-options-price-a-7-earnings-swing-will-avgo-hit-400-or-fall-below-343/"),
           "fy26q4": (10.6, "24/7 Wall St.（2026-12-09）", "https://247wallst.com/investing/2026/12/09/broadcom-earnings-could-swing-the-stock-by-double-digits/")}
for k, (v_, src_, u_) in IMPLIED.items():
    add(f"IM.{k}", f"{k} 财报前期权隐含波动（媒体报道）", v_, "pct_plain", src_, u_, decimals=1)
rx_abs = [abs(facts[f"RX.{k}.r"]["value"]) for k, _, _ in EARN_DAYS]
add("RX.mean_abs", "过去四次财报后首个交易日博通涨跌幅绝对值的平均", sum(rx_abs) / 4, "pct_plain", "计算", "", decimals=1)
avg_beat = sum(facts[f"H.{k[0]}.ai_beat"]["value"] for k in HIST) / len(HIST)
add("T.avg_beat", "过去四个季度 AI 收入平均超出指引幅度", avg_beat, "pct_plain", "计算", "", decimals=1)

# ---- 二、客户集中度与应收账款保理（第三季度 10-Q）
from_doc("q3q", "CC.dist_q3", "单一分销商客户占第三季度收入比例", r"accounted for (\d+)% and \d+% of our net revenue for the fiscal quarter and three fiscal quarters ended August 2, 2026", "pct_plain", decimals=0)
from_doc("q3q", "CC.dist_q3p", "该分销商占去年同期收入比例", r"and (\d+)% and \d+% of our net revenue for the fiscal quarter and three fiscal quarters ended August 3, 2025", "pct_plain", decimals=0)
from_doc("q3q", "CC.top5_q3", "前五大终端客户占第三季度收入比例", r"accounted for approximately (\d+)% and \d+% of our net revenue for the fiscal quarter", "pct_plain", decimals=0)
from_doc("q3q", "CC.top5_q3p", "前五大终端客户占去年同期收入比例", r"and approximately (\d+)% of our net revenue for each of the fiscal quarter", "pct_plain", decimals=0)
from_doc("q3q", "CC.fact_q3", "第三季度保理出售的应收账款", rf"sold under the factoring arrangements were \$ ({N}) million", "usd_yi", 0.01, decimals=0)
from_doc("q3q", "CC.fact_q3p", "去年同期保理出售的应收账款", rf"respectively, and \$ ({N}) million and \$ {N} million during the fiscal quarter and three fiscal quarters ended August 3, 2025", "usd_yi", 0.01, decimals=0)

# ---- 三、分部利润率（第三季度 10-Q 分部营业利润 ÷ 第三季度业绩公告分部收入）
so_q3, so_q3p = grab("q3q", rf"Operating Income by Segment.*?Semiconductor solutions \$ ({N}) \$ ({N}) \$ {N} \d+ %", 2)
sw_q3, sw_q3p = grab("q3q", rf"Operating Income by Segment.*?Infrastructure software ({N}) ({N}) {N} \d+ % {N} {N}", 2)
sr_q3, sr_q3p = grab("q3", rf"Semiconductor solutions \$ ({N}) \d+ % \$ ({N}) \d+ %", 2)
wr_q3, wr_q3p = grab("q3", rf"Infrastructure software ({N}) \d+ ({N}) \d+ \+\d+ %", 2)
for k, o, rv, nm in (("semi", so_q3, sr_q3, "半导体"), ("soft", sw_q3, wr_q3, "基础设施软件")):
    add(f"SG.{k}_q3", f"第三季度{nm}分部营业利润率", o / rv * 100, "pct_plain", *q("q3q"), decimals=0, how="分部营业利润 ÷ 分部收入")
for k, o, rv, nm in (("semi", so_q3p, sr_q3p, "半导体"), ("soft", sw_q3p, wr_q3p, "基础设施软件")):
    add(f"SG.{k}_q3p", f"去年同期{nm}分部营业利润率", o / rv * 100, "pct_plain", *q("q3q"), decimals=0)
add("SG.soft_share", "第三季度软件分部占分部营业利润合计的比例", sw_q3 / (so_q3 + sw_q3) * 100, "pct_plain", "计算", "", decimals=0)
add("SG.soft_rev_share", "第三季度软件收入占两分部收入合计比例", wr_q3 / (sr_q3 + wr_q3) * 100, "pct_plain", "计算", "", decimals=0)

# ---- 四、担保压力测试（10 月 8-K 公式：损失 = 72.5% × 未偿租金 − 机架处置价值）
lease = facts["BK.oct_max"]["value"] / (facts["BK.oct_pct"]["value"] / 100)
add("ST.lease", "10 月担保对应的租赁未偿金额（按最大负债反推）", lease, "usd_yi", "计算", "", decimals=0,
    how="最大潜在负债 ÷ 72.5%（最大负债对应处置价值为零的情形）")
fcf26 = grab("q4", rf"Free cash flow \$ {N} \$ {N} \$ {N} \$ ({N})")[0]
add("ST.fcf26", "2026 财年自由现金流", fcf26 / 100, "usd_yi", *q("q4"), decimals=0)
for r_ in (0, 20, 40, 60):
    add(f"A.r{r_}", f"假设：机架残值率 {r_}%", r_, "pct_plain", "本报假设", "", decimals=0)
    loss = max(0.0, facts["BK.oct_pct"]["value"] / 100 - r_ / 100) * lease
    add(f"ST.loss{r_}", f"残值率 {r_}% 时的担保损失", loss, "usd_yi", "计算", "", decimals=0,
        how=f"(72.5% − {r_}%) × 租赁未偿金额")
    add(f"ST.fcf{r_}", f"担保损失 ÷ 2026 财年自由现金流（残值假设 {r_}%）", loss / (fcf26 / 100) * 100, "pct_plain", "计算", "", decimals=0)
    add(f"ST.cash{r_}", f"担保损失 ÷ 本季末现金（残值假设 {r_}%）", loss / facts["BS.cash"]["value"] * 100, "pct_plain", "计算", "", decimals=0)

# ---- 五、同业估值（雅虎一致预期；统一取约对应 2027 日历年的财年）
PEERS = {"AVGO": ("博通", "0y", "2027 财年（至 2027 年 11 月）"), "NVDA": ("英伟达", "+1y", "2028 财年（至 2028 年 1 月）"),
         "MRVL": ("Marvell", "+1y", "2028 财年（至 2028 年 1 月）"), "AMD": ("AMD", "+1y", "2027 财年（至 2027 年 12 月）")}
for s, (n, per, lab) in PEERS.items():
    t_ = yf.Ticker(s); e_ = t_.eps_trend; p_ = t_.info["currentPrice"]
    u_ = f"https://finance.yahoo.com/quote/{s}/analysis"
    add(f"PV.{s}.pe", f"{n} 现价 ÷ {lab} EPS 一致预期", p_ / e_.loc[per, "current"], "x", Y, u_, decimals=1)
    add(f"PV.{s}.rev90", f"{n} {lab} EPS 一致预期近 90 天变化", (e_.loc[per, "current"] / e_.loc[per, "90daysAgo"] - 1) * 100, "pct", Y, u_, decimals=1)
    facts[f"PV.{s}.pe"]["symbol"] = s; facts[f"PV.{s}.rev90"]["symbol"] = s
add("PV.AVGO.g28", "博通 2028 财年 EPS 一致预期较 2027 财年增长", (et.loc["+1y", "current"] / et.loc["0y", "current"] - 1) * 100, "pct_plain", "计算", "", decimals=0)

# ---- 六、情景定价：目标价对应的倍数与敏感性
eps28 = et.loc["+1y", "current"]
for k in ("low", "median", "high"):
    add(f"VX.{k}", f"目标价{k}对应 2028 财年 EPS 倍数", apt[k] / eps28, "x", "计算", "", decimals=1)
for m_ in (11, 14, 17):
    add(f"A.m{m_}", f"假设：估值倍数 {m_} 倍", m_, "x", "本报假设", "", decimals=0)
add("A.e_m20", "假设：盈利预测下调幅度", 20, "pct_plain", "本报假设", "", decimals=0)
add("A.e_p10", "假设：盈利预测上调幅度", 10, "pct_plain", "本报假设", "", decimals=0)
for ek, ef in (("m20", 0.8), ("base", 1.0), ("p10", 1.1)):
    for m_ in (11, 14, 17):
        add(f"VS.{ek}.{m_}", f"2028 财年 EPS×{ef} × {m_} 倍", eps28 * ef * m_, "usd", "计算", "", decimals=0)
        add(f"VS.{ek}.{m_}.up", f"2028 财年 EPS×{ef} × {m_} 倍相对现价", (eps28 * ef * m_ / px.AVGO.iloc[-1] - 1) * 100, "pct", "计算", "", decimals=0)

# ---- 七、需求端：四家云厂商资本开支（雅虎季度现金流量表）
cx_now = cx_ago = 0.0
for s, n in (("MSFT", "微软"), ("GOOGL", "谷歌"), ("META", "Meta"), ("AMZN", "亚马逊")):
    cf_ = yf.Ticker(s).quarterly_cashflow.loc["Capital Expenditure"]
    cf_.index = pd.to_datetime(cf_.index)
    a_, b_ = -cf_.loc["2026-09-30"] / 1e8, -cf_.loc["2025-09-30"] / 1e8
    u_ = f"https://finance.yahoo.com/quote/{s}/cash-flow"
    add(f"HC.{s}", f"{n} 2026 年三季度资本开支", a_, "usd_yi", Y, u_, date="2026-09-30", decimals=0)
    add(f"HC.{s}.p", f"{n} 2025 年三季度资本开支", b_, "usd_yi", Y, u_, date="2025-09-30", decimals=0)
    add(f"HC.{s}.g", f"{n} 资本开支同比增长", (a_ / b_ - 1) * 100, "pct_plain", "计算", "", decimals=0)
    for x_ in (f"HC.{s}", f"HC.{s}.p"):
        facts[x_]["symbol"] = s
    cx_now += a_; cx_ago += b_
add("HC.sum", "四家云厂商 2026 年三季度资本开支合计", cx_now, "usd_yi", "计算", "", decimals=0)
add("HC.sum_p", "四家云厂商 2025 年三季度资本开支合计", cx_ago, "usd_yi", "计算", "", decimals=0)
add("HC.sum_g", "四家云厂商资本开支合计同比增长", (cx_now / cx_ago - 1) * 100, "pct_plain", "计算", "", decimals=0)
add("HC.ai_share", "博通第三季度 AI 收入 ÷ 四家云厂商同期资本开支", facts["H.fy26q3.ai"]["value"] / cx_now * 100, "pct_plain", "计算", "", decimals=0,
    how="博通 2026 财年第三季度（5—7 月）AI 收入 ÷ 四家 2026 年三季度（7—9 月）资本开支，口径错开一个月，仅作量级参考")

(HERE / "analyst_actions.json").write_text(json.dumps(AR, ensure_ascii=False, indent=1))


# ================================================================ 口径元数据（供 basis.py 检验）
PERIOD = [  # (id 正则, 统计期)；按顺序匹配第一条
    (r"^R\.(rev_q3)$", "FY26Q3"), (r"^R\.rev_p$", "FY25Q4"), (r"^R\.(div|div_g|buyback)$", None),
    (r"^R\.", "FY26Q4"), (r"^G\.", "FY27Q1"), (r"^P\.(rev_guide|ai_guide)$", "FY26Q4"), (r"^P\.", "FY26Q3"),
    (r"\.q4p$|^CF\.q4p\.", "FY25Q4"), (r"^GM\.q4$|^CF\.q4\.|_q4$", "FY26Q4"), (r"^GM\.q3$|^CF\.q3\.|^WC\..*_q3$", "FY26Q3"),
    (r"^BS\.(ar|inv|dso|cash)$", "FY26Q4"), (r"^BS\.(ar_p|inv_p|dso_p)$", "FY25Q4"),
    (r"^H\.fy26q(\d)\.", lambda m: f"FY26Q{m.group(1)}"), (r"^T\.q\d_27$", "FY27"), (r"^(RX|IM)\.fy26q(\d)\.?", lambda m: f"FY26Q{m.group(2)}"), (r"^RX\.mean_abs$", "FY26"), (r"^T\.(ai_fy26|avg_beat)$|^ST\.fcf26$", "FY26"),
    (r"^(CC|SG)\..*_q3p$", "FY25Q3"), (r"^(CC|SG)\..*_q3$|^SG\.soft_(share|rev_share)$", "FY26Q3"),
    (r"^HC\.\w+\.p$|^HC\.sum_p$", "CY25Q3"), (r"^HC\.(MSFT|GOOGL|META|AMZN|sum)$", "CY26Q3"),
]
for fid, f in facts.items():
    for rx, p in PERIOD:
        m = re.search(rx, fid)
        if m:
            f["period"] = p(m) if callable(p) else p
            break
    if not f.get("period"):
        f.pop("period", None)
KIND = {"yoy": r"^(R\.(rev_g|ai_g|soft_g|div_g)|G\.rev_g|HC\.\w+\.g|HC\.sum_g|X\.gm_chg|X\.ar_x)$", "qoq": r"^X\.(ai_qoq|gai_qoq)$"}
for fid, f in facts.items():
    for k, rx in KIND.items():
        if re.search(rx, fid):
            f["kind"] = k


def calc(fid, expr, align="same", note=None):
    facts[fid]["calc"] = {"expr": expr, "align": align, **({"note": note} if note else {})}


calc("X.rev_vs_guide", "({R.rev}/{P.rev_guide}-1)*100")
calc("X.ai_vs_guide", "({R.ai}/{P.ai_guide}-1)*100")
calc("X.ai_qoq", "({R.ai}/{P.ai}-1)*100", "qoq")
calc("X.gai_qoq", "({G.ai}/{R.ai}-1)*100", "qoq")
calc("X.ai_share", "{R.ai}/{R.rev}*100")
calc("X.gm_chg", "{GM.q4}-{GM.q4p}", "yoy")
calc("X.ar_x", "{BS.ar}/{BS.ar_p}", "yoy")
calc("R.nonai", "{R.semi}-{R.ai}")
calc("BS.dso", "{BS.ar}/{R.rev}*91")
calc("BS.dso_p", "{BS.ar_p}/{R.rev_p}*91")
calc("CF.q4.fcf_m", "{CF.q4.fcf}/{R.rev}*100")
calc("CF.q3.fcf_m", "{CF.q3.fcf}/{R.rev_q3}*100")
calc("CF.q4p.fcf_m", "{CF.q4p.fcf}/{R.rev_p}*100")
calc("BK.oct_x_cash", "{BK.oct_max}/{BS.cash}")
for k in ("fy26q1", "fy26q2", "fy26q3", "fy26q4"):
    calc(f"H.{k}.ai_beat", f"({{H.{k}.ai}}/{{H.{k}.ai_g}}-1)*100")
    calc(f"H.{k}.rev_beat", f"({{H.{k}.rev}}/{{H.{k}.rev_g}}-1)*100")
calc("T.ai_fy26", "{H.fy26q1.ai}+{H.fy26q2.ai}+{H.fy26q3.ai}+{H.fy26q4.ai}", "span")
calc("T.fy27_g", "(1250/{T.ai_fy26}-1)*100")
calc("T.rest", "1250-{G.ai}")
calc("T.rest_avg", "{T.rest}/3")
calc("T.rest_vs_q1", "({T.rest_avg}/{G.ai}-1)*100")
calc("T.q4_27", "{G.ai}*(1+{T.qoq}/100)**3")
calc("T.q2_27", "{G.ai}*(1+{T.qoq}/100)")
calc("T.q3_27", "{G.ai}*(1+{T.qoq}/100)**2")
for k in ("fy26q1", "fy26q2", "fy26q3", "fy26q4"):
    calc(f"RX.{k}.ex", f"{{RX.{k}.r}}-{{RX.{k}.spx}}")
calc("RX.mean_abs", "(abs({RX.fy26q1.r})+abs({RX.fy26q2.r})+abs({RX.fy26q3.r})+abs({RX.fy26q4.r}))/4", "span")
calc("T.avg_beat", "({H.fy26q1.ai_beat}+{H.fy26q2.ai_beat}+{H.fy26q3.ai_beat}+{H.fy26q4.ai_beat})/4", "span")
calc("ST.lease", "{BK.oct_max}/({BK.oct_pct}/100)")
for r_ in (0, 20, 40, 60):
    calc(f"ST.loss{r_}", f"max(0,{{BK.oct_pct}}/100-{{A.r{r_}}}/100)*{{ST.lease}}")
    calc(f"ST.fcf{r_}", f"{{ST.loss{r_}}}/{{ST.fcf26}}*100")
    calc(f"ST.cash{r_}", f"{{ST.loss{r_}}}/{{BS.cash}}*100")
for s_ in ("MSFT", "GOOGL", "META", "AMZN"):
    calc(f"HC.{s_}.g", f"({{HC.{s_}}}/{{HC.{s_}.p}}-1)*100", "yoy")
calc("HC.sum", "{HC.MSFT}+{HC.GOOGL}+{HC.META}+{HC.AMZN}")
calc("HC.sum_p", "{HC.MSFT.p}+{HC.GOOGL.p}+{HC.META.p}+{HC.AMZN.p}")
calc("HC.sum_g", "({HC.sum}/{HC.sum_p}-1)*100", "yoy")
calc("HC.ai_share", "{H.fy26q3.ai}/{HC.sum}*100", "mixed", "博通财年第三季度（5—7 月）与自然年三季度（7—9 月）统计期错开一个月")
calc("X.rel_smh", "{W.AVGO}-{W.SMH}")
calc("X.rel_e2", "{E2.AVGO}-{E2.SMH}")
calc("X.pe_fy27", "{M.close}/{C.eps_0y}")
calc("X.pe_fy28", "{M.close}/{C.eps_1y}")
for per in ("0q", "0y"):
    calc(f"C.eps_{per}_rev", f"({{C.eps_{per}}}/{{C.eps_{per}_7d}}-1)*100")
for k in ("mean", "median", "high", "low"):
    calc(f"AT.{k}_up", f"({{AT.{k}}}/{{M.close}}-1)*100")
for k in ("low", "median", "high"):
    calc(f"VX.{k}", f"{{AT.{k}}}/{{C.eps_1y}}")
for ek, ef in (("m20", 0.8), ("base", 1.0), ("p10", 1.1)):
    for m_ in (11, 14, 17):
        calc(f"VS.{ek}.{m_}", f"{{C.eps_1y}}*{ef}*{{A.m{m_}}}")
        calc(f"VS.{ek}.{m_}.up", f"({{VS.{ek}.{m_}}}/{{M.close}}-1)*100")
calc("PV.AVGO.g28", "({C.eps_1y}/{C.eps_0y}-1)*100")

# 公告中 AI 收入以十亿美元计、保留一位小数，折成亿美元均为整数，统一按整数显示
for fid in [f"H.fy26q{i}.{t}" for i in range(1, 5) for t in ("ai", "ai_g")] + ["G.ai", "R.ai", "P.ai", "P.ai_guide"]:
    facts[fid]["decimals"] = 0

# 恒等式与双源核对
fcf_stated = grab("q4", rf"Free cash flow \$ ({N})")[0] / 100
yq = yf.Ticker("AVGO")
yi, ycf = yq.quarterly_income_stmt, yq.quarterly_cashflow
yi.columns = ycf.columns = [f"{c:%Y-%m}" for c in yi.columns]
yc = "2026-07"  # 雅虎季度报表最新一列 = 2026 财年第三季度（截至 8 月 2 日）
CHECKS = [
    {"desc": "半导体 + 软件 = 总收入", "lhs": "{R.semi}+{R.soft}", "rhs": "{R.rev}", "tol": 0.02, "source": "业绩公告"},
    {"desc": "计算的本季自由现金流 = 公告列示的自由现金流", "lhs": "{CF.q4.fcf}", "rhs": str(fcf_stated), "tol": 0.02, "source": "业绩公告"},
    {"desc": "公告文字中的本季收入 = 表格收入", "lhs": "{H.fy26q4.rev}", "rhs": "{R.rev}", "tol_pct": 0.3, "source": "业绩公告文字与表格"},
    {"desc": "上季 AI 收入：上季公告 = 本季公告引用", "lhs": "{H.fy26q3.ai}", "rhs": "{P.ai}", "tol": 0.01, "source": "两份业绩公告"},
    {"desc": "本季收入同比增速：公告值 = 按表格计算", "lhs": "{R.rev_g}", "rhs": "({R.rev}/{R.rev_p}-1)*100", "tol": 0.6, "source": "业绩公告"},
    {"desc": "下季收入指引同比增速：公告值 = 按上年同季实际计算", "lhs": "{G.rev_g}", "rhs": "({G.rev}/{H.fy26q1.rev}-1)*100", "tol": 1.0, "source": "业绩公告"},
    {"desc": "双源：上季收入（公告 vs 雅虎季度利润表）", "lhs": "{R.rev_q3}", "rhs": str(yi.loc["Operating Revenue", yc] / 1e8), "tol_pct": 0.1, "source": Y},
    {"desc": "双源：上季经营现金流（公告 vs 雅虎）", "lhs": "{CF.q3.ocf}", "rhs": str(ycf.loc["Operating Cash Flow", yc] / 1e8), "tol_pct": 0.1, "source": Y},
    {"desc": "双源：上季自由现金流（公告 vs 雅虎）", "lhs": "{CF.q3.fcf}", "rhs": str(ycf.loc["Free Cash Flow", yc] / 1e8), "tol_pct": 0.1, "source": Y},
]

(HERE / "facts.json").write_text(json.dumps({"asof": ASOF, "fetched_at": NOW, "facts": facts,
                                            "checks": CHECKS, "coverage": {"雅虎机构评级变动表": {"last": AR[-1]["date"], "max_gap_days": 14}}},
                                           ensure_ascii=False, indent=1))
print(f"[build] {len(facts)} 条事实")
for k, v in facts.items():
    print(f"  {k:22s} {v['value']:>12,.2f} {v['unit']:9s} {v['label']}")
