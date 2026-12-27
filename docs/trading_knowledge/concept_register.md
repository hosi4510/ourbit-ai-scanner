# Research concept register

This register turns established trading literature and market mechanics into falsifiable OURBIT-specific research tasks. A concept is not approved merely because it appears in a textbook or is popular among traders.

## Status definitions

- **Research:** definition and evidence gathering are underway; no live effect.
- **Shadow:** computed/logged alongside current logic but cannot change alerts.
- **Accepted:** predeclared out-of-sample and risk gates passed; human-reviewed PR promotes it.
- **Rejected:** no incremental value, unstable, unsafe, or not measurable with available data.

## Priority research cards

### R-001 — LONG/SHORT outcome asymmetry

- **Status:** Research
- **Priority:** Critical
- **Sources:** Ernest P. Chan, *Quantitative Trading*; David Aronson, *Evidence-Based Technical Analysis*; Bailey et al., *The Probability of Backtest Overfitting*.
- **Observation:** the 2026-12-27 signal-path snapshot contains 78 scored LONG records (mean -0.1358R) and 116 scored SHORT records (mean -0.7113R), with 66 unscored SHORT records. See [baseline](baseline_2026-12-27.md).
- **Hypothesis:** a subset of current SHORT setups may have materially worse net expectancy due to regime, entry timing, trend conflict, liquidity, or asymmetric execution costs.
- **Null:** after controlling for sample completeness and market regime, no stable SHORT-specific weakness remains.
- **Test:** rebuild side-specific cohorts; report scored coverage, expectancy, uncertainty, drawdown and missed winners; test one candidate explanation at a time using chronological walk-forward splits.
- **Guardrail:** do not blanket-disable SHORT or loosen LONG filters based on this descriptive snapshot.

### R-002 — Position sizing and contract mechanics

- **Status:** Research
- **Priority:** Critical
- **Sources:** CME Group, *Proper Position Size*; OURBIT current contract specifications, fees, funding and risk-limit documentation; Van K. Tharp, *Trade Your Way to Financial Freedom*.
- **Hypothesis:** risk sizing remains within the intended loss budget after contract multiplier, tick/lot rounding, fees, funding, spread, slippage and exchange liquidation mechanics are included.
- **Test:** independently recompute position quantity, notional, margin, leverage, stop loss, costs and liquidation buffer for representative USDT-M contracts; property-test edge cases and compare to exchange calculators/specifications.
- **Guardrail:** current displayed leverage/margin are estimates. Do not claim exact liquidation safety without contract-specific verified inputs.

### R-003 — Score calibration and expectancy

- **Status:** Research
- **Priority:** High
- **Sources:** Chan, *Quantitative Trading*; Aronson, *Evidence-Based Technical Analysis*; Bailey et al., *The Probability of Backtest Overfitting*.
- **Hypothesis:** the current heuristic score may rank outcomes consistently out of sample, or may not contain useful predictive information.
- **Test:** reliability plots and outcome distributions by predeclared score bucket; calibration only on matured, consistently labeled outcomes; chronological validation and untouched test.
- **Guardrail:** until calibrated, score remains a ranking heuristic, never a win-probability percentage.

### R-004 — Support/resistance, breakout and retest

- **Status:** Shadow / audit
- **Priority:** High
- **Sources:** Murphy, *Technical Analysis of the Financial Markets*; Lo, Mamaysky & Wang (2000), *Foundations of Technical Analysis*.
- **Hypothesis:** objectively defined, independently confirmed levels and close/retest behavior add incremental value beyond trend and momentum features.
- **Test:** freeze pivot/cluster definitions, candle-close timing and touch episodes; run ablations against the current baseline; evaluate LONG/SHORT and 15m/1h/4h separately.
- **Guardrail:** avoid counting repeated candles within one visit as independent touches; no visual/manual labels in automated evaluation.

### R-005 — Volume, VWAP, OBV, CMF and indicator redundancy

- **Status:** Research
- **Priority:** High
- **Sources:** Murphy; Harris, *Trading and Exchanges*; Chan, *Quantitative Trading*.
- **Hypothesis:** volume/flow features add information not already captured by price trend, volatility and each other.
- **Test:** correlation and ablation by regime, symbol liquidity and direction; normalize by symbol/time-of-day where data supports it.
- **Guardrail:** do not count several correlated indicators as independent votes.

### R-006 — Liquidity sweep, FVG and order-block proxies

- **Status:** Research
- **Priority:** Medium
- **Sources:** Harris for market microstructure; primary exchange trade/order-book data where available; practitioner descriptions only as hypothesis generators.
- **Hypothesis:** explicit OHLCV definitions may help characterize reversals or imbalance, but the current candle proxies may not represent actual order flow or institutional positioning.
- **Test:** compare each feature separately against simple price/volume baselines; require out-of-sample incremental value.
- **Guardrail:** label these as OHLCV proxies. Never claim to detect hidden institutional orders from candles alone.

### R-007 — Execution realism and alert latency

- **Status:** Research
- **Priority:** High
- **Sources:** Harris, *Trading and Exchanges*; official OURBIT order, fee, funding and mark-price documentation.
- **Hypothesis:** spread, slippage, funding, mark/last-price differences and delayed GitHub Actions runs materially change realized trade-path outcomes.
- **Test:** timestamp signal, ticker, alert and outcome events; stress execution costs; distinguish reference-price outcomes from verified fills.
- **Guardrail:** a 5-minute cron is not a real-time execution guarantee.

### R-008 — Regime-aware stops and targets

- **Status:** Research
- **Priority:** High
- **Sources:** Chan; Tharp; CME risk-management education.
- **Hypothesis:** structural stops and target-room constraints behave differently in trending, ranging and high-volatility regimes.
- **Test:** segment MAE/MFE, stop distance in ATR, time-to-stop, target attainment and net R by regime and side; evaluate alternatives with walk-forward testing.
- **Guardrail:** no stop/target multiplier changes from a handful of recent examples.

## Promotion checklist

A candidate may affect live alert eligibility or score only after:
1. exact algorithmic definition and unit tests;
2. no-lookahead and data-quality checks;
3. baseline and ablation comparison;
4. chronological validation plus untouched out-of-sample test;
5. realistic cost and execution assumptions;
6. LONG/SHORT and regime-specific results with sample sizes and uncertainty;
7. shadow monitoring and human-reviewed promotion PR.
