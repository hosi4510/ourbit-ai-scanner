# OURBIT Strategy V2: Price Action and Liquidity

## Clean-start rule
This strategy is a new research track. Do not import, train on, calibrate from, or tune against legacy signal records, performance files, prior scores, or prior strategy outcomes. Keep those artifacts untouched for auditability, but exclude them from every V2 dataset and metric.

## Market and safety scope
- OURBIT USDT-margined perpetual contracts only.
- Both LONG and SHORT are evaluated independently.
- Alert-only: no exchange order placement, modification, or cancellation.
- No moving averages and no indicator-derived direction.
- Missing or malformed OHLCV data means no setup, never synthetic values.

## Core hypothesis
Trade a liquidity raid followed by evidence of directional repricing, rather than chasing an indicator crossover.

### LONG sequence
1. A completed candle trades below the prior range low by a configurable minimum sweep buffer.
2. That candle closes back above the prior range low (sell-side liquidity sweep and reclaim).
3. Within a bounded number of completed candles, price produces bullish displacement and closes above a confirmed local swing high (bullish structure shift).
4. Prefer a retrace into an unmitigated bullish three-candle fair-value gap or the reclaimed range boundary.
5. Invalidate if price closes back below the sweep extreme or the setup ages beyond its expiry.

### SHORT sequence
Mirror the LONG sequence: sweep above prior range high, close back below it, bearish displacement and close below a confirmed local swing low, then prefer a retrace into an unmitigated bearish FVG or reclaimed boundary.

## Evidence and grading
Keep the evidence components separate and inspectable:
- sweep and reclaim
- displacement relative to recent candle body/range
- confirmed structure break
- FVG presence and mitigation state
- entry distance and stop geometry
- spread/liquidity and execution-cost estimate

A score is a ranking aid, not a probability. Missing evidence should reduce confidence rather than be imputed. Avoid hard-coded market-wide claims until forward data supports them.

## Risk and execution
- Determine invalidation from the actual sweep extreme plus a documented volatility/price buffer.
- Size positions from stop distance and estimated fees/slippage. Reject setups whose minimum viable size, margin, or liquidation buffer cannot be satisfied.
- Compare MARKET entry with retracement LIMIT entry. Never assume a LIMIT fill; evaluate unfilled and missed-trade paths separately.
- Report gross and net R, including fees and slippage. Do not use hypothetical TP fills as verified account PnL.
- Keep automated trading disabled.

## Validation protocol
1. Unit tests for every primitive and direction.
2. No-lookahead historical replay using only candles available at each decision timestamp.
3. Chronological train/validation/test splits, with purging/embargo around overlapping trades.
4. Include maker/taker fees, spread, slippage, funding where material, and unfilled LIMIT orders.
5. Report trade count, net expectancy in R, profit factor, drawdown, win/loss distribution, exposure, and results by symbol/regime/side.
6. Forward paper alerts before considering production integration.
7. Do not optimize against the legacy performance file. A fresh, timestamped V2 dataset is required.

## Initial parameters
The first implementation should expose parameters rather than silently tuning them. Start with conservative, interpretable defaults and perform sensitivity analysis. Do not claim profitability from unit tests or a small sample.
