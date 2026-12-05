# OURBIT Futures Scanner

Rule-based alert-only prototype for OURBIT USDT-margined crypto futures.

## Safety and execution

- Uses public market data only. No private OURBIT API key is required.
- Does not submit, edit, or cancel exchange orders.
- Telegram alerts are enabled by the GitHub Actions workflow.
- Position size, leverage, margin, fees, slippage and liquidation distance are estimates. Verify all trade details in OURBIT before acting.
- Pending-signal limits are a proxy based on unresolved scanner alerts. They do not read or know the user's actual open exchange positions.

## Scheduling

- GitHub Actions schedule: every five minutes, offset to minute 2 to reduce top-of-hour contention.
- GitHub documents that scheduled events may be delayed or dropped during periods of high load. This is best-effort scheduling, not a real-time guarantee.
- The workflow can also be started manually from the Actions tab.

## Required repository secrets

- `TELEGRAM_BOT_TOKEN`
- `TELEGRAM_CHAT_ID`

Never place these secrets in source code or share them in chat.

## Main controls

- `MAX_SYMBOLS_PER_RUN`: maximum contracts scanned per run; the actual universe is limited by OURBIT's supported crypto USDT-M contracts and the minimum quote-volume filter.
- `MIN_QUOTE_VOLUME_USDT`: minimum 24h quote turnover.
- `MAX_ENTRY_DRIFT_ATR`: reject a setup if live price has moved too far from the signal candle close.
- `RISK_PERCENT`: estimated risk budget per signal; currently 1% of configured account equity.
- `MAX_PENDING_SIGNALS`: maximum unresolved signal trackers; currently 4.
- `MAX_PENDING_SIGNAL_RISK_PERCENT`: maximum estimated risk budget represented by unresolved signal trackers; currently 4% of configured account equity.

## Strategy status

This is an experimental rule-based scanner, not an AI model and not a profitability guarantee. Its quality score is not a calibrated win probability. Validate it with historical backtests, out-of-sample tests, fees, spread, slippage and forward paper trading before risking capital.
