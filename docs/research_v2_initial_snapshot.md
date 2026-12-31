# V2 initial fresh-snapshot replay

Run date: 2026-12-31
Workflow run: https://github.com/hosi4510/ourbit-ai-scanner/actions/runs/53031399395
Artifact: `ourbit-v2-fresh-snapshot-53031399395` (7-day retention)

## Dataset

- Source: public OURBIT futures API
- Symbols: 10 USDT-M perpetuals
- Symbols collected: BTC, ETH, SOL, MAGMA, ENJ, STRK, HOME, SKYAI, ZEC, ADA
- Timeframes: 15m and 1h
- History: 60 closed candles per symbol and timeframe
- Series evaluated: 20
- Data adapter errors: 0

## First replay result

| Metric | Result |
|---|---:|
| Signal plans | 10 |
| LONG plans | 3 |
| SHORT plans | 7 |
| Filled trades | 6 |
| Capacity rejections | 4 |
| Wins among filled trades | 4 |
| Losses among filled trades | 2 |
| Win rate among filled trades | 66.7% |
| Initial equity | 100.00 USDT |
| Final equity | 103.71 USDT |
| Net PnL | +3.71 USDT |
| Return | +3.71% |
| Maximum drawdown | 1.06 USDT |
| Peak reserved margin | 18.79 USDT |

## Assumptions

- Indicator-free detector: liquidity sweep, reclaim, displacement and structure shift.
- Market entry at the next candle open after the completed signal candle.
- Fixed 2R target; stop beyond the sweep extreme by a 0.05% price buffer.
- 1% equity risk target, 10x leverage and 20% maximum margin allocation.
- Estimated fee 0.06% per side, 2 bps spread and 2 bps slippage.
- No fixed maximum position count; the shared margin budget still rejects entries that exceed available capacity.
- Stop is resolved first when stop and target are both touched in the same candle.

## Interpretation and limitations

This is a plumbing and first-sample check, not a profitability result. Ten plans and six admitted trades are far too few to infer an edge. The 66.7% win rate excludes four capacity-rejected plans, so it must not be presented as the unconditional strategy win rate. Two trades exited by time limit; the reported wins/losses are based on their realized modeled PnL.

The sample is short (60 bars per timeframe), covers only ten symbols and mixes 15m and 1h plans in one portfolio replay. Funding, queue position, partial fills, maker/taker fee differences, liquidation mechanics and intrabar price paths are not modeled. The current limit-order model is not exercised in this first replay because this experiment uses market entries only.

Next research gate: collect a longer rolling dataset across a wider symbol universe, run chronological walk-forward windows, report LONG and SHORT separately, and repeat with more conservative execution costs and funding before changing any live scanner behavior.
