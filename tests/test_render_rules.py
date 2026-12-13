"""R1 渲染规则的回归测试：应拦截的必须拦截，正常写法不得误报。用法：python tests/test_render_rules.py"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import selfcheck as SC  # noqa: E402

BAD = ["纳斯达克 100 收涨 +1.28%", "道琼斯收跌 -0.31%", "已先涨 +3.04%", "公用事业 +0.00%", "下调 -5%", "高 +132%"]
OK = ["标普 500 盘中最低 -1.37%", "盘中最高 +0.8%", "5 日平均涨跌 +0.19%", "纳斯达克 100 收涨 1.28%", "涨跌幅 -2.9%"]
fail = 0
for t in BAD:
    if not SC.render_issues(t):
        print("✗ 漏报：", t); fail += 1
for t in OK:
    if SC.render_issues(t):
        print("✗ 误报：", t); fail += 1
print("全部通过" if not fail else f"{fail} 项失败")
sys.exit(1 if fail else 0)
