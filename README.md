# OURBIT Futures Scanner

A rule-based, alert-only prototype for OURBIT USDT-margined futures.

## Safety defaults

- No private OURBIT API key is used.
- The program only reads public market data.
- It never submits, edits, or cancels exchange orders.
- Signal notifications are disabled unless the repository Actions variable `ENABLE_SIGNALS` is explicitly set to `true`.
- When disabled, the scanner only logs candidate signals for testing.

## Deployment

The GitHub Actions workflow runs every 15 minutes and can also be started manually from the Actions tab.

Add these repository Actions secrets:

- `TELEGRAM_BOT_TOKEN`: the token from BotFather. Never put it in source code or a chat.
- `TELEGRAM_CHAT_ID`: your Telegram chat ID.

Leave the Actions variable `ENABLE_SIGNALS` unset or set it to `false` during initial testing. Do not enable alerts until the live OURBIT response format and the workflow run have been checked.

## Strategy prototype

- 4H: EMA 50 / EMA 200 trend filter
- 1H: EMA 20 / EMA 50 structure filter
- 15m: RSI, ATR, volume confirmation and previous-candle breakout
- Stop distance: 1.5 × ATR
- Targets: 2R and 3R

This is an experimental rule-based scanner, not an AI model and not a profitability guarantee. Treat every candidate as unverified until checked against the live exchange chart.
