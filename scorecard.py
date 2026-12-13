"""试运行成绩单：汇总每天的首轮校验结果，判断能否从“只生成”切换到“自动发布”。

用法：python scorecard.py            → 输出 data/scorecard.md
通过标准（可调）：连续 10 个交易日首轮数字校验 0 错误、首轮来源核对 0 问题。
"""
import json
from pathlib import Path

ROOT = Path(__file__).parent / "data"
TARGET_DAYS = 10

rows = []
for d in sorted(ROOT.glob("20*-*-*")):
    v = d / "validation.json"
    if not v.exists():
        continue
    x = json.loads(v.read_text())
    fp, fn = x["first_pass"], x["final"]
    rows.append((d.name, len(fp["errors"]), len(fn["errors"]), fn["external"], fn["tokens"], x.get("passes", 1),
                 (d / "issues.md").exists(), x.get("source_first_pass"), x.get("source_final")))

streak = 0
for r in reversed(rows):
    if r[1] == 0 and r[2] == 0 and not r[7] and not r[8]:
        streak += 1
    else:
        break

lines = ["# 试运行成绩单", "",
         f"共 {len(rows)} 个交易日；最近连续首轮 0 错误、0 来源问题 {streak} 天（目标 {TARGET_DAYS} 天）。"
         + ("**已达标，可以讨论切换到自动发布。**" if streak >= TARGET_DAYS else ""), "",
         "| 日期 | 首轮数字错误 | 最终数字错误 | 首轮来源问题 | 最终来源问题 | 待核外部数字（句） | 程序填数（处） | 校验轮数 | 问题记录 |",
         "| --- | --- | --- | --- | --- | --- | --- | --- | --- |"]
for r in reversed(rows):
    sf = lambda v: "—" if v is None else v
    lines.append(f"| {r[0]} | {r[1]} | {r[2]} | {sf(r[7])} | {sf(r[8])} | {r[3]} | {r[4]} | {r[5]} | {'见 issues.md' if r[6] else '—'} |")
(ROOT / "scorecard.md").write_text("\n".join(lines) + "\n")
print("\n".join(lines[:3]))
