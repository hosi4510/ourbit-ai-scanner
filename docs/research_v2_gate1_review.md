# OURBIT V2 Gate 1 Review

Date: 2027-01-01
Branch: research/price-action-genesis
Commit under review: 25eefe2bce118b8e7be5699b9d2ada02f23bf759
Fresh-data workflow run: 53035246064

## Validation status

- Python compile and complete unittest suite: PASS.
- Fresh public market snapshot collection: PASS.
- Replay on the fresh snapshot: PASS.
- Scanner workflow syntax and unit-test job: PASS.
- Scanner execution and state-save steps: SKIPPED in the PR workflow. No Telegram delivery was attempted or verified.
- Main branch was not changed. PR #68 remains a draft.
- Automated trading remains disabled.

## Snapshot and replay

- 30 OURBIT USDT-M symbols.
- 60 series: 15m and 1h.
- 240 closed candles requested per series.
- 89 setup plans: 52 LONG and 37 SHORT.
- 42 simulated fills; 47 capacity rejections.
- 23 wins and 19 losses; 54.76% win rate.
- Simulated equity: 100.00 to 107.74 USDT (+7.74%).
- Maximum simulated drawdown: 4.31%.
- Peak simulated margin: 21.18 USDT.

### Side and timeframe observations

- LONG: 29 fills, 48.28% win rate, +3.88 USDT.
- SHORT: 13 fills, 69.23% win rate, +3.87 USDT.
- 15m: 10 fills, 70.00% win rate, +5.58 USDT.
- 1h: 32 fills, 50.00% win rate, +2.16 USDT.

### Doubled-cost sensitivity

When fee, spread and slippage assumptions are doubled:
- Simulated equity ends at 105.59 USDT (+5.59%).
- Win rate falls to 52.38%.
- Maximum drawdown rises to 4.69%.

## Interpretation and decision

This is a positive engineering/research checkpoint, not evidence of a profitable live strategy. The sample is small and limited to one snapshot. The 47 capacity rejections create selection effects, the replay uses a simplified market-entry assumption, and funding, partial fills, queue position and maker/taker differences are not fully modeled. The bootstrap is IID and cannot model serial dependence or regime changes.

**Gate 1: PASS for continued isolated research only. NOT APPROVED for main-branch integration or real Telegram signal publication.**

## Required next gates

1. Expand the historical sample and use chronological, non-overlapping train/validation/test periods.
2. Add walk-forward evaluation and regime/side/timeframe breakdowns.
3. Model limit-order fill probability, expiry, missed fills and execution costs.
4. Run forward paper-only candidates with duplicate suppression and auditable outcomes.
5. Only after independent validation, connect Telegram in explicitly labeled paper-alert mode. Keep exchange order execution disabled.
