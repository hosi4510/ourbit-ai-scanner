# Evidence-based trading curriculum for OURBIT

**Status:** Research specification, not an approved live strategy change  
**Market:** OURBIT USDT-M crypto perpetuals  
**Purpose:** Convert established trading knowledge into explicit, falsifiable rules and tests. This document is not a claim of profitability and does not authorize automatic trading.

## 1. What “learning” means in this repository

The scanner is deterministic Python software, not a self-training language model. Adding a book title or an indicator does not make it a better trader. The durable learning loop is:

1. Extract a concept from a reputable source.
2. Define it precisely enough that two implementations produce the same label.
3. State the market mechanism and a competing explanation.
4. Test it with point-in-time data and realistic execution costs.
5. Compare it with the existing baseline, including an ablation test.
6. Record side-specific and regime-specific out-of-sample results.
7. Keep it shadow-only until predefined promotion criteria pass.

No source, author, indicator, chart pattern, or backtest result is treated as a guarantee.

## 2. Core curriculum and implementation hypotheses

### A. Market mechanics and execution

Study: perpetual swap funding, mark/index/last price, contract face value, tick and lot size, maker/taker fees, funding timestamps, risk tiers, margin modes, liquidation and trigger-price rules.

OURBIT requirements:
- Fetch current contract specifications from official OURBIT endpoints/docs. Never hard-code assumptions if the exchange exposes current values.
- Distinguish signal price, order price, fill price, mark price and liquidation reference.
- Simulate maker and taker outcomes separately; a LIMIT order is not assumed filled just because price touched it.
- Include spread, slippage, fees, funding and partial/no-fill cases.
- Keep isolated margin and alert-only behavior. The scanner must not submit, amend or cancel real orders.
- Calculate quantity from the risk budget and stop distance, then validate exchange minimum quantity, step size, notional and leverage/risk tier. Leverage changes required margin, not the loss at a correctly sized stop.

### B. Market structure and price action

Concepts: swing highs/lows, HH/HL and LH/LL, trend continuation, range, transition, support/resistance zones, breakout, acceptance, retest, failed breakout, liquidity sweep and displacement.

Operational definitions:
- A swing pivot is confirmed only after the required right-side candles have closed. The pivot cannot be used before confirmation.
- Support/resistance is a zone derived from confirmed pivots and independent visits, not a magical exact line. Consecutive candles in one visit are one touch episode.
- A breakout requires a closed candle beyond the zone by a volatility-aware buffer. A wick through a level is not a confirmed break.
- Retest confirmation requires a later closed candle to revisit the zone and close back on the breakout side. The breakout candle itself cannot also be its own retest.
- A failed break is a close back inside the prior range after penetration. Treat it as evidence against continuation, not automatic proof of reversal.
- Measure room to the next opposing zone before entry. A high-quality directional idea with no space to target is not an executable trade.

Tests: pivot confirmation/no look-ahead; zone clustering; independent-touch counting; breakout close versus wick-only; retest must occur after break; invalidation; nearby opposing level; long/short mirror tests.

### C. Trend and regime

Use separate labels for trend direction and regime:
- Trend: bullish, bearish, mixed/unknown from confirmed structure and moving-average slope/position.
- Regime: trending, ranging, high-volatility transition, or unknown using ADX, normalized ATR and directional efficiency.
- ADX measures trend strength, not direction. It must never independently vote LONG or SHORT.
- Higher timeframes are context, not an unconditional veto. Test 15m/1h/4h alignment and countertrend exceptions separately.
- BTC context is a market-wide risk feature, not a substitute for the altcoin's own structure.

Do not count EMA, MACD, RSI and similar transformations of the same price series as four independent confirmations.

### D. Momentum and volatility

- RSI: momentum/relative strength, not a standalone overbought=short or oversold=long rule. Test thresholds by regime and avoid chasing extended moves.
- ATR: scale stops, buffers and distances across instruments; ATR is not a forecast of direction.
- ADX/DMI: distinguish strength from directional dominance; test initialization and warm-up.
- EMA/SMA: describe trend state and dynamic reference areas; compare incremental value beyond structure.
- VWAP: document its anchoring/window and volume source. A rolling approximation is not identical to session VWAP.
- Volatility: evaluate ATR%, realized volatility and volatility expansion/contraction. Normalize comparisons by symbol and timeframe.

Every indicator needs an ablation test. If it adds no stable out-of-sample value after costs, remove it from scoring or keep it descriptive only.

### E. Volume, liquidity and microstructure

- Relative volume must compare like-for-like windows and account for symbol/time-of-day effects where data allows.
- OBV, CMF and candle-volume patterns are OHLCV-derived proxies, not proof of institutional flow.
- FVG and order-block labels generated from candles are heuristic price-pattern proxies, not verified resting orders.
- Liquidity sweeps inferred from candle wicks are proxies; do not claim order-book liquidation or stop data without a real source.
- Order-book imbalance, open interest, funding and trade flow must be recorded as missing when unavailable. Never fabricate them from candles.
- Consider spread, depth, impact and liquidity buckets before assuming a signal can be executed.

### F. Trade construction and risk

For every candidate, calculate:
- Structural invalidation and stop distance in price and ATR units.
- Net reward/risk after estimated round-trip costs and funding where relevant.
- Feasible target room to the next opposing zone.
- Position quantity from account equity × risk percentage ÷ loss per unit at stop, adjusted for fees/slippage.
- Notional, initial margin, leverage, maintenance margin and liquidation buffer independently.
- Portfolio-level aggregate risk, correlated exposure and concurrent positions.

A 1% risk target is not guaranteed if a stop gaps, fills late or slippage expands. Report it as planned risk, not guaranteed maximum loss. Never increase risk merely to make a signal fit a minimum leverage.

### G. Statistics and strategy validation

Required measures per side and regime:
- Sample count and matured-label count; unscored and ambiguous outcomes shown separately.
- Net expectancy in R, profit factor, win rate with confidence interval, average win/loss, payoff ratio.
- Maximum drawdown, longest losing streak, MAE/MFE, holding time and cost breakdown where data permits.
- Results by strategy version, symbol liquidity, entry type, volatility regime and trend alignment.
- Chronological train/validation/untouched test splits and walk-forward stability.

Avoid:
- Look-ahead and survivorship bias.
- Optimizing many thresholds on the same sample and reporting only the winner.
- Treating correlated indicators as independent evidence.
- Treating win rate as profitability.
- Treating a quality score as a probability unless it is calibrated and validated as one.
- Mixing records from materially different code versions into one performance claim.

Use conservative intrabar handling. If TP and SL are both touched in one candle and sequence is unknown, resolve with lower-timeframe data or the conservative outcome. A signal-path estimate is not an actual exchange fill or account PnL.

## 3. Priority investigations based on the current ledger

The latest reviewed report showed a particularly weak historical SHORT cohort and a materially better, though still negative, LONG cohort. This is a warning, not enough evidence to blindly disable shorts or loosen longs.

Priority order:
1. Reconcile all closed records, unscored records and ambiguous intrabar outcomes.
2. Partition outcomes by code/strategy version and ensure each signal is scored under its original entry/stop/target assumptions.
3. Compare SHORT results for continuation versus failed-break/reversal setups, 15m/1h/4h structure, BTC regime, RSI extension, S/R distance, relative volume, entry type and liquidity bucket.
4. Test whether short entries are late, entering into nearby support, or being invalidated by reclaiming the broken level.
5. Compare candidate changes against the unchanged baseline using the same dates, symbols and cost assumptions.
6. Keep both sides available in research/shadow; promote a side-specific rule only when evidence supports it.

The observed no-signal scan must be diagnosed by funnel stage. Do not globally lower all thresholds. Separate absence of valid setups from data failures, stale entry, target-room failures, S/R conflicts, trend conflicts and cooldown suppression.

## 4. Candidate experiment cards

### EXP-SHORT-01: Short continuation versus reversal separation
- Hypothesis: SHORT continuation after confirmed support break/retest behaves differently from countertrend/reversal shorts; separate models improve net expectancy.
- Null: segmentation adds no stable out-of-sample value.
- Features: 15m/1h/4h confirmed structure, breakout state, retest state, support distance, RSI, ADX/DMI, BTC context, relative volume, entry drift, liquidity bucket.
- Outcome: net R after costs, stop-first ambiguity, MAE/MFE.
- Controls: same universe, dates, execution assumptions and baseline candidates.
- Status: research only.

### EXP-ENTRY-02: Trigger quality and late-entry control
- Hypothesis: a closed 5m/15m rejection/reclaim or retest trigger reduces adverse excursion versus immediate ticker entry without eliminating too many profitable setups.
- Null: the trigger does not improve net expectancy after missed fills and costs.
- Status: research only; requires suitable candle data and a fill model.

### EXP-SR-03: Opposing-zone room
- Hypothesis: normalized distance to the next opposing support/resistance zone predicts target feasibility beyond raw R:R.
- Null: it adds no value beyond current target-room checks.
- Status: research only.

### EXP-REGIME-04: Regime-conditioned indicator thresholds
- Hypothesis: RSI/ADX/ATR behavior differs across trending, ranging and transition regimes.
- Null: regime conditioning overfits and does not generalize.
- Status: research only.

### EXP-COST-05: Fill and fee realism
- Hypothesis: assumed entry fills and fixed costs materially overstate some signal outcomes.
- Null: more realistic execution modelling does not materially change rankings.
- Status: high-priority measurement task.

## 5. Promotion gates

A change cannot affect Telegram alerts until:
1. Its exact rule and expected direction of effect are documented.
2. Deterministic unit tests cover boundaries, missing data and no-look-ahead behavior.
3. Historical evaluation uses realistic costs and conservative intrabar handling.
4. The untouched out-of-sample and walk-forward results are reported separately for LONG and SHORT.
5. The candidate is compared with the unchanged baseline, including signal count, missed winners and avoided losers.
6. Shadow results are sufficiently mature and complete to evaluate.
7. A reviewed pull request is approved and merged.

There is no universal trade-count threshold that proves an edge. Acceptance criteria must be predeclared and justified by sample size and uncertainty. If evidence is inconclusive, keep the feature shadow-only.

## 6. Reference shelf

Use these as conceptual foundations, not as proof that a strategy works:
- John J. Murphy, *Technical Analysis of the Financial Markets*: trend, chart structure, indicators and intermarket context.
- Perry J. Kaufman, *Trading Systems and Methods*: systematic rules, testing, risk and system design.
- Robert A. Pardo, *The Evaluation and Optimization of Trading Strategies*: validation and optimization discipline.
- Ernest P. Chan, *Algorithmic Trading* and *Quantitative Trading*: systematic research, execution and statistical pitfalls.
- Alexander Elder, *Trading for a Living*: multi-timeframe context, risk and trading process.
- Adam Grimes, *The Art and Science of Technical Analysis*: market structure, trend/range behavior and testing.
- Andrew W. Lo, Harry Mamaysky and Jiang Wang, “Foundations of Technical Analysis: Computational Algorithms, Statistical Inference, and Empirical Implementation”: formalization and statistical evaluation of chart patterns.
- Bailey, Borwein, López de Prado and Zhu, “The Probability of Backtest Overfitting”: multiple testing and selection bias.
- Marcos López de Prado, *Advances in Financial Machine Learning*: leakage-aware validation, labeling and research design.
- Official OURBIT contract, fee, funding, margin and trigger-price documentation: authoritative source for exchange mechanics; re-check before every implementation.

Copyright note: do not commit pirated books or long copyrighted extracts. Store bibliographic details and original summaries only.
