# Scanner technical audit (2026-12-25)

## Scope

This audit reviewed the scanner's candle ingestion, signal-entry flow, structural stop/target construction, risk sizing, outcome tracking, and the GitHub Actions schedule. It is an engineering audit, not evidence that any trading rule is profitable.

## Changes in this audit

- Added strict OHLCV validation before candle data enters indicator or outcome calculations:
  - finite prices and volume;
  - positive timestamp and prices;
  - non-negative volume;
  - high must contain open and close; low must contain open and close.
- Added timestamp-based de-duplication and chronological ordering for candle rows.
- Applied the same validation to historical minute candles used by the outcome tracker.
- Removed a duplicate `research_features` key in shadow candidate records.

These changes do not alter directional filters, signal scores, stop/target formulas, risk budget, leverage settings, or live alert eligibility.

## Findings requiring further work

### 1. Candle-close semantics need an exchange-backed integration test

The scanner currently drops the newest row from each ordinary kline response on the assumption that it may still be forming. This is conservative, but it can also discard the latest fully closed candle if the endpoint already returns only closed candles. The current source review does not establish the endpoint's exact live-candle behavior for every response mode. Do not change this behavior until verified against live OURBIT responses and documented timestamp semantics.

### 2. Entry is based on a live ticker after a closed 15m setup

After a 15m setup is identified, the scanner refreshes the ticker and allows up to `MAX_ENTRY_DRIFT_ATR` (currently 0.75 ATR) from the signal candle close. This prevents very late entries, but it does not require a separate 1m/5m trigger or retest immediately before entry. Test this as a hypothesis in shadow mode; do not add a live gate without measuring missed winners as well as avoided losses.

### 3. Structural stop logic is volatility-aware, but needs outcome segmentation

The stop uses confirmed 15m/1h pivots, an ATR buffer, and a minimum distance floor. If no qualifying pivot exists, it falls back to an ATR-derived distance. This is explainable, but we still need to compare stop distance in ATR units, time-to-stop, adverse excursion, and results by side/regime before changing its multipliers.

### 4. Outcome tracking is signal-path tracking, not execution tracking

The tracker uses closed 1m OHLCV candles and marks stop/target hits in the same minute as ambiguous when their order cannot be inferred. Records default to `signal_path_only` and `not_verified`; they do not prove a user received an exchange fill at the reference entry.

The current estimated R model scores SL, TP2, and TP1-then-SL outcomes. Expired or TP1-only-expired outcomes can remain unscored, so reports must show scored and unscored sample counts together.

### 5. GitHub Actions is not providing dependable five-minute alert cadence

The workflow is configured with a five-minute cron, but reviewed scheduled runs on 2026-12-25 were spaced roughly 35-45 minutes apart. One observed run took about 7 minutes 22 seconds and scanned 500 of 502 eligible contracts. GitHub scheduled execution is therefore a material latency risk. The cron expression alone cannot guarantee near-real-time TP/SL notifications. A dependable external scheduler or continuously running service should be evaluated before promising prompt alerts.

## Live-safety decision

No new directional filter or scoring adjustment is approved by this audit. The OHLCV integrity checks are defensive input validation only. The research branch must still pass CI and be reviewed/merged before any change reaches `main`. A historical walk-forward test with realistic fees, slippage, funding, and point-in-time data is still required before promoting strategy changes.
