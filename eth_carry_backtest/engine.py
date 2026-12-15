"""按天回放：long stETH + short ETH 永续，3x 杠杆 + 稳定币缓冲，带退出 / 重新入场规则。

时间约定（避免偷看未来）：
    第 i 天收盘时，先用第 i 天的价格 / funding / 收益结算前一晚持有的仓位，
    再用截至第 i 天（含）的数据算信号、做决策，按第 i 天收盘价成交。

资本账户：
    steth    stETH 数量（以 ETH 计；Lido 每天 rebase 增加）
    short    空单数量（ETH）
    margin   交易所保证金（USD，含已实现的空单盈亏和 funding）
    buffer   稳定币缓冲（USD）
    cash     空仓时的资金（USD，可选放 Aave）
    queue    在 Lido 提款队列里的 ETH 数量（按 1:1 兑回，不再计息）
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from config import Config


def signals(df: pd.DataFrame, cfg: Config) -> pd.DataFrame:
    """所有信号只依赖市场数据，可以提前向量化算好。"""
    s = pd.DataFrame(index=df.index)
    w = cfg.w_binance
    s["funding_ann"] = (w * df["fund_bin"] + (1 - w) * df["fund_hl"]) * 365
    nf = cfg.notional_frac
    fee_drag = cfg.round_trip_cost * 365 / cfg.expected_hold_days
    # 按资本调整：两条腿的收益只作用在 stETH 名义上，名义只占总资本的 nf；手续费摊销也按名义算
    s["net_carry"] = nf * (df["steth_apy"] + s["funding_ann"] - fee_drag)
    if cfg.buffer_earns_benchmark:
        s["net_carry"] += cfg.buffer_pct * df["aave_apy"]
    s["carry_ma"] = s["net_carry"].rolling(cfg.carry_window).mean()
    s["bench_ma"] = df["aave_apy"].rolling(cfg.carry_window).mean()
    s["funding_ma"] = s["funding_ann"].rolling(cfg.funding_stop_window).mean()
    s["discount"] = 1 - df["steth_peg"]

    below = (s["carry_ma"] < s["bench_ma"]).astype(int)
    above = (s["carry_ma"] > s["bench_ma"] + cfg.reentry_spread).astype(int)
    s["days_below"] = _run_length(below)
    s["days_above"] = _run_length(above)

    s["exit_r1"] = s["days_below"] >= cfg.exit_persist_days
    s["exit_r2"] = s["funding_ma"] < cfg.funding_stop_ann
    s["exit_r3"] = s["discount"] > cfg.depeg_exit
    s["no_add"] = s["discount"] > cfg.depeg_no_add
    s["entry_ok"] = ((s["days_above"] >= cfg.reentry_persist_days) & ~s["no_add"]
                     & ~s["exit_r2"] & s["carry_ma"].notna())
    return s


def _run_length(flag: pd.Series) -> pd.Series:
    """连续为 1 的天数。"""
    grp = (flag != flag.shift()).cumsum()
    return flag.groupby(grp).cumsum() * flag


@dataclass
class Book:
    state: str = "OUT"   # OUT / IN / EXITING
    steth: float = 0.0
    short: float = 0.0
    margin: float = 0.0
    buffer: float = 0.0
    cash: float = 0.0
    queue: float = 0.0
    release_i: int = -1
    p_ref: float = 0.0
    events: list = field(default_factory=list)


def run(df: pd.DataFrame, cfg: Config, warmup: int | None = None) -> tuple[pd.DataFrame, pd.DataFrame]:
    sig = signals(df, cfg)
    warmup = warmup if warmup is not None else max(cfg.carry_window, cfg.funding_stop_window) + cfg.reentry_persist_days
    P = df["eth_close"].to_numpy()
    H = df["eth_high"].to_numpy()
    peg = df["steth_peg"].to_numpy()
    f_day = (cfg.w_binance * df["fund_bin"] + (1 - cfg.w_binance) * df["fund_hl"]).to_numpy()
    st_apy = df["steth_apy"].to_numpy()
    aave = df["aave_apy"].to_numpy()
    fee, L, nf = cfg.fee_per_leg, cfg.leverage, cfg.notional_frac

    b = Book(cash=cfg.initial_capital)
    rows, trades = [], []

    def log(i, kind, reason, notional, cost):
        trades.append(dict(date=df.index[i], action=kind, reason=reason, eth_price=P[i],
                           steth_peg=peg[i], notional_usd=notional, cost_usd=cost))

    def enter(i, reason):
        E = b.cash
        N = E * nf
        cost = 2 * fee * N
        b.steth = N / (P[i] * peg[i])
        b.short = b.steth                      # stETH 1:1 兑 ETH，按数量对冲
        b.margin = N / L
        b.buffer = E - N - b.margin - cost
        b.cash, b.p_ref, b.state = 0.0, P[i], "IN"
        log(i, "ENTER", reason, N, cost)
        return cost

    def close_all(i, reason, steth_px):
        proceeds = b.steth * steth_px
        cost = fee * proceeds + fee * b.short * P[i]
        b.cash = proceeds + b.margin + b.buffer - cost
        log(i, "EXIT", reason, proceeds, cost)
        b.steth = b.short = b.margin = b.buffer = b.queue = 0.0
        b.state = "OUT"
        return cost

    def rebalance(i):
        cost, forced = 0.0, 0.0
        px = P[i] * peg[i]
        if cfg.resize_on_rebalance:
            E = b.steth * px + b.margin + b.buffer
            q = E * nf / px
            cost = fee * abs(q - b.steth) * px + fee * abs(q - b.short) * P[i]
            b.steth = b.short = q
            b.margin = q * P[i] / L
            b.buffer = E - q * px - b.margin - cost
        else:
            dq = b.steth - b.short                 # stETH rebase 后补齐对冲
            cost = fee * abs(dq) * P[i]
            b.short = b.steth
            b.margin -= cost
            need = b.short * P[i] / L - b.margin
            if need <= b.buffer:                   # 涨了：从缓冲补；跌了（need<0）：多出来的收回缓冲
                b.buffer -= need
                b.margin += need
            else:                                  # 缓冲不够：被迫卖一部分 stETH 并同步减空单
                x = (b.short * P[i] / L - b.margin - b.buffer) / (px * (1 - fee) + P[i] / L - fee * P[i])
                x = min(max(x, 0.0), b.steth)
                c2 = fee * x * px + fee * x * P[i]
                pool = b.margin + b.buffer + x * px - c2   # 保证金 + 缓冲 + 卖 stETH 到手的钱
                b.steth -= x
                b.short -= x
                b.margin = b.short * P[i] / L
                b.buffer = pool - b.margin                 # 解出来的 x 让这里 ≈ 0
                forced = x * px
                cost += c2
            log(i, "REBALANCE", f"ETH {P[i] / b.p_ref - 1:+.1%} vs 上次", b.short * P[i], cost)
        b.p_ref = P[i]
        return cost, forced

    cum = dict(funding=0.0, staking=0.0, fees=0.0, idle=0.0)
    n_liq, forced_total = 0, 0.0
    for i in range(len(df)):
        fund_usd = stake_usd = idle_usd = fee_usd = 0.0
        liq = False
        # ---------- 1. 结算昨晚的仓位 ----------
        if i > 0 and b.state in ("IN", "EXITING"):
            p0 = P[i - 1]
            # 日内最高价检查爆仓（假设 funding 在当天结束才到账，偏保守）
            worst = b.margin - b.short * (H[i] - p0)
            if b.short > 0 and worst < cfg.maintenance_margin * b.short * H[i]:
                liq = True
            fund_usd = b.short * 0.5 * (p0 + P[i]) * f_day[i]
            b.margin += -b.short * (P[i] - p0) + fund_usd
            if b.state == "IN":
                grow = b.steth * st_apy[i] / 365
                b.steth += grow
                stake_usd = grow * P[i] * peg[i]
            if cfg.buffer_earns_benchmark:
                idle_usd = b.buffer * aave[i] / 365
                b.buffer += idle_usd
        elif i > 0 and b.state == "OUT" and cfg.idle_earns_benchmark:
            idle_usd = b.cash * aave[i] / 365
            b.cash += idle_usd

        # ---------- 2. 决策 ----------
        action = ""
        if liq:
            # 空单在最高价被强平：保证金剩余归零（交易所罚金按全部亏掉算），stETH 立刻市价卖掉
            b.margin = 0.0
            b.short = 0.0
            px = P[i] * peg[i]
            if b.state == "EXITING":               # 队列里的 ETH 按平价算
                b.steth, b.queue, px = b.queue, 0.0, P[i]
            fee_usd += close_all(i, "空单被强平", px)
            n_liq += 1
            action = "LIQUIDATED"
        elif b.state == "IN":
            if cfg.apply_rules and sig["exit_r3"].iat[i]:
                b.queue, b.steth = b.steth, 0.0       # stETH 进 Lido 队列，按 1:1 兑回 ETH，空单继续挂着
                b.release_i = i + cfg.withdraw_queue_days
                b.state = "EXITING"
                log(i, "QUEUE", f"stETH 折价 {sig['discount'].iat[i]:.2%} > {cfg.depeg_exit:.0%}，进 Lido 提款队列",
                    b.queue * P[i], 0.0)
                action = "QUEUE"
            elif cfg.apply_rules and sig["exit_r2"].iat[i]:
                fee_usd += close_all(i, f"规则2 funding 3日均 {sig['funding_ma'].iat[i]:.1%} < {cfg.funding_stop_ann:.0%}",
                                     P[i] * peg[i])
                action = "EXIT"
            elif cfg.apply_rules and sig["exit_r1"].iat[i]:
                fee_usd += close_all(i, f"规则1 净carry {sig['carry_ma'].iat[i]:.2%} 连续{cfg.exit_persist_days}天 < 基准 {sig['bench_ma'].iat[i]:.2%}",
                                     P[i] * peg[i])
                action = "EXIT"
            elif abs(P[i] / b.p_ref - 1) >= cfg.rebalance_move:
                c, forced = rebalance(i)
                fee_usd += c
                forced_total += forced
                action = "REBALANCE"
        elif b.state == "EXITING" and i >= b.release_i:
            b.steth, b.queue = b.queue, 0.0
            fee_usd += close_all(i, "Lido 提款到账，卖 ETH + 平空单", P[i])  # 拿到的是 ETH，按 ETH 价卖
            action = "EXIT"
        elif b.state == "OUT" and i >= warmup:
            if (not cfg.apply_rules) or sig["entry_ok"].iat[i]:
                reason = "开始" if not trades else f"规则4 净carry {sig['carry_ma'].iat[i]:.2%} > 基准+1% 连续{cfg.reentry_persist_days}天"
                if not cfg.apply_rules:
                    reason = "一直持有（对照组）"
                fee_usd += enter(i, reason)
                action = "ENTER"

        # ---------- 3. 记账 ----------
        steth_val = b.steth * P[i] * peg[i] + b.queue * P[i]
        equity = steth_val + b.margin + b.buffer + b.cash
        cum["funding"] += fund_usd
        cum["staking"] += stake_usd
        cum["fees"] += fee_usd
        cum["idle"] += idle_usd
        short_notional = b.short * P[i]
        rows.append(dict(
            date=df.index[i], state=b.state, action=action, equity=equity,
            steth_value=steth_val, margin=b.margin, buffer=b.buffer, cash=b.cash,
            short_notional=short_notional,
            margin_ratio=b.margin / short_notional if short_notional else np.nan,
            net_delta_usd=(b.steth + b.queue) * P[i] - short_notional,
            funding_usd=fund_usd, staking_usd=stake_usd, idle_usd=idle_usd, fees_usd=fee_usd,
            cum_funding=cum["funding"], cum_staking=cum["staking"], cum_fees=cum["fees"], cum_idle=cum["idle"],
        ))

    out = pd.DataFrame(rows).set_index("date").join(sig)
    out.attrs.update(liquidations=n_liq, forced_sales_usd=forced_total)
    return out, pd.DataFrame(trades)
