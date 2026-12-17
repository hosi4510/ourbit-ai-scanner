# Trade City Pro curriculum integration

Status: curriculum inventory started; lesson-level extraction and strategy validation are pending.
Source channel: https://www.youtube.com/@Tradecitypro
Roadmap video: https://www.youtube.com/watch?v=-5oNwNoU3Z0

## Scope

The channel's own roadmap identifies three sequential technical-analysis playlists:
- 0–30: 19 videos
- 30–60: 43 videos
- 60–100: 35 videos

The three playlist counts add to 97 lessons. Note: the roadmap video's own timestamped outline also says “91 videos”; this discrepancy must be reconciled against the live playlist contents before claiming a verified exact lesson count. The channel also points learners to specialist playlists on strategy, Dow Theory, support/resistance, volume, chart patterns, risk and money management, and trading psychology.

A separate nine-part "Arshia Azizpour trading strategy" series is explicitly listed:
1. What is a strategy?
2. Dow Theory
3. Support and resistance
4. Candlestick analysis
5. Volume
6. Momentum indicators
7. Market structure
8. Managing an open trade
9. The 90 minutes before trading

## Engineering rule

Do not claim that a lesson has been implemented merely because its title or playlist is known. Each lesson must have:
1. A source URL and title.
2. A reviewed transcript or human-reviewed notes.
3. Atomic, falsifiable rules with definitions and timeframe.
4. A deterministic implementation or an explicit reason it is discretionary.
5. Unit tests, including edge cases and no-lookahead checks.
6. Walk-forward backtest results after fees, spread and slippage.
7. Forward paper-trading results before affecting live alert scoring.

## Scanner constraints

- Universe remains active OURBIT crypto USDT-M perpetual contracts only.
- LONG and SHORT are both eligible; do not globally quarantine either side from historical outcomes alone.
- Preserve alert-only operation; never place exchange orders.
- New curriculum modules initially run in shadow mode and contribute zero score until validated.
- Keep existing strategy behavior unchanged until comparison tests show an improvement.
- No rule may use future candles, revised pivots before confirmation, or incomplete candles as confirmed evidence.
- Track results separately by side, setup, regime, timeframe and score bucket.
- Treat score as a ranking metric, never as win probability.

## Existing reusable analysis

The repository already has OHLCV heuristics for candle patterns, liquidity sweeps, FVG, candle-based order-block proxies, volume/OBV/CMF and market regime in `advanced_analysis.py`. These should be audited against the lessons rather than duplicated. An order-block proxy must never be described as verified institutional order flow.

## Acceptance criteria

- All 97 lesson entries inventoried with stable source links and extraction status.
- Nine strategy-series lessons separately mapped.
- Every implemented rule linked to a source lesson and test.
- Unit and integration tests pass.
- No-lookahead walk-forward backtest includes realistic costs and reports LONG/SHORT separately.
- New modules remain shadow-only until they beat the baseline out of sample.
- Existing LONG/SHORT delivery configuration is explicitly checked before release.

## Current limitations

This initial commit records the verified course structure and safe integration process. It does not contain transcripts for all 97 lessons, and therefore does not pretend that their full contents have already been encoded. Lesson transcripts/notes must be reviewed before claiming full educational coverage.


## First-pass implementation audit (2026-12-17)

The nine public strategy-series topics have now been mapped to existing scanner
functions in `tradecitypro_knowledge.py`, with tests that verify the mapping:
- Strategy definition: current setup analysis and sendability threshold.
- Dow Theory: confirmed swing trend, multi-timeframe Dow score and HTF gate.
- Support/resistance: clustered pivots, close-confirmed breakout/retest and structural targets.
- Candlesticks: confirmed candle-pattern heuristics and EMA reclaim triggers.
- Volume: relative volume, OBV/CMF context and the setup volume check.
- Momentum: RSI, ADX and rolling VWAP.
- Market structure: HH/HL vs LH/LL, liquidity sweep and FVG context.
- Trade management: structure/ATR stop and structure-aware targets.
- Pre-trade routine: BTC 4h bias, higher-timeframe validation and closed-candle data retrieval.

This is a topic-to-code coverage map, not a transcript-derived reproduction of
the instructor's exact strategy. The repository already contains much of this
technical-analysis machinery. The next required input for faithful extraction
is the actual lesson text/captions, because public playlist metadata and titles
do not reveal precise thresholds, exceptions, examples or discretionary rules.
No guessed thresholds have been attributed to the instructor or activated.
