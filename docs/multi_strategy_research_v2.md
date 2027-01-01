# OURBIT V2 Multi-Strategy Research Track

## Scope

This is an additive research layer inside the existing OURBIT V2 repository. It is not a replacement bot or a new trading product. The existing scanner, paper monitor, state files, and Telegram alert flow remain unchanged.

## First isolated increment

`strategy_registry_v2.py` exposes independent, inspectable strategy votes:

1. `liquidity_sweep_structure_shift`: adapter around the existing V2 sweep, reclaim, displacement, and structure-shift detector.
2. `breakout_retest`: a separate closed-candle range breakout and retest detector.
3. `ema_trend_pullback`: a causal EMA 20/50 trend-aligned pullback and reclaim detector, evaluated independently for LONG and SHORT.

Each vote includes its strategy ID, side, bounded heuristic score, stop reference, and evidence. The registry does not combine votes, create a trade, size positions, send Telegram messages, or place orders. This prevents an unvalidated research strategy from silently changing production signal behavior.

## Data and safety contract

- Input candles must be chronological and fully closed. The caller is responsible for excluding the still-forming candle.
- Malformed or non-finite OHLC data produces no vote.
- Strategy scores are ranking heuristics, not win probabilities.
- LONG and SHORT are evaluated symmetrically with direction-specific conditions.
- No legacy performance file or historical live-signal record is used to calibrate this research layer.
- Automated exchange trading remains disabled.

## Current research status

Three independent detectors are now registered. The EMA trend-pullback detector has dedicated LONG and SHORT fixtures; these unit tests validate implementation behavior only, not trading edge. OHLC fixtures are checked for internally consistent open/high/low/close bounds.

## Promotion gates

A strategy must pass all of the following before it can influence published paper signals:

1. Unit tests for both directions, invalid data, edge cases, and configuration boundaries.
2. Chronological historical replay with no lookahead.
3. Separate train, validation, and untouched test periods.
4. Fees, spread, slippage, funding where material, and limit-order non-fill paths.
5. Breakdown by side, timeframe, symbol, and market regime.
6. Forward paper observation with auditable signal IDs and outcome tracking.
7. Explicit review before any integration into the existing signal pipeline.

A passing unit-test suite only establishes software behavior. It does not establish profitability.

## Next research increments

- Add further independent detectors only when their hypotheses and failure modes are specified.
- Add a consensus/portfolio layer only after standalone strategy results are measured. It must avoid double-counting correlated evidence.
- Add execution-cost and fill modelling before comparing market and limit entries.
- Keep risk sizing and portfolio exposure controls as a separate layer from setup detection.
