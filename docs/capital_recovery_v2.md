# V2 capital recovery guard

## Purpose

The capital guard reports the net-R multiple a future trade would need to
recover the current equity drawdown. It is integrated into the portfolio replay
and does not read or modify legacy scanner state.

## Rules

- Risk is a fixed fraction of current equity, subject to a hard cap.
- A loss never increases the next trade's risk fraction.
- The recovery requirement is informational: drawdown in USDT divided by the
  next trade's planned risk in USDT.
- Position sizing continues to respect the portfolio's leverage and margin
  budget.
- This is not a promise that one winner can recover a loss streak. A setup must
  independently justify its target; the engine must not manufacture an
  unrealistic target multiple to force recovery.

## Example

After fourteen losses of 1 USDT each from a 100 USDT starting balance, equity
is 86 USDT. At 1% risk of current equity, the next planned risk is 0.86 USDT.
The next winner would need about 16.28 net R to recover the 14 USDT drawdown
in one trade. A 2R winner would not do that. The guard reports the requirement
instead of escalating risk or leverage.

## Consecutive-loss scenarios

With 1% risk of current equity and each loss equal to the full planned risk,
the modeled recovery requirement evolves as follows:

| Consecutive losses | Equity after losses | Drawdown | Next planned risk | Net R needed to recover |
|---:|---:|---:|---:|---:|
| 5 | 95.10 USDT | 4.90 USDT | 0.95 USDT | 5.15R |
| 10 | 90.44 USDT | 9.56 USDT | 0.90 USDT | 10.57R |
| 14 | 86.87 USDT | 13.13 USDT | 0.87 USDT | 15.11R |

A 2R winner after the 14-loss sequence reduces the drawdown but does not
restore the account to its prior peak. These are deterministic arithmetic
scenarios, not estimates of the strategy's actual losing-streak frequency.

## Safety and scope

Research/backtest only. This module does not place orders, enable automated
trading, or change the production scanner. It must be validated over multiple
independent market windows before any production consideration.


## Bootstrap risk-path analysis

The new `bootstrap_equity_paths` helper resamples a supplied set of completed
net-R outcomes with replacement, applies fixed-fraction compounding, and
reports median and 5th/95th percentile final equity, median and 95th percentile
maximum drawdown, and the fraction of paths reaching a configurable ruin
threshold. A fixed seed makes runs reproducible.

This analysis must use a sufficiently large, out-of-sample set of actual V2
trade outcomes before interpreting its statistics. It is not valid to feed it
hand-picked or legacy trade outcomes. Bootstrap resampling also assumes
exchangeable observations and does not model regime shifts or serial
correlation, so its outputs are sensitivity estimates rather than forecasts.
