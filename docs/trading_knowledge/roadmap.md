# OURBIT Trading Knowledge Roadmap

## Phase 1 — Foundation (current)

- [x] Establish research governance and evidence tiers.
- [x] Create a source register for academic research, textbooks and official OURBIT mechanics.
- [x] Define research cards and a promotion process.
- [ ] Reconcile README statements about LONG/SHORT alert status with the current workflow and observed runtime.
- [ ] Audit current feature definitions for look-ahead, incomplete candles and duplicate/correlated evidence.
- [ ] Snapshot current baseline performance by side, regime and liquidity bucket.\n- [x] Persist research features on live outcome records and calculate side-specific outcome cohorts by regime, trend alignment, 15m breakout state and relative-volume bucket (descriptive only; no live filter changes).

## Phase 2 — Market mechanics and data correctness

- [ ] Verify contract multiplier, tick/lot size, fees, funding interval, mark/index/fair price, stop trigger basis and risk tiers from current OURBIT sources.
- [ ] Add point-in-time data-quality checks and explicit candle-closed semantics.
- [ ] Verify outcome tracker behavior when both TP and SL fall within one candle.
- [ ] Separate theoretical signal-path outcomes from any actual execution records.

## Phase 3 — Price action and market structure

- [ ] Define swing highs/lows and HH/HL/LH/LL deterministically.
- [ ] Define support/resistance clustering, breakout, retest and failed-break conditions.
- [ ] Test trend, range and transition regime classification.
- [ ] Evaluate LONG and SHORT separately.

## Phase 4 — Volume, volatility and microstructure

- [ ] Test relative-volume thresholds and volume normalization by symbol/time of day.
- [ ] Test ATR/volatility-aware stops and entry distance.
- [ ] Audit OBV/CMF/VWAP correlation and incremental contribution.
- [ ] Only use order-book, open-interest and trade-flow data when reliable historical data is available; never replace missing values with OHLCV proxies.

## Phase 5 — Trade construction and portfolio risk

- [ ] Evaluate structural stop placement and target room after costs.
- [ ] Validate size calculations against OURBIT contract face value and risk tiers.
- [ ] Model concurrent positions and aggregate exposure/correlation.
- [ ] Stress-test gaps, spread widening, funding and stop slippage.

## Phase 6 — Statistical validation and calibration

- [ ] Build event-driven backtest with conservative intrabar resolution.
- [ ] Add chronological train/validation/test and walk-forward reports.
- [ ] Record all experiments and assess overfitting risk.
- [ ] Calibrate score only if it can predict a clearly defined outcome out of sample; otherwise keep it as a ranking heuristic.

## Phase 7 — Shadow validation and controlled promotion

- [ ] Run new candidate logic in parallel with current logic.
- [ ] Compare signal count, net expectancy, drawdown, missed winners and avoided losers.
- [ ] Promote only after predeclared gates pass and human review approves.
- [ ] Monitor drift and roll back if live shadow results materially diverge.

## Immediate next engineering task

Audit the existing scanner and documentation before adding more features. The repository currently describes itself as a deterministic rule-based scanner and already has many technical heuristics. The highest-value next step is to verify the correctness and independence of those features, the direction-specific live configuration, and the historical outcome simulator — not to add another indicator.
