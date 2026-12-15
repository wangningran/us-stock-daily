"""策略参数。所有比例都用小数（0.15 = 15%），年化收益也用小数。"""
from dataclasses import dataclass, replace


@dataclass(frozen=True)
class Config:
    # ---------- 1. 资本结构 ----------
    leverage: float = 3.0            # 空单杠杆：保证金 = 名义 / 3
    buffer_pct: float = 0.15         # 稳定币缓冲占总资本的比例
    initial_capital: float = 1_000_000.0
    rebalance_move: float = 0.15     # ETH 相对上次再平衡价格涨/跌超过 15% 就调保证金
    resize_on_rebalance: bool = False  # True: 再平衡时把整套结构恢复到目标比例（会买卖 stETH）
    maintenance_margin: float = 0.005  # 维持保证金率，用日内最高价检查是否爆仓

    # ---------- 3. 空单放哪 ----------
    w_binance: float = 0.5           # Binance 权重，Hyperliquid = 1 - w_binance

    # ---------- 4. 退出 / 入场规则 ----------
    apply_rules: bool = True         # False = 一直持有（对照组）
    fee_per_leg: float = 0.0010      # 每条腿单边 10bps（手续费 + 滑点）
    expected_hold_days: int = 180    # 信号里把一次往返手续费摊到这么多天
    carry_window: int = 7            # 净 carry 用 7 日均值
    exit_persist_days: int = 7       # 规则1：低于基准持续 7 天
    funding_stop_window: int = 3     # 规则2：3 日均 funding
    funding_stop_ann: float = -0.05  # 规则2：低于 -5% 年化
    depeg_no_add: float = 0.005      # 规则3：折价 > 0.5% 不加仓/不入场
    depeg_exit: float = 0.01         # 规则3：折价 > 1% 走 Lido 提款队列退出
    withdraw_queue_days: int = 5     # Lido 提款队列等待天数（期间空单继续挂着对冲）
    reentry_spread: float = 0.01     # 规则4：净 carry > 基准 + 1%
    reentry_persist_days: int = 3    # 规则4：持续 3 天

    # ---------- 闲置资金 ----------
    idle_earns_benchmark: bool = True    # 空仓时资金放 Aave USDC
    buffer_earns_benchmark: bool = False  # 持仓时缓冲是否也放 Aave（默认保守：不算）

    # ---------- 报告用（不进回测） ----------
    pt_switch_spread_bps: float = 30.0   # PT 隐含利率高于浮动收益 30bps 以上才切换

    @property
    def notional_frac(self) -> float:
        """stETH 名义占总资本的比例：N / C = (1 - 缓冲) / (1 + 1/杠杆)。3x + 15% ≈ 0.6375"""
        return (1 - self.buffer_pct) / (1 + 1 / self.leverage)

    @property
    def round_trip_cost(self) -> float:
        """开 + 平两条腿，占名义的比例（4 × 10bps = 40bps）"""
        return 4 * self.fee_per_leg

    def with_(self, **kw) -> "Config":
        return replace(self, **kw)
