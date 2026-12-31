# Genetic strategy research lab

This component is isolated from live alerts and order execution.

## Existing OURBIT data adapter

`record_to_row` maps existing `performance.json` records into causal entry features:
raw quality score, weighted R:R, relative volume, aligned timeframe count, structure
alignment and a confirmed breakout/retest state. The realized `estimated_r` is used
only as the outcome label, never as an entry filter.

## Critical limitation of current outcomes

The current scanner labels these records `tracking_type=signal_path_only` and
`execution_status=not_verified`. They are reconstructed signal-path outcomes, not
verified exchange fills. They can support preliminary research, but they cannot prove
realized trading performance. Fees, slippage, funding, limit-order non-fills and
intrabar ambiguity must be modelled conservatively. Do not mix verified and
unverified outcomes.

## Validation

The genetic search evolves on chronological training data, chooses candidates on a
later validation partition, and reports an untouched test partition. The expanding
walk-forward routine then fits on past records and scores later unseen chunks.
Metrics are reported overall and separately for LONG and SHORT. Small side-specific
samples are marked insufficient rather than interpreted as evidence.

## Promotion gate

Do not enable evolved filters in production until the strategy passes multiple
walk-forward folds, has adequate samples on both sides, positive net expectancy
after realistic costs, controlled drawdown and stable results across market regimes.
Then run a forward shadow/paper period. No automatic main-branch promotion.
