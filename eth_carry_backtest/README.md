# ETH delta-neutral carry backtest

Long stETH + short ETH perp on Hyperliquid. 3x short leverage with a 25% stablecoin buffer, three exit rules and one re-entry rule. Backtests the last 24 months on daily data.

## Run

```bash
pip install -r requirements.txt
python run.py              # first run fetches data and caches it in data/; later runs read the cache
python run.py --refresh    # re-fetch data
python run.py --synthetic  # synthetic data, only to check that the code runs
```

Results go to `out/`: `summary.md` (tables for the report), `summary.csv`, `equity.png`, and `daily_*.csv` / `trades_*.csv` per scenario.

## Files

| File | Contents |
| --- | --- |
| `config.py` | All parameters (leverage, buffer, fees, rule thresholds) |
| `data.py` | Data fetching + cache; `synthetic()` builds test data |
| `engine.py` | Daily replay: settle → signals → decide → book-keeping |
| `report.py` | Metrics and tables |
| `run.py` | Runs every scenario and writes the report |

## Data sources (all free)

| Data | Source |
| --- | --- |
| ETH daily candles (close + high) | Binance `fapi/v1/klines`, ETHUSDT perp |
| Binance funding (every 8h) | Binance `fapi/v1/fundingRate`; falls back to data.binance.vision if geo-blocked |
| Hyperliquid funding (hourly) | `api.hyperliquid.xyz/info`, `fundingHistory` |
| stETH APY, Aave v3 USDC, sUSDe | DefiLlama yields (pools found by project name, with fallback IDs) |
| stETH/ETH | DefiLlama coins: stETH USD price ÷ ETH USD price |

Funding from both venues is summed per day, then × 365 to annualize.

## Backtest assumptions

- **Capital**: stETH notional N, margin N/3, buffer = 25% of total capital, so N ≈ 56.25% of capital.
- **Venue**: the short sits on Hyperliquid by default (`w_binance = 0`). Binance-only and 50/50 runs are kept in the main table for comparison.
- **Rebalancing**: when ETH moves more than 15% from the last rebalance price, re-hedge to the stETH quantity (Lido rebases add stETH daily) and reset margin to 1/3 of notional. If ETH rose, top up from the buffer; if it fell, move the excess back to the buffer. If the buffer runs out, sell some stETH and cut the short by the same amount ("forced stETH sales").
- **Liquidation check**: against the daily ETH high, 0.5% maintenance margin.
- **Fees**: 10bps per leg per side, so 40bps for a full round trip.
- **"After fees" in the signal**: one round trip amortized over 180 days (`expected_hold_days`).
- **Rule 1**: if the 7-day average capital-adjusted net carry stays below the 7-day average Aave rate for 7 days, close both legs.
- **Rule 2**: if 3-day average weighted funding is below −5% annualized, close both legs immediately.
- **Rule 3**: no entry while the stETH discount exceeds 0.5%. Above 1%, put the stETH into the Lido withdrawal queue (1:1 to ETH, 5-day wait, no yield meanwhile) and keep the short open as a hedge; once the ETH arrives, sell it and close the short.
- **Rule 4**: re-enter when the 7-day average net carry is above Aave + 1% for 3 days.
- **While flat**: capital sits in Aave USDC (`idle_earns_benchmark`). The buffer earns nothing while in position by default.
- **No look-ahead**: on day i, settle the overnight position with day i's data first, then decide using data up to day i and trade at day i's close.

## Known simplifications

- Both venues use the Binance price; the cross-venue price spread is ignored.
- Margin is modeled as one pool (in split runs both venues scale together, so the result is the same).
- No gas, withdrawal fees or transfer time between venues.
- The sUSDe benchmark compounds DefiLlama's published APY, not the secondary-market price.
- With margin-only rebalancing (no stETH trades), a large ETH drop leaves much of the capital sitting in the buffer and lowers capital efficiency. Compare it with the "resize to target on rebalance" row in the sensitivity table.
