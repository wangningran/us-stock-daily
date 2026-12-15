# ETH Delta-Neutral Carry: Backtest Report

**Period:** 2024-11-25 → 2026-11-30 (24 months, daily) · **Code:** this folder (`python run.py`) · **Full tables:** [`out/summary.md`](out/summary.md)

## 1. Summary

A long stETH / short ETH-perp carry trade on Hyperliquid, at 3x leverage with a 25% stablecoin buffer and four exit/re-entry rules, returned **5.80% a year after fees** with a **maximum drawdown of −0.35%**.

- It beat the primary benchmark, Aave v3 USDC (4.30%), by 1.5 points a year.
- It matched the secondary benchmark, sUSDe held at its real market price (5.83%), with a much smaller drawdown (−0.35% vs −2.25%).
- There were no liquidations. The lowest margin ratio was 16%.

**Where the short sits matters more than anything else.** Hyperliquid funding averaged 8.5% a year against 4.2% on Binance. On Binance alone the same strategy earned 3.2%, below Aave.

**Why build it yourself instead of buying sUSDe:** the return is the same. What you get is control: explicit exit rules, no 7-day unstaking cooldown, and visibility into every position. The cost is running it.

## 2. Strategy

| Component | Setting |
| --- | --- |
| Yield leg | Long stETH (Lido staking yield, ~2.2–3.1% over the period) |
| Hedge leg | Short ETH perpetual on **Hyperliquid**, sized 1:1 to the stETH quantity |
| Leverage | **3x** on the short: margin = 1/3 of notional (liquidation ≈ +30% ETH move) |
| Buffer | **25%** of capital in stablecoins, to top up margin without selling stETH |
| Capital split | stETH 56.25% · perp margin 18.75% · buffer 25% |
| Rebalancing | When ETH moves **±15%** from the last rebalance: re-hedge to the stETH quantity; top margin back up to 1/3 of notional from the buffer (ETH up) or return the excess to the buffer (ETH down) |
| Costs | 10bps per leg per side (fees + slippage), so 40bps for a full round trip |

**Exit and re-entry rules** (both legs are always closed together; closing only the short would leave a naked long ETH position):

| # | Rule | Trigger |
| --- | --- | --- |
| 1 | Underperforming the benchmark | 7-day average net carry (capital-adjusted, after fees) below Aave USDC for 7 days in a row |
| 2 | Funding stop | 3-day average funding below −5% annualized → exit immediately |
| 3 | stETH depeg | Discount > 0.5%: no new entries. Discount > 1%: exit through the Lido withdrawal queue instead of selling at a discount; the short stays on as a hedge until the ETH arrives |
| 4 | Re-entry | Net carry above Aave + 1% for 3 days in a row |

**Not in the backtest:**

- **PT (Pendle principal tokens):** switch from floating stETH yield to PT only when the PT implied rate beats the floating rate by more than 30bps. Today the spread is about 20bps, so we keep the floating yield.
- **Capital efficiency:** large players such as Ethena post spot collateral directly as margin through off-exchange custody, which gets capital efficiency close to 1x. Retail traders and small funds usually cannot, so this backtest uses the conservative structure: separate margin plus a buffer.

## 3. Data and method

| Data | Source |
| --- | --- |
| ETH price (daily close and high) | Hyperliquid ETH perp candles |
| Hyperliquid funding (hourly) | Hyperliquid API |
| Binance funding (8-hourly, comparison only) | data.binance.vision archives |
| stETH APY, Aave v3 USDC APY | DefiLlama yields |
| stETH/ETH ratio, sUSDe price | DefiLlama coin prices |

- Funding is summed per day and multiplied by 365 to annualize, so both venues are on the same basis.
- **No look-ahead:** each day, the positions held overnight are settled first using that day's data; only then are signals computed and trades placed, at that day's close.
- Liquidation is checked against each day's ETH high.
- Capital sits in Aave USDC while the strategy is flat.
- Results are for $1M starting capital; all figures are after costs.

## 4. Results

![Equity curves](out/equity.png)

| Scenario | Ann. return | Max drawdown | Sharpe vs Aave | Time in market |
| --- | --- | --- | --- | --- |
| **Hyperliquid, with exit rules (chosen)** | **5.80%** | −0.35% | 1.48 | 72% |
| Hyperliquid, always hold | 5.40% | −0.30% | 1.38 | 100% |
| 50/50 split, with exit rules | 4.47% | −0.36% | 0.20 | 51% |
| 50/50 split, always hold | 4.31% | −0.28% | 0.02 | 100% |
| Binance, with exit rules | 3.23% | −0.35% | −1.55 | 27% |
| Binance, always hold | 3.23% | −0.26% | −1.41 | 100% |
| *Aave v3 USDC* | *4.30%* | | | |
| *sUSDe (real price)* | *5.83%* | *−2.25%* | | |

**Where the chosen strategy's return came from** (share of starting capital, over two years):

| Funding | Staking | Aave while flat | Fees | Price & basis | **Total** |
| --- | --- | --- | --- | --- | --- |
| +9.55% | +2.34% | +2.35% | −2.42% | +0.20% | **+12.03%** |

Price and basis net to almost zero, which confirms that the hedge worked.

## 5. Findings

**1. Venue choice drives returns.** Hyperliquid funding was higher on average (8.47% vs 4.19%) and had fewer negative days (15% vs 18%). The two venues' daily funding is only 0.67 correlated, so they are not interchangeable. The 4.3-point gap is compensation for taking on single-venue counterparty risk on Hyperliquid (see Risks).

**2. The exit rules add value on Hyperliquid, mainly through the funding stop.** With the rules the strategy earned 0.4 points a year more than holding throughout. Of the 11 exits, 6 came from rule 1 and 5 from rule 2. The largest funding stop was 2026-04-16, when 3-day average funding hit −12.1%. On a 50/50 split the rules barely help, because averaging the two venues smooths funding and the stop rarely fires.

**3. The depeg rule never triggered.** The largest stETH discount in the period was 0.63% (April 2026), below the 1% exit line. The rule is insurance for a June-2022-style event and did not cost anything here.

**4. 3x is the right leverage.** 3x had no liquidations. 5x showed higher headline returns but 2–3 liquidations and drawdowns of −1.2% to −1.4%, which defeats the purpose of a market-neutral strategy.

**5. A 25% buffer trades a little return for fewer forced stETH sales.** ETH rallied about 70% in both 2025Q3 and 2026Q3. With a 15% buffer, the strategy would have had to sell $586k of stETH to fund margin; with 25% this fell to $347k. The cost is 0.6 points a year (6.39% → 5.80%), because less capital is working in stETH.

**6. A ±15% rebalance threshold is the best choice.**

| Threshold | Ann. return | Rebalances | Forced stETH sales | Lowest margin ratio |
| --- | --- | --- | --- | --- |
| ±10% | 5.72% | 35 | $405k | 22.2% |
| **±15%** | **5.80%** | **19** | **$347k** | 16.2% |
| ±20% | 5.76% | 8 | $406k | 11.8% |

±10% rebalances too often. ±20% lets margin run down before each top-up, which needs bigger top-ups and brings the position closer to liquidation.

**7. Market backdrop.** The period covered sharp moves in both directions (ETH −46% in 2025Q1, +72% in 2025Q3, −38% in 2026Q4) and a wide range of funding (Hyperliquid quarterly averages from 3.6% to 32%). That is a reasonable stress test for a two-year window.

## 6. Risks

- **Venue concentration:** the whole short sits on Hyperliquid. An exchange failure, oracle problem or forced deleveraging there would break the hedge. Ethena spreads its shorts across several venues for this reason.
- **Funding regime:** returns depend on funding staying positive. Funding averaged only 3.6–4.2% a year on Hyperliquid in 2026Q1–Q2, close to Aave.
- **stETH liquidity:** the depeg rule assumes the Lido withdrawal queue clears in about 5 days. In a large stress event it can take longer.
- **Smart contract risk:** Lido and, while flat, Aave.

## 7. Limitations

- The sample is 24 months, a single market cycle.
- Gas, withdrawal fees and transfer time between venues are not modeled.
- The data ends on 2026-11-30, because Binance funding (used only for the venue comparison) is available from monthly archives only.
- The sUSDe price has a one-day drop on 2026-02-02 (−2.1%, recovered the next day), most likely a bad quote in the data. It accounts for sUSDe's −2.25% drawdown but does not change its total return.
- Fees are a flat 10bps per leg; actual costs depend on account tier and trade size.

## 8. Final parameters

Short on Hyperliquid · 3x leverage · 25% buffer · rebalance at ±15% · exit rules 1–3 and re-entry rule 4 as above · 10bps per leg. These are the defaults in [`config.py`](config.py).
