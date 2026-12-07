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
- `MIN_TP1_R`: minimum gross reward to TP1; default 1.20R.
- `MIN_NET_TP1_R`: minimum estimated TP1 reward after round-trip costs, measured in R; default 1.05R.
- `MIN_ADX_FOR_RANGE_ENTRY`: below this ADX (default 16), only a confirmed 15m break/retest with aligned 1h Dow and aligned 15m structure (15m Dow may be mixed during an early transition) is accepted.
- `COUNTERTREND_MIN_ADX`: minimum ADX for an exception against the 4h Dow direction; default 20. The exception also requires aligned 15m/1h Dow, aligned market structure and a confirmed 4h break/retest.

## Strategy status

This is an experimental rule-based scanner, not an AI model and not a profitability guarantee. Its quality score is not a calibrated win probability. Pullback/reclaim entries require a closer EMA20 probe and directional candle close. A deterministic entry-quality gate rejects weak reward-to-risk setups after estimated costs, ordinary low-ADX range entries, and setups without a valid 4h directional regime. Opposed, mixed, or unknown 4h Dow states require a strong, multi-timeframe-confirmed 4h reversal. The numeric quality score remains informational and is not treated as a calibrated probability. A symbol cannot generate another alert while its previous signal is pending, and a 60-minute same-symbol cooldown applies after closure. Closed outcomes include an estimated R multiple under an explicitly hypothetical 50% TP1 / 50% TP2-or-stop model with estimated round-trip costs; this is signal-path analysis, not verified account PnL. Validate it with historical backtests, out-of-sample tests, fees, spread, slippage and forward paper trading before risking capital.


## Point-in-time scanner replay (research workflow)

`strategy_replay.py` imports the actual `scanner.analyze` function and replays it against historical candles. At each 15m decision point it exposes only candles whose timeframe has fully closed; the entry reference is the last closed 15m close, and future execution is simulated from the next 15m open. It enforces one unresolved signal per symbol during replay.

The research-only GitHub Actions workflow collects a sample of crypto USDT pairs over 180 days of 15m/1h/4h candles, then produces a replay report with overall, LONG/SHORT, per-symbol and chronological 70/15/15 metrics. It uploads the candle coverage and report as an artifact.

Historical order-book, trade-flow and funding values are unavailable in this replay and are explicitly null; funding payments, portfolio-wide margin/concurrency, liquidation mechanics and exact exchange fills are not modeled. Therefore this is a point-in-time strategy replay with stated limitations, not proof of live profitability. Inspect the artifact's coverage and unresolved counts before interpreting results. The workflow is research-only and does not send Telegram alerts or place orders.
