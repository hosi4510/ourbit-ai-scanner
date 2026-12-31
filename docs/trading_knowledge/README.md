# OURBIT Trading Knowledge System

**Status:** Foundation / research governance (Phase 1)  
**Scope:** OURBIT USDT-M perpetual crypto contracts only  
**Execution:** Alert-only. This knowledge layer does not place or manage exchange orders.

## Purpose

Build a traceable, testable body of trading knowledge that informs the scanner without turning books, popular trading claims, or indicator folklore into unverified rules.

This is **not model fine-tuning** and does not mean the Python scanner has absorbed entire books. It is a maintained research library whose concepts are summarized, mapped to measurable hypotheses, tested against historical data, and only then considered for implementation.

## Non-negotiable principles

1. **Evidence before code.** Every proposed rule needs a source, a falsifiable hypothesis, a precise definition, and an evaluation plan.
2. **No look-ahead.** A feature at decision time may use only data actually available then. Higher-timeframe candles must be closed unless a live/incomplete-candle rule is explicitly tested.
3. **Costs matter.** Include applicable maker/taker fees, spread, slippage, funding, and realistic stop/target execution assumptions.
4. **Out-of-sample first.** Separate development, validation, and untouched test periods; use walk-forward evaluation. Record the number of variants tried to reduce backtest-selection bias.
5. **No magic scores.** A quality score is not a win probability unless calibrated and validated as one. Report expectancy, uncertainty, sample size, drawdown, and side-specific results.
6. **No indicator voting-count illusion.** Correlated indicators may describe the same underlying price/volume behavior. Group evidence by independent information families.
7. **Symmetry is a hypothesis, not an assumption.** LONG and SHORT rules and performance are evaluated separately.
8. **Missing data stays missing.** Never invent funding, order-book, open-interest, or market-microstructure values.
9. **No automatic promotion.** Research rules remain shadow-only until tests pass and a reviewed pull request explicitly promotes them.
10. **Protect the user's capital.** This project is alert-only; position sizing, liquidation, fees, and leverage remain estimates and must be checked at the exchange.

## Evidence hierarchy

- **Tier A — Primary/academic:** peer-reviewed research, working papers from established research institutions, official exchange contract specifications and fee/risk documentation.
- **Tier B — Established technical references:** recognized textbooks and professional education from reputable market institutions. Useful for definitions and hypotheses, not proof of profitability.
- **Tier C — Practitioner claims:** trading blogs, social media, vendor material, anecdotal strategies. May generate hypotheses but cannot justify a production rule alone.

If sources conflict, prefer current official contract specifications for exchange mechanics and stronger empirical research for statistical claims. Record publication date and retrieval date.

## Research card required for every concept

Each concept must have:
- concept ID, plain-language definition, direction(s), timeframe(s)
- source(s) and evidence tier
- exact algorithmic definition, including parameters and candle-close timing
- expected market mechanism and competing explanations
- hypothesis and null hypothesis
- data requirements and missing-data behavior
- leakage/look-ahead risks
- transaction-cost assumptions
- baseline comparison and ablation test
- in-sample, validation, out-of-sample and walk-forward results
- LONG/SHORT results, sample size, expectancy in R, profit factor, drawdown, confidence interval
- decision status: research, shadow, accepted, or rejected
- code version, test coverage, reviewer and date

## Initial curriculum

1. **Market mechanics:** USDT-M perpetuals, mark/fair price, index price, funding, fee schedule, contract multiplier, tick/lot size, risk tiers and liquidation.
2. **Price and market structure:** trend, swing points, support/resistance, breakout, retest, failed breakout, range and regime transitions.
3. **Volume and participation:** relative volume, volume profile concepts, OBV/CMF limitations, liquidity, spread and order-book caveats.
4. **Momentum and volatility:** RSI, ADX, ATR, volatility clustering, regime-aware thresholds.
5. **Trade construction:** entry location, structural stop, target room, R-multiples, sizing and portfolio-level concurrent exposure.
6. **Behavioral and statistical discipline:** expectancy, selection bias, multiple testing, overfitting, survivorship bias, non-stationarity and uncertainty.
7. **Validation engineering:** event-driven simulation, intrabar ambiguity, walk-forward, ablation, shadow monitoring and drift checks.

## Repository map

- [Source register](sources.md): books, academic research and official OURBIT references.
- [Research concept register](concept_register.md): prioritized, falsifiable OURBIT research cards.
- [Historical signal-path baseline](baseline_2026-12-27.md): directional outcome completeness and diagnostic snapshot.
- [Research protocol](research_protocol.md): how an idea moves from reading to production.
- [Implementation roadmap](roadmap.md): staged work and acceptance gates.
- [Technical audit findings](audit_findings.md): verified data-quality, entry, outcome-tracking and scheduling findings.
- [Evidence-based trading curriculum](evidence_based_curriculum.md): market structure, mechanics, indicators, execution, risk, statistics and prioritized experiments.

## Current baseline observations

The existing scanner is a deterministic, rule-based alert system, not an AI model. It already contains multi-timeframe structure, S/R and breakout logic, technical indicators, OHLCV-derived pattern heuristics, score adjustments, and signal outcome tracking. These are useful starting components, not proof of edge.

The reporting layer now includes a Wilson 95% confidence interval for the positive-net-R rate, average win/loss in R and payoff ratio; these are descriptive statistics and do not alter signal decisions. The 2026-12-27 ledger snapshot contains 266 closed signal-path records, of which 194 have a finite estimated R and 72 are unscored. The scored LONG and SHORT cohorts both have negative mean estimated R; the SHORT cohort is materially weaker and has much lower outcome completeness. See the baseline report for caveats. This is a research priority, not an instruction to disable a side or change live rules.

## Copyright and source handling

Do not copy or store full copyrighted books. Store bibliographic metadata, links, short original summaries, page/chapter references where lawfully available, and OURBIT-specific implementation hypotheses written in our own words. Never present a book's claim as empirical proof without testing.
