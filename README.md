# OURBIT Futures Scanner

Rule-based alert-only prototype for OURBIT USDT-margined crypto futures.

## Safety and execution

- Uses public market data only. No private OURBIT API key is required.
- Does not submit, edit, or cancel exchange orders.
- Telegram alerts are enabled by the GitHub Actions workflow.
- Position size, leverage, margin, fees, slippage and liquidation distance are estimates. Verify all trade details in OURBIT before acting.
- Pending signal records are used only to track alert outcomes. They do not read or know the user's actual open exchange positions and do not block new alerts.

## Scheduling

- GitHub Actions schedule: every five minutes, offset to minute 2 to reduce top-of-hour contention.
- GitHub documents that scheduled events may be delayed or dropped during periods of high load. This is best-effort scheduling, not a real-time guarantee.
- The workflow can also be started manually from the Actions tab.

## Required repository secrets

- `TELEGRAM_BOT_TOKEN`
- `TELEGRAM_CHAT_ID`

Never place these secrets in source code or share them in chat.

## Main controls

- `MAX_SYMBOLS_PER_RUN`: maximum contracts scanned per run; the universe is built from OURBIT contract metadata, selecting active USDT-quoted and USDT-settled contracts while excluding categories tagged as stocks, ETFs, indices, commodities and forex. No minimum-volume filter is applied.
- `MAX_ENTRY_DRIFT_ATR`: reject a setup if live price has moved too far from the signal candle close.
- `RISK_PERCENT`: estimated risk budget per signal; currently 1% of configured account equity.
- `SIGNAL_COOLDOWN_MINUTES`: suppress another alert on the same symbol while a prior signal is pending, then apply a default 60-minute cooldown after closure.
- `MIN_TP1_R`: minimum structural room to the first target; default 1.0R.
- `DISABLED_SIGNAL_SIDES`: comma-separated directions to suppress from Telegram alerts. The scheduled workflow leaves this empty, so LONG and SHORT candidates can both be considered; each still must pass its own directional validation.

## Strategy status

This is an experimental rule-based scanner, not an AI model and not a profitability guarantee. Its quality score is not a calibrated win probability. Pullback/reclaim entries require a closer EMA20 probe and directional candle close. A symbol cannot generate another alert while its previous signal is pending, and a 60-minute same-symbol cooldown applies after closure. Closed outcomes include an estimated R multiple under an explicitly hypothetical 50% TP1 / 50% TP2-or-stop model with estimated round-trip costs; this is signal-path analysis, not verified account PnL. Validate it with historical backtests, out-of-sample tests, fees, spread, slippage and forward paper trading before risking capital.


### New market-context safeguards

- A contradictory 15m market structure receives a 10-point penalty and caps the signal score at 64.
- A fresh 15m S/R break is treated as provisional on its first closed candle; breakout-driven confirmation requires a successful retest or two consecutive closes beyond the level. The entry-quality score separately penalizes unconfirmed breaks.
- When BTC 4h bias is bearish, LONG candidates require either a confirmed 15m resistance retest or a strong EMA20 reclaim with aligned 15m structure and 15m/1h Dow trends.
- A provisional 15m break normally has a 64-point quality ceiling. The ceiling may rise to 74 only when both 1h and 4h show confirmed aligned breaks, both higher-timeframe Dow trends agree, relative volume is at least 1.20x, OBV agrees, and CMF is not materially opposed. This is a score-ceiling exception, not a hard entry bypass; weak-entry and higher-timeframe safety caps still apply.
- Historical score adjustment activates only after at least 20 matured outcomes in the same side and 10-point raw-score bucket. It shrinks bucket results toward the side-wide average estimated R and is capped at +/-8 points. It is not a win probability; until the sample threshold is met, the raw score is retained.


### Higher-timeframe direction safeguards

- A setup against the 4h Dow direction is rejected unless 1h Dow, a confirmed aligned 15m break-and-retest, and BTC 4h bias all support the trade direction.
- When both 1h and 4h Dow direction are mixed/unknown, the quality score is capped at 69. When only one higher timeframe is aligned, the score is capped at 79.
- Historical calibration cannot raise a score above these higher-timeframe caps.


### Direction-specific validation

The workflow currently allows both LONG and SHORT alerts. The two directions use separate confirmation logic rather than a single mirrored filter. SHORT candidates retain their directional validation gate; the temporary Telegram quarantine introduced on 2026-12-15 has been removed after the user reported that the latest two to three SHORT signals were correct. Historical performance remains relevant for monitoring, but it is not used as a permanent ban. LONG reversals against bearish BTC require a confirmed 15m resistance break-and-retest or a valid EMA20 reclaim. The higher-timeframe gate separately decides whether the altcoin's own 1h/4h structure supports that countertrend setup.


### Silent shadow validation for quarantined directions

- A direction disabled by `DISABLED_SIGNAL_SIDES` is not sent to Telegram. Qualified candidates are stored separately in `shadow_pending` and evaluated against subsequent closed OURBIT candles using the same conservative stop/target path resolver.
- Shadow candidates never enter the live pending list, never block a live signal on the same symbol, and never generate TP/SL Telegram notifications.
- Shadow outcomes are stored separately in `shadow_closed` and summarized under `shadow_analytics`; they do not contaminate live strategy calibration or live performance statistics.
- A direction must be judged from a meaningful forward sample and realistic execution costs before its alert quarantine is lifted. Shadow results are still theoretical signal-path results, not exchange fills or verified account PnL.


- A quarantined direction is automatically eligible for Telegram reactivation only after at least 50 scored forward shadow outcomes, positive net R, average expectancy of at least +0.15R, profit factor of at least 1.30, win rate of at least 40%, average R across the most recent 20 outcomes of at least +0.05R, and maximum drawdown no greater than 6R. Otherwise it remains silent in shadow mode. These are conservative engineering gates, not proof of future profitability.



### Adaptive MARKET / LIMIT entry recommendation

- Each candidate now receives an execution-style recommendation after the live-price and directional/S/R validity checks.
- MARKET is selected when price is already in a reasonable entry area or the EMA20 pullback is not aligned with VWAP.
- LIMIT is selected only when price is extended 0.30-0.65 ATR away from EMA20, EMA20 is on the pullback side of live price, and the proposed EMA20 price is aligned with VWAP. The suggested limit price is then used to recalculate stop, targets, risk, notional, margin and leverage.
- Telegram states the execution type, proposed entry, live quote at analysis time, and reason. This is an alert-only recommendation: the scanner does not place, monitor, or cancel exchange orders. An unfilled limit must be cancelled/reassessed at the stated 4h expiry. A LIMIT fill is not guaranteed.
- The rule is heuristic and must be validated through historical/out-of-sample testing and forward paper trading; it is not evidence of profitability.

## Advanced OHLCV market context

The scanner now includes a separate, testable analysis module for:
- Market regime classification (trend, range, transition and high volatility).
- Common candle patterns (engulfing, hammer/pin bars, doji, inside/outside bars).
- Liquidity-sweep heuristics around recent range highs/lows.
- Three-candle fair-value-gap (FVG) detection and basic mitigation checks.
- A clearly labelled candle-based Order Block proxy after displacement/BOS.
- Relative volume, OBV direction and Chaikin Money Flow (CMF).

These are explainable OHLCV-derived heuristics. They are not proof of institutional orders,
not a full footprint/order-flow model, and not a claim of predictive certainty. The advanced
module contributes a capped score adjustment so it cannot overwhelm the existing multi-timeframe
structure, S/R, BTC context and risk checks. Missing exchange data must remain missing rather
than being fabricated. A historical, no-lookahead walk-forward backtest with fees and slippage
is still required before treating any new feature as validated.



### AGT-style breakout entry quality safeguards (2026-12-24)

- Trend quality and entry quality are calculated and reported separately. A strong directional trend can no longer hide a weak entry location.
- A 15m resistance/support break without a successful retest receives an explicit entry-quality penalty; a failed/false break receives a larger penalty.
- Relative volume below 0.90x and stretched RSI (LONG >=65 / SHORT <=35) are evaluated together. When they coincide with a breakout that has not retested, the combined entry score is reduced and the overall quality score is capped at 64 rather than hard-blocking the signal.
- Weak breakout volume is graded in bands (<0.75x and <0.90x); strong volume (>=1.20x) can add entry-quality credit.
- These are symmetric LONG/SHORT quality adjustments. They do not disable either direction and do not claim predictive certainty.


## Trading knowledge and research governance

The curated trading knowledge foundation, source register, research-to-production protocol and staged roadmap are documented in [docs/trading_knowledge/README.md](docs/trading_knowledge/README.md). This is a research library and engineering process, not model fine-tuning or a claim that the scanner has read entire books. Concepts must be operationally defined, tested out of sample with realistic costs, and reviewed before production use.


### Setup grading, net reward/risk and 4h entry expiry

- Each sendable setup receives a descriptive A/B/C grade using the internal 0-100 quality score and net weighted R:R. A requires score >=85 and weighted R:R >=1.5; B requires score >=70 and weighted R:R >=1.0; otherwise C. The grade is not a win probability and does not independently suppress otherwise valid LONG/SHORT signals.
- Net weighted R:R uses the hypothetical 50% TP1 / 50% TP2 path and subtracts estimated round-trip costs. MIN_WEIGHTED_RR defaults to 0.70. The existing structural MIN_TP1_R gate remains in force.
- A setup's entry/limit-order validity ends at the next UTC 4h boundary. After expiry, the old signal remains in outcome tracking, but it no longer blocks a fresh analysis/entry alert for the same symbol. An unfilled limit order should be cancelled and re-evaluated at that boundary; this does not close or alter any actual exchange position.
- Outcome tracking remains separate and keeps its existing 24-hour maximum tracking window. A 4h entry expiry is not a claim that the market outcome is resolved.
