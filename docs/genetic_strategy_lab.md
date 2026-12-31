# Genetic strategy research lab

This module is an isolated research component, not a live signal generator. It evolves
entry filters for precomputed OURBIT setup records. It does not train a neural network,
read books, or prove a strategy is profitable.

## Input contract

Provide chronological records with these fields:
- `side`: LONG or SHORT
- `setup_score`, `net_rr`, `relative_volume`, `entry_quality`
- `structure_aligned`, `confirmed_trigger`
- `net_r`: realized outcome after exit, net of fees, spread, slippage and funding

All features must be computed only from information available at the entry timestamp.
The realized `net_r` is an outcome label and must never be used as an entry feature.
Records must include both sides and be ordered oldest to newest.

## Evolution and validation

A genetic population mutates and crosses six entry-filter genes. Fitness combines
expectancy in R, capped profit factor and drawdown. The chronological data is split
60% train, 20% validation and 20% untouched test. Evolution uses train only;
validation chooses the champion; test is reported once and never selects genes.
The module is deterministic for a fixed seed.

## Promotion gate

Do not connect evolved rules to Telegram production alerts based on one split.
Require multiple rolling walk-forward folds, adequate trade counts for LONG and SHORT
separately, positive net expectancy after realistic costs, controlled drawdown,
stability across market regimes, and a forward shadow/paper period. Record all tested
variants to monitor multiple-testing bias. No automatic main-branch promotion.

## Example

```python
from strategy_evolution import evolve_strategy

result = evolve_strategy(records, generations=24, population_size=36)
print(result["genes"], result["train"], result["validation"], result["test"])
```
