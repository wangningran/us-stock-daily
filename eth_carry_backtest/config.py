"""Strategy parameters. All ratios are decimals (0.15 = 15%); yields are annualized decimals."""
from dataclasses import dataclass, replace


@dataclass(frozen=True)
class Config:
    # ---------- 1. Capital structure ----------
    leverage: float = 3.0            # short leverage: margin = notional / 3
    buffer_pct: float = 0.25         # stablecoin buffer as a share of total capital
    initial_capital: float = 1_000_000.0
    rebalance_move: float = 0.15     # adjust margin when ETH moves >15% from the last rebalance price
    resize_on_rebalance: bool = False  # True: restore the full structure to target weights (trades stETH)
    maintenance_margin: float = 0.005  # maintenance margin ratio, checked against the daily high

    # ---------- 3. Venue split ----------
    w_binance: float = 0.0           # Binance weight; Hyperliquid = 1 - w_binance (default: Hyperliquid only)

    # ---------- 4. Exit / re-entry rules ----------
    apply_rules: bool = True         # False = always hold (control case)
    fee_per_leg: float = 0.0010      # 10bps per leg per side (fees + slippage)
    expected_hold_days: int = 180    # the signal amortizes one round trip over this many days
    carry_window: int = 7            # net carry uses a 7-day average
    exit_persist_days: int = 7       # rule 1: below benchmark for 7 days
    funding_stop_window: int = 3     # rule 2: 3-day average funding
    funding_stop_ann: float = -0.05  # rule 2: below -5% annualized
    depeg_no_add: float = 0.005      # rule 3: discount > 0.5% -> no new entries
    depeg_exit: float = 0.01         # rule 3: discount > 1% -> exit via the Lido withdrawal queue
    withdraw_queue_days: int = 5     # Lido queue wait (the short stays open as a hedge meanwhile)
    reentry_spread: float = 0.01     # rule 4: net carry > benchmark + 1%
    reentry_persist_days: int = 3    # rule 4: for 3 days

    # ---------- Idle cash ----------
    idle_earns_benchmark: bool = True    # when flat, capital sits in Aave USDC
    buffer_earns_benchmark: bool = False  # whether the buffer also earns Aave while in position

    # ---------- Report only (not used in the backtest) ----------
    pt_switch_spread_bps: float = 30.0   # switch to PT only if its implied rate beats floating by >30bps

    @property
    def notional_frac(self) -> float:
        """stETH notional / total capital = (1 - buffer) / (1 + 1/leverage). 3x + 25% ≈ 0.5625"""
        return (1 - self.buffer_pct) / (1 + 1 / self.leverage)

    @property
    def round_trip_cost(self) -> float:
        """Open + close both legs, as a share of notional (4 × 10bps = 40bps)."""
        return 4 * self.fee_per_leg

    def with_(self, **kw) -> "Config":
        return replace(self, **kw)
