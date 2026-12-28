# BARD_USDT LONG signal review

- Review date: 2026-12-28 (Tehran time)
- Side / symbol: LONG / BARD_USDT
- Signal grade: C; internal quality score: 63/100
- Entry type reported: MARKET at 0.09068
- Stop: 0.08724375
- TP1: 0.095243036 (1.33R)
- TP2: 0.099270625 (2.50R)
- Weighted net R:R: 1.87
- Context: transition regime, ADX 18.7, RSI 66.8, 15m Dow bearish, 1h Dow bullish, 4h mixed, BTC neutral.
- Positive evidence: bullish engulfing, bullish FVG and OB proxy, relative volume about 6.52x, bullish OBV, positive CMF, successful 1h retest.
- Main caution: 4h resistance at 0.09561 is close to TP1; 15m structure conflicts with the LONG direction.

## Interpretation

This is a research case, not a confirmed executed trade. No actual fill or TP/SL outcome was supplied, so it must not be added to realized-performance calibration as a win or loss. Existing signal outcome tracking should be used if the signal was delivered by the bot.

## Scanner change prompted by this case

The EMA20 LIMIT candidate window was widened from 0.25-0.80 ATR to 0.10-1.00 ATR, while retaining correct-side and VWAP-alignment checks. When no LIMIT candidate qualifies, the MARKET explanation now includes the EMA rejection reason where available. This broadens reasonable pullback coverage and makes execution decisions more auditable; it does not force a LIMIT order or guarantee a fill.

## Follow-up validation

Run `python -m unittest discover -s tests`. Compare MARKET/LIMIT selection and paper outcomes over a sufficiently large sample before changing the quality thresholds or treating the new window as superior.
