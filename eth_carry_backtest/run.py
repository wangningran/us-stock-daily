"""ETH delta-neutral carry backtest: long stETH + short ETH perp on Hyperliquid (3x, 25% buffer).

Usage:
    python run.py                 # fetch the last 24 months of real data (cached to data/ on first run)
    python run.py --refresh       # re-fetch data
    python run.py --synthetic     # run on synthetic data to check the code (results are meaningless)
    python run.py --days 365      # change the backtest length

Output in out/: summary.md (report tables), summary.csv, trades_*.csv, daily_*.csv, equity.png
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

VENUES = {"Hyperliquid only": 0.0, "Binance only": 1.0, "50/50 split": 0.5}
SENS_COLS = ["Scenario", "Ann. return", "Max drawdown", "Rebalances (count)", "Liquidations (count)",
             "Forced stETH sales ($)", "Min margin ratio"]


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
    start = df.index[warm]  # every scenario and benchmark starts on the same day

    # ---------- Main table: 3 venue setups × with rules / always hold ----------
    rows, curves = [], {}
    for vname, w in VENUES.items():
        for rules in (True, False):
            cfg = base.with_(w_binance=w, apply_rules=rules)
            name = f"{vname} | {'with exit rules' if rules else 'always hold'}"
            daily, trades = engine.run(df, cfg, warmup=warm)
            rows.append(report.metrics(name, daily, df, cfg, start))
            curves[name] = daily["equity"].loc[start:]
            tag = f"{'bin' if w == 1 else 'hl' if w == 0 else 'split'}_{'rules' if rules else 'hold'}"
            daily.to_csv(out / f"daily_{tag}.csv")
            if len(trades):
                trades.to_csv(out / f"trades_{tag}.csv", index=False)

    rows.append(report.benchmark_row("Benchmark: Aave v3 USDC", df["aave_apy"], start))
    rows.append(report.price_benchmark_row("Secondary benchmark: sUSDe (real price)", df["susde_price"], start))
    rows.append(report.benchmark_row("sUSDe (published APY, for reference)", df["susde_apy"], start))
    summary = pd.DataFrame(rows).set_index("Scenario")
    summary.to_csv(out / "summary.csv")

    # ---------- Sensitivity: leverage × buffer (default venue, with rules) ----------
    sens = []
    variants = [(f"{lev:.0f}x / {buf:.0%} buffer", base.with_(leverage=lev, buffer_pct=buf))
                for lev in (2.0, 3.0, 5.0) for buf in (0.10, 0.15, 0.25)]
    variants.append((f"3x / {base.buffer_pct:.0%} buffer / resize to target on rebalance",
                     base.with_(resize_on_rebalance=True)))
    for label, cfg in variants:
        daily, _ = engine.run(df, cfg, warmup=warm)
        m = report.metrics(label, daily, df, cfg, start)
        sens.append({k: m[k] for k in SENS_COLS} | {"Notional / capital": cfg.notional_frac})
    sens = pd.DataFrame(sens).set_index("Scenario")

    # ---------- Sensitivity: rebalance threshold (default structure) ----------
    thr = []
    for move in (0.10, 0.15, 0.20):
        cfg = base.with_(rebalance_move=move)
        daily, _ = engine.run(df, cfg, warmup=warm)
        m = report.metrics(f"rebalance at ±{move:.0%}", daily, df, cfg, start)
        thr.append({k: m[k] for k in SENS_COLS} | {"Fees / capital": m["Fees / capital"]})
    thr = pd.DataFrame(thr).set_index("Scenario")

    fstats = report.funding_stats(df, start)
    qtab = report.quarterly(df, start)

    venue = next(k for k, v in VENUES.items() if v == base.w_binance)
    tag0 = "bin" if base.w_binance == 1 else "hl" if base.w_binance == 0 else "split"
    split_trades = out / f"trades_{tag0}_rules.csv"
    trades_md = report.to_md(pd.read_csv(split_trades), index=False) if split_trades.exists() else "(no trades)"

    # latest state, for the PT-rule line in the report
    last = engine.signals(df, base).iloc[-1]
    md = [
        f"# ETH delta-neutral carry backtest ({'SYNTHETIC data, code check only' if a.synthetic else 'real data'})",
        f"Period: {start.date()} → {df.index[-1].date()}, daily. "
        f"ETH price: Hyperliquid perp. Structure: {base.leverage:.0f}x short, {base.buffer_pct:.0%} buffer, "
        f"stETH notional ≈ {base.notional_frac:.1%} of capital; {base.fee_per_leg * 1e4:.0f}bps per leg per side.",
        "\n## 1. Main results\n", report.to_md(report.fmt(summary)),
        "\n## 2. Funding: Binance vs Hyperliquid (annualized)\n", report.to_md(report.fmt(fstats)),
        "\n## 3. Quarterly market regimes\n", report.to_md(report.fmt(qtab)),
        f"\n## 4. Leverage / buffer sensitivity ({venue}, with rules)\n", report.to_md(report.fmt(sens)),
        f"\n## 5. Rebalance threshold sensitivity ({venue}, {base.leverage:.0f}x, {base.buffer_pct:.0%} buffer, with rules)\n",
        report.to_md(report.fmt(thr)),
        f"\n## 6. Trade log ({venue}, with rules)\n", trades_md,
        "\n## 7. Latest signals\n",
        f"- Funding ({venue}), 3d avg: {last['funding_ma']:.2%}; net carry, 7d avg: {last['carry_ma']:.2%}; "
        f"Aave, 7d avg: {last['bench_ma']:.2%}; stETH discount: {last['discount']:.2%}",
        f"- PT rule (not in the backtest): switch to PT only when its implied rate beats the floating yield "
        f"by more than {base.pt_switch_spread_bps:.0f}bps; otherwise keep the floating yield.",
    ]
    (out / "summary.md").write_text("\n".join(md), encoding="utf-8")
    print("\n".join(md))

    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
        fig, ax = plt.subplots(figsize=(11, 5.5))
        for n, c in curves.items():
            rules = "with exit rules" in n
            ax.plot(c.index, c / c.iloc[0], label=n, lw=1.6 if rules else 0.9, ls="-" if rules else "--")
        aave = (1 + df["aave_apy"].loc[start:] / 365).cumprod()
        ax.plot(aave.index, aave / aave.iloc[0], label="Aave v3 USDC", color="grey", lw=1.2)
        sp = df["susde_price"].loc[start:]
        ax.plot(sp.index, sp / sp.iloc[0], label="sUSDe (real price)", color="black", lw=1.2)
        ax.set_ylabel("Equity (start = 1)")
        ax.legend(fontsize=8, ncol=2)
        ax.grid(alpha=0.3)
        fig.tight_layout()
        fig.savefig(out / "equity.png", dpi=150)
        print(f"\nChart: {out / 'equity.png'}")
    except ImportError:
        print("\n(matplotlib not installed, skipping chart)")
    print(f"Tables: {out / 'summary.md'}")


if __name__ == "__main__":
    main()
