# ETH delta-neutral carry backtest (real data)
Period: 2024-11-25 → 2026-11-30, daily. ETH price: Hyperliquid perp. Structure: 3x short, 25% buffer, stETH notional ≈ 56.2% of capital; 10bps per leg per side.

## 1. Main results

| Scenario                                | Ann. return   | Total return   | Ann. vol   |   Sharpe (excess vs Aave) | Max drawdown   | Time in market   |   Entries (count) |   Exits (count) |   Rebalances (count) |   Liquidations (count) |   Forced stETH sales ($) | Funding / capital   | Staking / capital   | Idle yield / capital   | Fees / capital   | Price & basis / capital   | Min margin ratio   |
|:----------------------------------------|:--------------|:---------------|:-----------|--------------------------:|:---------------|:-----------------|------------------:|----------------:|---------------------:|-----------------------:|-------------------------:|:--------------------|:--------------------|:-----------------------|:-----------------|:--------------------------|:-------------------|
| Hyperliquid only | with exit rules      | 5.80%         | 12.03%         | 0.99%      |                      1.48 | -0.35%         | 71.88%           |                11 |              11 |                   19 |                      0 |                  346,911 | 9.55%               | 2.34%               | 2.35%                  | -2.42%           | 0.20%                     | 16.17%             |
| Hyperliquid only | always hold          | 5.40%         | 11.17%         | 0.78%      |                      1.38 | -0.30%         | 100.00%          |                 1 |               0 |                   25 |                      0 |                    7,875 | 8.86%               | 2.43%               | 0.00%                  | -0.00%           | -0.12%                    | 16.51%             |
| Binance only | with exit rules          | 3.23%         | 6.61%          | 0.68%      |                     -1.55 | -0.35%         | 27.45%           |                10 |              10 |                    4 |                      0 |                  150,541 | 2.15%               | 0.90%               | 6.24%                  | -2.30%           | -0.38%                    | 16.58%             |
| Binance only | always hold              | 3.23%         | 6.60%          | 0.74%      |                     -1.41 | -0.26%         | 100.00%          |                 1 |               0 |                   25 |                      0 |                   24,277 | 4.33%               | 2.40%               | 0.00%                  | -0.01%           | -0.12%                    | 15.86%             |
| 50/50 split | with exit rules           | 4.47%         | 9.21%          | 0.84%      |                      0.2  | -0.36%         | 50.82%           |                10 |              10 |                   12 |                      0 |                  234,340 | 5.97%               | 1.70%               | 4.00%                  | -2.26%           | -0.21%                    | 16.61%             |
| 50/50 split | always hold               | 4.31%         | 8.87%          | 0.75%      |                      0.02 | -0.28%         | 100.00%          |                 1 |               0 |                   25 |                      0 |                   16,076 | 6.58%               | 2.41%               | 0.00%                  | -0.01%           | -0.12%                    | 16.19%             |
| Benchmark: Aave v3 USDC                 | 4.30%         | 8.84%          |            |                           |                |                  |                   |                 |                      |                        |                          |                     |                     |                        |                  |                           |                    |
| Secondary benchmark: sUSDe (real price) | 5.83%         | 12.08%         | 2.54%      |                           | -2.25%         |                  |                   |                 |                      |                        |                          |                     |                     |                        |                  |                           |                    |
| sUSDe (published APY, for reference)    | 6.42%         | 13.35%         |            |                           |                |                  |                   |                 |                      |                        |                          |                     |                     |                        |                  |                           |                    |

## 2. Funding: Binance vs Hyperliquid (annualized)

|              | Mean (ann.)   | Median   | Share of negative days   | Min 3d avg   | Max 3d avg   |   Daily correlation (Bin vs HL) |
|:-------------|:--------------|:---------|:-------------------------|:-------------|:-------------|--------------------------------:|
| Binance      | 4.19%         | 4.34%    | 18.21%                   | -9.14%       | 30.23%       |                            0.67 |
| Hyperliquid  | 8.47%         | 8.98%    | 15.22%                   | -18.80%      | 80.45%       |                            0.67 |
| HL − Binance | 4.28%         | 3.75%    | 21.88%                   | -14.07%      | 53.08%       |                            0.67 |

## 3. Quarterly market regimes

|        |   ETH quarter-end price ($) | ETH quarterly change   | Binance funding (ann.)   | HL funding (ann.)   | stETH APY   | Aave USDC   | sUSDe   | Max stETH discount   |
|:-------|----------------------------:|:-----------------------|:-------------------------|:--------------------|:------------|:------------|:--------|:---------------------|
| 2024Q4 |                       3,337 | -2.37%                 | 14.97%                   | 32.17%              | 2.92%       | 12.15%      | 21.25%  | 0.37%                |
| 2025Q1 |                       1,821 | -45.85%                | 5.09%                    | 6.62%               | 3.06%       | 5.17%       | 9.34%   | 0.41%                |
| 2025Q2 |                       2,485 | 30.50%                 | 4.31%                    | 5.59%               | 2.87%       | 3.43%       | 5.18%   | 0.32%                |
| 2025Q3 |                       4,144 | 72.39%                 | 6.03%                    | 13.78%              | 2.69%       | 4.19%       | 7.02%   | 0.39%                |
| 2025Q4 |                       2,972 | -31.62%                | 4.28%                    | 8.07%               | 2.65%       | 3.72%       | 4.60%   | 0.18%                |
| 2026Q1 |                       2,104 | -29.93%                | 0.04%                    | 4.21%               | 2.47%       | 2.70%       | 4.01%   | 0.15%                |
| 2026Q2 |                       1,571 | -26.52%                | 0.81%                    | 3.55%               | 2.46%       | 3.89%       | 3.95%   | 0.63%                |
| 2026Q3 |                       2,687 | 67.01%                 | 4.89%                    | 9.48%               | 2.22%       | 3.41%       | 4.37%   | 0.49%                |
| 2026Q4 |                       1,665 | -38.49%                | 3.33%                    | 5.78%               | 2.53%       | 3.96%       | 5.03%   | 0.48%                |

## 4. Leverage / buffer sensitivity (Hyperliquid only, with rules)

| Scenario                                        | Ann. return   | Max drawdown   |   Rebalances (count) |   Liquidations (count) |   Forced stETH sales ($) | Min margin ratio   | Notional / capital   |
|:------------------------------------------------|:--------------|:---------------|---------------------:|-----------------------:|-------------------------:|:-------------------|:---------------------|
| 2x / 10% buffer                                 | 5.89%         | -0.33%         |                   21 |                      0 |                  692,208 | 31.14%             | 60.00%               |
| 2x / 15% buffer                                 | 5.57%         | -0.33%         |                   19 |                      0 |                  502,232 | 30.67%             | 56.67%               |
| 2x / 25% buffer                                 | 4.58%         | -0.31%         |                   15 |                      0 |                  205,980 | 31.20%             | 50.00%               |
| 3x / 10% buffer                                 | 6.26%         | -0.49%         |                   22 |                      0 |                  926,369 | 16.58%             | 67.50%               |
| 3x / 15% buffer                                 | 6.39%         | -0.37%         |                   20 |                      0 |                  586,129 | 16.58%             | 63.75%               |
| 3x / 25% buffer                                 | 5.80%         | -0.35%         |                   19 |                      0 |                  346,911 | 16.17%             | 56.25%               |
| 5x / 10% buffer                                 | 8.64%         | -1.41%         |                   21 |                      3 |                  601,053 | 4.93%              | 75.00%               |
| 5x / 15% buffer                                 | 8.42%         | -1.34%         |                   20 |                      3 |                  459,133 | 4.93%              | 70.83%               |
| 5x / 25% buffer                                 | 7.46%         | -1.18%         |                   18 |                      2 |                  316,562 | 4.93%              | 62.50%               |
| 3x / 25% buffer / resize to target on rebalance | 5.23%         | -0.28%         |                   19 |                      0 |                        0 | 16.17%             | 56.25%               |

## 5. Rebalance threshold sensitivity (Hyperliquid only, 3x, 25% buffer, with rules)

| Scenario          | Ann. return   | Max drawdown   |   Rebalances (count) |   Liquidations (count) |   Forced stETH sales ($) | Min margin ratio   | Fees / capital   |
|:------------------|:--------------|:---------------|---------------------:|-----------------------:|-------------------------:|:-------------------|:-----------------|
| rebalance at ±10% | 5.72%         | -0.33%         |                   35 |                      0 |                  404,572 | 22.19%             | -2.42%           |
| rebalance at ±15% | 5.80%         | -0.35%         |                   19 |                      0 |                  346,911 | 16.17%             | -2.42%           |
| rebalance at ±20% | 5.76%         | -0.35%         |                    8 |                      0 |                  406,490 | 11.75%             | -2.42%           |

## 6. Trade log (Hyperliquid only, with rules)

| date       | action    | reason                                                |   eth_price |   steth_peg |   notional_usd |    cost_usd |
|:-----------|:----------|:------------------------------------------------------|------------:|------------:|---------------:|------------:|
| 2024-11-25 | ENTER     | initial entry                                         |      3417.9 |    0.999077 |         563783 | 1127.57     |
| 2024-12-06 | REBALANCE | ETH +17.1% vs last rebalance                          |      4003.5 |    0.999256 |         661582 |    0.594389 |
| 2024-12-21 | REBALANCE | ETH -16.7% vs last rebalance                          |      3336   |    0.99823  |         551944 |    0.666742 |
| 2024-12-29 | EXIT      | rule 1: net carry 7.59% < benchmark 10.02% for 7 days |      3356.7 |    0.999726 |         555558 | 1110.93     |
| 2025-01-22 | ENTER     | rule 4: net carry 12.04% > benchmark + 1% for 3 days  |      3240.7 |    0.997051 |         577494 | 1154.99     |
| 2025-02-02 | EXIT      | rule 1: net carry 4.61% < benchmark 6.30% for 7 days  |      2870.2 |    0.999795 |         513337 | 1026.32     |
| 2025-02-07 | ENTER     | rule 4: net carry 6.54% > benchmark + 1% for 3 days   |      2621.6 |    0.999037 |         578557 | 1157.11     |
| 2025-03-01 | REBALANCE | ETH -15.4% vs last rebalance                          |      2217.8 |    0.997736 |         490786 |    0.870921 |
| 2025-03-04 | EXIT      | rule 1: net carry 1.73% < benchmark 3.78% for 7 days  |      2170.4 |    1.0005   |         480665 |  960.962    |
| 2025-03-26 | ENTER     | rule 4: net carry 5.30% > benchmark + 1% for 3 days   |      2008.4 |    1.00008  |         580511 | 1161.02     |
| 2025-04-05 | EXIT      | rule 2: 3d avg funding -7.6% < -5%                    |      1805.2 |    0.998782 |         521503 | 1043.24     |
| 2025-05-10 | ENTER     | rule 4: net carry 8.84% > benchmark + 1% for 3 days   |      2585.7 |    0.997443 |         580581 | 1161.16     |
| 2025-06-26 | EXIT      | rule 1: net carry 0.25% < benchmark 3.71% for 7 days  |      2414.3 |    0.999417 |         545134 | 1088.62     |
| 2025-07-06 | ENTER     | rule 4: net carry 5.55% > benchmark + 1% for 3 days   |      2570.3 |    0.999722 |         585866 | 1171.73     |
| 2025-07-11 | REBALANCE | ETH +15.2% vs last rebalance                          |      2960.6 |    0.998758 |         675271 |    0.253882 |
| 2025-07-17 | REBALANCE | ETH +17.6% vs last rebalance                          |      3481.3 |    0.999243 |         784231 |   20.6776   |
| 2025-08-08 | REBALANCE | ETH +15.2% vs last rebalance                          |      4012   |    0.998196 |         792153 |  227.463    |
| 2025-08-13 | REBALANCE | ETH +18.5% vs last rebalance                          |      4753.5 |    0.997044 |         793705 |  290.328    |
| 2025-09-25 | REBALANCE | ETH -18.5% vs last rebalance                          |      3872.4 |    0.998871 |         648622 |    2.03673  |
| 2025-10-02 | REBALANCE | ETH +15.8% vs last rebalance                          |      4483.7 |    0.999016 |         751389 |    0.375196 |
| 2025-10-11 | EXIT      | rule 2: 3d avg funding -6.5% < -5%                    |      3744.5 |    0.999678 |         627797 | 1255.31     |
| 2025-10-26 | ENTER     | rule 4: net carry 5.74% > benchmark + 1% for 3 days   |      4160.4 |    0.999698 |         603280 | 1206.56     |
| 2025-11-04 | REBALANCE | ETH -21.0% vs last rebalance                          |      3285.9 |    0.999436 |         476921 |    0.303907 |
| 2025-11-21 | REBALANCE | ETH -15.9% vs last rebalance                          |      2764.7 |    0.999705 |         401779 |    0.506201 |
| 2025-12-03 | REBALANCE | ETH +15.3% vs last rebalance                          |      3187   |    1.00007  |         463545 |    0.394974 |
| 2026-01-30 | REBALANCE | ETH -15.1% vs last rebalance                          |      2706.3 |    0.999909 |         395192 |    1.56395  |
| 2026-01-31 | EXIT      | rule 1: net carry 3.42% < benchmark 4.10% for 7 days  |      2449.5 |    0.99974  |         357622 |  715.314    |
| 2026-02-16 | ENTER     | rule 4: net carry 3.87% > benchmark + 1% for 3 days   |      1997.5 |    0.999731 |         610188 | 1220.38     |
| 2026-03-08 | EXIT      | rule 2: 3d avg funding -5.2% < -5%                    |      1935.9 |    0.999805 |         592179 | 1183.71     |
| 2026-04-11 | ENTER     | rule 4: net carry 4.84% > benchmark + 1% for 3 days   |      2284   |    1.0003   |         611387 | 1222.77     |
| 2026-04-16 | EXIT      | rule 2: 3d avg funding -12.1% < -5%                   |      2347.4 |    1.00004  |         628401 | 1256.57     |
| 2026-05-09 | ENTER     | rule 4: net carry 5.17% > benchmark + 1% for 3 days   |      2326   |    0.999612 |         612127 | 1224.25     |
| 2026-06-02 | REBALANCE | ETH -20.1% vs last rebalance                          |      1859   |    0.999234 |         490192 |    0.774953 |
| 2026-06-06 | REBALANCE | ETH -15.6% vs last rebalance                          |      1568.8 |    0.99843  |         413794 |    0.12365  |
| 2026-06-26 | EXIT      | rule 2: 3d avg funding -6.5% < -5%                    |      1577.6 |    0.999954 |         416642 |  832.757    |
| 2026-07-07 | ENTER     | rule 4: net carry 6.72% > benchmark + 1% for 3 days   |      1772   |    1.00012  |         614818 | 1229.64     |
| 2026-08-19 | REBALANCE | ETH +27.2% vs last rebalance                          |      2253.5 |    0.999573 |         783811 |    2.02276  |
| 2026-09-18 | REBALANCE | ETH +16.0% vs last rebalance                          |      2613   |    0.999775 |         831429 |  159.872    |
| 2026-11-08 | REBALANCE | ETH -18.6% vs last rebalance                          |      2125.8 |    0.999485 |         678808 |    2.40056  |
| 2026-11-14 | REBALANCE | ETH -16.8% vs last rebalance                          |      1768   |    0.998484 |         564773 |    0.217007 |
| 2026-11-19 | EXIT      | rule 1: net carry 1.85% < benchmark 4.58% for 7 days  |      1756.6 |    1.0005   |         561599 | 1122.73     |

## 7. Latest signals

- Funding (Hyperliquid only), 3d avg: 8.94%; net carry, 7d avg: 4.50%; Aave, 7d avg: 2.97%; stETH discount: 0.06%
- PT rule (not in the backtest): switch to PT only when its implied rate beats the floating yield by more than 30bps; otherwise keep the floating yield.