"""ETH 中性 carry 回测：long stETH + short ETH 永续（3x，15% 缓冲）。

用法：
    python run.py                 # 拉过去 24 个月真实数据（第一次会缓存到 data/）
    python run.py --refresh       # 重新拉数据
    python run.py --synthetic     # 用合成数据跑一遍，检查代码（结果没有意义）
    python run.py --days 365      # 改回测长度

输出在 out/：summary.md（主报告表格）、summary.csv、trades_*.csv、daily_*.csv、equity.png
"""
from __future__ import annotations

import argparse
from pathlib import Path

import pandas as pd

import data
import engine
import report
from config import Config

HERE = Path(__file__).parent

VENUES = {"只放 Binance": 1.0, "只放 Hyperliquid": 0.0, "各一半": 0.5}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--days", type=int, default=730)
    ap.add_argument("--refresh", action="store_true")
    ap.add_argument("--synthetic", action="store_true")
    ap.add_argument("--out", default=str(HERE / "out"))
    a = ap.parse_args()

    df = data.synthetic(a.days + 30) if a.synthetic else data.load_all(a.days, HERE / "data", a.refresh)
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)

    base = Config()
    warm = base.carry_window + base.reentry_persist_days
    start = df.index[warm]  # 所有场景、基准都从同一天开始算

    # ---------- 主表：3 种场所 × 有规则 / 一直持有 ----------
    rows, curves = [], {}
    for vname, w in VENUES.items():
        for rules in (True, False):
            cfg = base.with_(w_binance=w, apply_rules=rules)
            name = f"{vname} | {'带退出规则' if rules else '一直持有'}"
            daily, trades = engine.run(df, cfg, warmup=warm)
            rows.append(report.metrics(name, daily, df, cfg, start))
            curves[name] = daily["equity"].loc[start:]
            tag = f"{'bin' if w == 1 else 'hl' if w == 0 else 'split'}_{'rules' if rules else 'hold'}"
            daily.to_csv(out / f"daily_{tag}.csv")
            if len(trades):
                trades.to_csv(out / f"trades_{tag}.csv", index=False)

    rows.append(report.benchmark_row("基准：Aave v3 USDC", df["aave_apy"], start))
    rows.append(report.benchmark_row("辅基准：sUSDe", df["susde_apy"], start))
    summary = pd.DataFrame(rows).set_index("场景")
    summary.to_csv(out / "summary.csv")

    # ---------- 敏感性：杠杆（各一半 + 带规则） ----------
    sens = []
    for lev in (2.0, 3.0, 5.0):
        for buf in (0.10, 0.15, 0.25):
            cfg = base.with_(leverage=lev, buffer_pct=buf)
            daily, _ = engine.run(df, cfg, warmup=warm)
            m = report.metrics(f"{lev:.0f}x / 缓冲 {buf:.0%}", daily, df, cfg, start)
            sens.append({k: m[k] for k in ["场景", "年化收益", "最大回撤", "再平衡次数", "爆仓次数",
                                         "被迫卖stETH($)", "最低保证金率"]}
                        | {"名义/资本": cfg.notional_frac})
    cfg = base.with_(resize_on_rebalance=True)
    daily, _ = engine.run(df, cfg, warmup=warm)
    m = report.metrics("3x / 缓冲 15% / 再平衡时恢复目标比例", daily, df, cfg, start)
    sens.append({k: m[k] for k in ["场景", "年化收益", "最大回撤", "再平衡次数", "爆仓次数",
                                 "被迫卖stETH($)", "最低保证金率"]} | {"名义/资本": cfg.notional_frac})
    sens = pd.DataFrame(sens).set_index("场景")

    fstats = report.funding_stats(df, start)
    qtab = report.quarterly(df, start)

    split_trades = out / "trades_split_rules.csv"
    trades_md = report.to_md(pd.read_csv(split_trades), index=False) if split_trades.exists() else "（无交易）"

    # 今天的状态，用于报告里的 PT 规则那句话
    last = engine.signals(df, base).iloc[-1]
    md = [
        f"# ETH 中性 carry 回测（{'合成数据，仅测试代码' if a.synthetic else '真实数据'}）",
        f"区间：{start.date()} → {df.index[-1].date()}，按天。"
        f"结构：{base.leverage:.0f}x 空单、{base.buffer_pct:.0%} 缓冲，"
        f"stETH 名义 ≈ 资本的 {base.notional_frac:.1%}；每条腿单边 {base.fee_per_leg * 1e4:.0f}bps。",
        "\n## 1. 主结果\n", report.to_md(report.fmt(summary)),
        "\n## 2. Funding：Binance vs Hyperliquid（年化）\n", report.to_md(report.fmt(fstats)),
        "\n## 3. 分季度行情\n", report.to_md(report.fmt(qtab)),
        "\n## 4. 杠杆 / 缓冲敏感性（各一半，带规则）\n", report.to_md(report.fmt(sens)),
        "\n## 5. 交易记录（各一半，带规则）\n", trades_md,
        "\n## 6. 最新信号\n",
        f"- 加权 funding 3 日均：{last['funding_ma']:.2%}；净 carry 7 日均：{last['carry_ma']:.2%}；"
        f"Aave 7 日均：{last['bench_ma']:.2%}；stETH 折价：{last['discount']:.2%}",
        f"- PT 规则（不进回测）：PT 隐含利率高于浮动收益 {base.pt_switch_spread_bps:.0f}bps 以上才切换，否则继续拿浮动收益。",
    ]
    (out / "summary.md").write_text("\n".join(md), encoding="utf-8")
    print("\n".join(md))

    try:
        import warnings
        import matplotlib
        matplotlib.use("Agg")
        warnings.filterwarnings("ignore", message="Glyph .* missing")
        import matplotlib.pyplot as plt
        plt.rcParams["font.sans-serif"] = ["PingFang SC", "Microsoft YaHei", "Noto Sans CJK SC", "SimHei", "DejaVu Sans"]
        plt.rcParams["axes.unicode_minus"] = False
        fig, ax = plt.subplots(figsize=(11, 5.5))
        for n, c in curves.items():
            ax.plot(c.index, c / c.iloc[0], label=n, lw=1.6 if "带退出" in n else 0.9,
                    ls="-" if "带退出" in n else "--")
        for col, n in [("aave_apy", "Aave v3 USDC"), ("susde_apy", "sUSDe")]:
            idx = (1 + df[col].loc[start:] / 365).cumprod()
            ax.plot(idx.index, idx / idx.iloc[0], label=n, color="grey" if col == "aave_apy" else "black", lw=1.2)
        ax.set_ylabel("净值（起点 = 1）")
        ax.legend(fontsize=8, ncol=2)
        ax.grid(alpha=0.3)
        fig.tight_layout()
        fig.savefig(out / "equity.png", dpi=150)
        print(f"\n图：{out / 'equity.png'}")
    except ImportError:
        print("\n（没装 matplotlib，跳过画图）")
    print(f"表格：{out / 'summary.md'}")


if __name__ == "__main__":
    main()
