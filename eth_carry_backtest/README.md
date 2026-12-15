# ETH 中性 carry 回测

Long stETH + short ETH 永续。3x 空单、15% 稳定币缓冲，带 3 条退出规则和 1 条重新入场规则，回测过去 24 个月，按天计算。

## 运行

```bash
pip install -r requirements.txt
python run.py              # 第一次拉数据并缓存到 data/，之后直接读缓存
python run.py --refresh    # 重新拉数据
python run.py --synthetic  # 合成数据，只用来检查代码能不能跑
```

结果在 `out/`：`summary.md`（报告用的表格）、`summary.csv`、`equity.png`、每个场景的 `daily_*.csv` 和 `trades_*.csv`。

## 文件

| 文件 | 内容 |
| --- | --- |
| `config.py` | 所有参数（杠杆、缓冲、手续费、规则阈值），改这里就行 |
| `data.py` | 拉数据 + 缓存；`synthetic()` 生成测试数据 |
| `engine.py` | 按天回放：结算 → 信号 → 决策 → 记账 |
| `report.py` | 指标和表格 |
| `run.py` | 跑全部场景，输出报告 |

## 数据源（全部免费）

| 数据 | 来源 |
| --- | --- |
| ETH 日 K（收盘 + 最高价） | Binance `fapi/v1/klines` ETHUSDT 永续 |
| Binance funding（8h 一次） | Binance `fapi/v1/fundingRate`；被地区限制时自动改用 data.binance.vision |
| Hyperliquid funding（1h 一次） | `api.hyperliquid.xyz/info` `fundingHistory` |
| stETH APY、Aave v3 USDC、sUSDe | DefiLlama yields（自动按项目名找池子，找不到用备用 ID） |
| stETH/ETH | DefiLlama coins：stETH 美元价 ÷ ETH 美元价 |

两家 funding 都先按天加总，再 × 365 换算成年化。

## 回测假设

- **资本**：stETH 名义 N，保证金 N/3，缓冲占总资本 15%，所以 N ≈ 63.75% 资本。
- **再平衡**：ETH 比上次再平衡价格涨/跌 15% 以上：补齐对冲数量（stETH 每天 rebase 会变多），保证金调回名义的 1/3。涨的时候从缓冲补，跌的时候多出来的收回缓冲。缓冲不够就卖一部分 stETH，同时减空单，表里记为"被迫卖 stETH"。
- **爆仓检查**：用当天 ETH 最高价，维持保证金率 0.5%。
- **手续费**：每条腿单边 10bps，开仓 + 平仓一个来回 40bps。
- **信号里的"扣费后"**：一次往返手续费摊到 180 天（`expected_hold_days`）。
- **规则 1**：净 carry 7 日均（按资本调整）低于 Aave 7 日均，连续 7 天就两条腿一起平。
- **规则 2**：加权 funding 3 日均低于 −5% 年化，立刻两条腿一起平。
- **规则 3**：折价超过 0.5% 不入场；超过 1% 就把 stETH 放进 Lido 提款队列（按 1:1 兑回，等 5 天，期间不计息），空单留着对冲，ETH 到账后再卖 ETH、平空单。
- **规则 4**：净 carry 7 日均高于 Aave + 1%，连续 3 天就重新入场。
- **空仓时**：资金放 Aave USDC（`idle_earns_benchmark`）。持仓时缓冲默认不计息。
- **不偷看未来**：第 i 天先用当天数据结算昨晚的仓位，再用截至第 i 天的数据做决策，按第 i 天收盘价成交。

## 已知简化

- 两家交易所都用 Binance 价格，不计两家价差。
- 保证金按一个池子算（两家按同一比例，结果等价）。
- 不计 gas、提款费、交易所之间转账的时间。
- sUSDe 基准用 DefiLlama 公布的 APY 复利，不是二级市场价格。
- 只按 15% 规则调保证金、不卖 stETH 的话，ETH 大跌之后大量资金会留在缓冲里，资本效率下降。敏感性表里的"再平衡时恢复目标比例"可以和它对比。
