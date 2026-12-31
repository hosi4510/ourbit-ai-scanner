# V2 expanded fresh-snapshot replay

Run: [GitHub Actions run 53032587528](https://github.com/hosi4510/ourbit-ai-scanner/actions/runs/53032587528)  
Artifact: `ourbit-v2-fresh-snapshot-53032587528`  
Research head: `9a8a5f8ee6dad16178041b462813b77d4b6a1ee6`

## Data integrity and coverage

- 30 active OURBIT USDT-M symbols.
- 240 closed candles per symbol in each timeframe.
- 30 Min15 series + 30 Min60 series = 60 series and 14,400 candles.
- Zero adapter errors.
- Min15 history covers roughly 2.5 days; Min60 history covers roughly 10 days. This is still a short observation window and not a multi-regime historical test.

## Baseline replay

| Metric | Result |
|---|---:|
| Signal plans | 89 (52 LONG, 37 SHORT) |
| Trades admitted | 42 |
| Margin-capacity rejections | 47 |
| Wins / losses | 23 / 19 |
| Win rate among admitted trades | 54.8% |
| Initial equity | 100.00 USDT |
| Final equity | 107.74 USDT |
| Modeled net PnL | +7.74 USDT |
| Maximum drawdown | 4.79 USDT (4.31%) |

The return is a replay result under the stated assumptions, not a realized or expected return. Almost 53% of plans were rejected by the shared margin budget, so the admitted-trade sample is capacity-dependent.

## Direction split (admitted trades only)

| Side | Filled | Wins | Losses | Win rate | Net PnL | Average net R |
|---|---:|---:|---:|---:|---:|---:|
| LONG | 29 | 14 | 15 | 48.3% | +3.88 USDT | +0.144R |
| SHORT | 13 | 9 | 4 | 69.2% | +3.87 USDT | +0.291R |

This is an observation, not a reason to disable LONG. The samples are small, the accepted set is shaped by shared margin capacity, and the result needs replication on fresh periods.

## Timeframe split (admitted trades only)

| Timeframe | Filled | Wins | Losses | Win rate | Net PnL |
|---|---:|---:|---:|---:|---:|
| Min15 | 10 | 7 | 3 | 70.0% | +5.58 USDT |
| Min60 | 32 | 16 | 16 | 50.0% | +2.16 USDT |

The timeframe split is descriptive only. The 15m sample is particularly small.

## Doubled-cost sensitivity

The stress case doubles fee per side from 0.06% to 0.12%, spread from 2 to 4 bps, and slippage from 2 to 4 bps.

- Final equity: 105.59 USDT.
- Net PnL: +5.59 USDT.
- Win rate: 52.4% (22 wins / 20 losses).
- Maximum drawdown: 5.17 USDT (4.69%).

The modeled result remains positive under this simple stress, but this is not proof of a durable edge. Funding, partial fills, queue position, market impact, and maker/taker differences are not modeled.

## Execution and strategy limitations

- Entries are MARKET at the next candle open, with modeled adverse spread/slippage.
- Exit target is fixed at 2R; stop is beyond the sweep extreme with a 0.05% price buffer.
- Stop is assumed to trigger first if stop and target are both touched within one candle.
- LIMIT-order performance has not yet been validated.
- The snapshot spans only a few days to about ten days depending on timeframe.
- This report does not use any legacy scanner state or performance records.

## Next research gate

Do not tune the strategy to this one sample and do not promote it to production. Collect multiple independent snapshots over time, preserve the same frozen rules, and compare out-of-sample performance. Then test realistic LIMIT fills, funding, and portfolio capacity. The newly added replay report also breaks results down by timeframe; the next CI run will validate that reporting code.
