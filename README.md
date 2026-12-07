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

## Performance analytics

The read-only `analytics.py` utility summarizes the stored `performance.json` file by overall results, direction and quality-score bucket. It reports scored-sample coverage, expectancy in R, median R and profit factor. Run it with:

```bash
python analytics.py performance.json
python analytics.py performance.json --output performance_report.json
```

New alerts also store a versioned `market_context` snapshot containing the 4h/1h/15m EMA relationships, RSI, ADX, ATR, relative volume, candle position, VWAP relationship, BTC bias, available order-flow/funding values, and an explicitly labeled market regime (`trend_up`, `trend_down`, `range`, `transition`, `high_volatility`, or `unknown`). The snapshot is captured at alert creation and is not backfilled for legacy outcomes. Analytics groups outcomes by this captured regime; groups with small samples remain descriptive only. Missing optional market data is represented explicitly as null/false rather than silently treated as neutral.

The report schema is versioned independently from the persisted performance store; generating a report is read-only and does not rewrite `performance.json`.

The analytics report also includes per-symbol summaries and read-only feature diagnostics. These compare scored outcomes across predeclared, fixed buckets for RSI, ADX, ATR%, relative volume, candle shape, VWAP relationship, BTC bias, trend alignment, and available order-flow fields. Missing values are excluded from the relevant feature slice. Every group reports its sample count and is marked insufficient below 30 scored outcomes. These are univariate observational associations, not causal findings; multiple comparisons can produce chance patterns. Do not change trading rules based on a single report or small groups. Validate any hypothesis on a later untouched sample and paper-trading period.

This report is signal-path analysis, not verified account PnL. Historical outcomes without `estimated_r` remain visible as unscored legacy records. Directional groups with fewer than 30 scored outcomes are labeled insufficient for strategy review. The utility does not change scanner settings or make automatic strategy adjustments.

## Strategy status

This is an experimental rule-based scanner, not an AI model and not a profitability guarantee. Its quality score is not a calibrated win probability. Pullback/reclaim entries require a closer EMA20 probe and directional candle close. A symbol cannot generate another alert while its previous signal is pending, and a 60-minute same-symbol cooldown applies after closure. Closed outcomes include an estimated R multiple under an explicitly hypothetical 50% TP1 / 50% TP2-or-stop model with estimated round-trip costs; this is signal-path analysis, not verified account PnL. Validate it with historical backtests, out-of-sample tests, fees, spread, slippage and forward paper trading before risking capital.


## Historical data and backtest foundation (experimental)

The historical-data collector stores closed-candle candidates in a local JSONL file and deduplicates by symbol, interval and candle timestamp. Example:

```bash
python historical_data.py --symbol BTC_USDT --interval Min15 --days 30 --output data/btc_15m.jsonl
python historical_data.py --symbol BTC_USDT --interval Hour4 --days 180 --output data/btc_4h.jsonl
```

The collector requests bounded time windows and prints an estimated coverage report. Inspect timestamp alignment, missing intervals, duplicates and OURBIT's actual range/retention behavior before using the data. A successful download is not proof of complete history. After this workflow is merged into the default branch, it can also be started from GitHub Actions using the **Historical candle collection** workflow; the resulting JSONL file is uploaded as a 30-day artifact, so collection can be launched from the GitHub mobile app without a local computer.

`backtest.py` is currently an **execution simulator for precomputed signal candidates**, not yet a full replay of the live scanner's strategy. It deliberately does not pretend otherwise. Candidate JSON must contain `symbol`, `side`, `signal_time_ms`, `reference_entry`, `stop`, `tp1`, and `tp2`. Example:

```json
[
  {
    "symbol": "BTC_USDT",
    "side": "LONG",
    "signal_time_ms": 1735689600000,
    "reference_entry": 95000,
    "stop": 94000,
    "tp1": 96500,
    "tp2": 98000
  }
]
```

Run it with:

```bash
python backtest.py --signals candidates.json --candles data/btc_15m.jsonl --output report.json
```

Execution assumptions are intentionally conservative: entry at the next bar's open (never the signal bar), adverse slippage, fees, 50% partial exit at TP1, and stop-first handling when a candle touches both stop and target. Funding, portfolio overlap, capital/margin constraints, and exchange-specific fill mechanics are not yet modeled. Signals are evaluated independently.

**Important next validation gate:** a strategy adapter must replay the scanner's exact entry/filter/stop/target logic using only candles available at each historical timestamp. Until that exists, results from this simulator are not evidence of the scanner's historical profitability. The next development step is this point-in-time strategy replay, followed by chronological train/validation/test evaluation and forward paper trading. No live thresholds or signal behavior are changed by these research tools.
