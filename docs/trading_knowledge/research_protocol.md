# Research-to-Production Protocol

## 1. Define one hypothesis at a time

Example (illustrative, not yet accepted):

- Hypothesis: a 15m resistance break followed by a successful retest has better net expectancy than an immediate first-close breakout entry.
- Null: after realistic costs, retest confirmation does not improve expectancy or drawdown enough to justify delayed/missed entries.
- Population: active OURBIT USDT-M perpetual contracts, with symbol eligibility and delisting rules recorded.
- Directions: evaluate LONG and SHORT independently.
- Decision timestamp: only information available at the close of the signal candle may be used.

Do not turn this example into a production rule without testing.

## 2. Data quality and point-in-time integrity

For every candle/data row preserve:
- exchange, symbol, contract type and settlement asset
- open timestamp and close timestamp in UTC
- OHLCV, source endpoint and retrieval time
- whether the candle was closed at decision time
- missing/duplicate/out-of-order data flags
- contract multiplier, tick size, lot size, fee tier and risk tier when available

Avoid survivorship bias: preserve delisted/inactive contracts where historical data is available. If this is impossible, document the limitation.

## 3. Signal and execution simulation

- Separate signal time from order-fill time.
- Do not assume a fill at the signal candle close unless a realistic order model supports it.
- Model spread, taker/maker fees, slippage, funding and partial fills where data permits.
- For candles where both stop and target are touched and lower-timeframe order is unknown, use a conservative assumption or obtain finer-grained data. Never choose the favorable path by default.
- Use mark/fair price versus last/traded price correctly for liquidation and stop-trigger mechanics according to the exchange's actual order settings.
- Distinguish theoretical signal-path outcomes from real exchange fills and account PnL.

## 4. Validation design

1. Freeze a simple baseline before trying variants.
2. Split chronologically into development, validation and untouched final test periods.
3. Use rolling/anchored walk-forward tests to assess regime changes.
4. Keep a log of all attempted parameter combinations and feature variants.
5. Compare against simple baselines (e.g. no new filter, basic trend/pullback rule).
6. Run ablation tests to measure whether each feature adds value beyond correlated features.
7. If many variants are explored, estimate backtest-overfitting risk (e.g. CSCV/PBO when sample size supports it).
8. After historical validation, run shadow/paper evaluation before any production promotion.

## 5. Metrics required

Report per direction and combined:
- number of signals and matured outcomes
- net expectancy in R after estimated costs
- win rate with denominator and uncertainty interval
- profit factor
- average win, average loss and payoff ratio
- maximum drawdown in R and longest losing streak
- MAE/MFE where available
- turnover, average holding time, funding and fee contribution
- performance by symbol liquidity/volume bucket and market regime
- out-of-sample and walk-forward stability

Do not rank strategies by win rate alone. A low win rate can be profitable with payoff asymmetry, and a high win rate can lose after costs.

## 6. Promotion gates

A concept can move:
- research → definition and unit tests exist.
- shadow → point-in-time historical tests pass basic data-integrity checks; it is logged but does not affect alerts.
- accepted → predeclared out-of-sample criteria, costs, stability and risk checks pass; human review approves a pull request.
- rejected → no incremental value, unstable results, data leakage, unmanageable costs or insufficient evidence.

There is no universal minimum trade count or fixed profitability threshold that proves a strategy. Set gates before inspecting the final test sample and justify them from sample size, uncertainty and intended use.

## 7. Change management

- One conceptual change per pull request where possible.
- Add deterministic unit tests for boundary conditions and no-lookahead behavior.
- Run compile, unit, integration and historical regression tests.
- Keep a baseline comparison report.
- Do not silently change live scoring weights, risk sizing, leverage, signal-side enablement or execution assumptions.
- Update the README and source register when behavior or evidence status changes.
