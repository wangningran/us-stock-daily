"""口径检验的反向测试：在博通点评的真实事实库上逐一植入错误，确认对应规则能拦下。

用法：python tests/test_basis.py
"""
import copy
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import basis  # noqa: E402

D = ROOT / "research" / "avgo-fy26q4-review"
NAR = json.loads((D / "narrative.json").read_text())
FD = json.loads((D / "facts.json").read_text())


def rules(nar=NAR, fd=FD):
    return sorted({x["rule"] for x in basis.run(nar, fd)[0]})


def para(text):
    n = copy.deepcopy(NAR)
    n["sections"][0]["blocks"].append({"p": text})
    return n


def table(head, rows, note=""):
    n = copy.deepcopy(NAR)
    n["sections"][0]["blocks"] += [{"table": {"head": head, "rows": rows}}] + ([{"note": note}] if note else [])
    return n


def mut(fn):
    fd = copy.deepcopy(FD)
    fn(fd)
    return fd


CASES = [
    ("基线：现稿无口径问题", rules(), []),
    ("R7 输入更新、派生数字未同步", rules(fd=mut(lambda f: f["facts"]["R.ai"].update(value=230))), ["R7"]),
    ("R8 声明环比、实为同比", rules(fd=mut(lambda f: f["facts"]["X.gm_chg"]["calc"].update(align="qoq"))), ["R8"]),
    ("R8 跨期未声明", rules(fd=mut(lambda f: f["facts"]["X.ai_qoq"]["calc"].pop("align"))), ["R8"]),
    ("R9 环比数字写成同比", rules(para("本季 AI 收入同比增长 {{X.ai_qoq}}。")), ["R9"]),
    ("R9 混合口径未披露", rules(para("博通 AI 收入相当于云厂商资本开支的 {{HC.ai_share}}。")), ["R9"]),
    ("R9 混合口径已披露", rules(para("博通 AI 收入相当于云厂商资本开支的 {{HC.ai_share}}（统计期错开一个月）。")), []),
    ("R9 财年季度与自然季度同句", rules(para("博通本季收入 {{R.rev}}，微软资本开支 {{HC.MSFT}}。")), ["R9"]),
    ("R10 表头“上季”填了本季数字", rules(table(["指标", "上季", "本季"], [["毛利率", "{{GM.q4}}", "{{GM.q4}}"]])), ["R10"]),
    ("R10 行首期间与数字不符", rules(table(["季度", "AI 收入"], [["2026 财年第一季度", "{{H.fy26q2.ai}}"]])), ["R10"]),
    ("R10 表头写自然季度、填财年数字", rules(table(["公司", "2026 年三季度"], [["博通", "{{H.fy26q3.ai}}"]])), ["R10"]),
    ("R11 分部之和不等于总收入", rules(fd=mut(lambda f: f["facts"]["R.semi"].update(value=270))), ["R11", "R7"]),
    ("R12 占比超过 100", rules(fd=mut(lambda f: f["facts"]["X.ai_share"].update(value=120, calc=None))), ["R12"]),
]

fail = 0
for name, got, want in CASES:
    ok = all(w in got for w in want) and (want or not got)
    fail += not ok
    print(f"{'✓' if ok else '✗'} {name}：拦截 {got or '无'}")
print("全部通过" if not fail else f"{fail} 项未通过")
sys.exit(1 if fail else 0)
