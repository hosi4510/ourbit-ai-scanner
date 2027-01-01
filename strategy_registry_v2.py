"""Isolated multi-strategy research registry for OURBIT V2.

This module evaluates independent setup detectors on chronologically ordered,
completed OHLCV candles. It does not aggregate votes into a trade, size a
position, send alerts, or execute orders. Callers must exclude the live candle.
"""
from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Any, Mapping, Sequence

from strategy_v2_price_action import StrategyConfig, detect_setup


@dataclass(frozen=True)
class StrategyVote:
    strategy_id: str
    side: str
    score: int
    stop_reference: float
    evidence: Mapping[str, Any]


def _number(candle: Mapping[str, Any], key: str) -> float | None:
    try:
        value = float(candle[key])
    except (KeyError, TypeError, ValueError):
        return None
    return value if math.isfinite(value) else None


def _valid_candles(candles: Sequence[Mapping[str, Any]]) -> bool:
    for candle in candles:
        values = {key: _number(candle, key) for key in ("open", "high", "low", "close")}
        if any(value is None or value <= 0 for value in values.values()):
            return False
        o, h, low, close = (values[key] for key in ("open", "high", "low", "close"))
        if h < max(o, low, close) or low > min(o, h, close):
            return False
    return True


def liquidity_sweep_vote(
    candles: Sequence[Mapping[str, Any]],
    config: StrategyConfig = StrategyConfig(),
) -> StrategyVote | None:
    """Adapt the existing V2 sweep/reclaim/displacement/BOS detector."""
    if not _valid_candles(candles):
        return None
    setup = detect_setup(candles, config)
    if setup is None:
        return None
    return StrategyVote(
        strategy_id="liquidity_sweep_structure_shift",
        side=setup.side,
        score=setup.score,
        stop_reference=setup.sweep_extreme,
        evidence={
            "sweep_index": setup.sweep_index,
            "sweep_level": setup.sweep_level,
            "structure_level": setup.structure_level,
            "displacement_index": setup.displacement_index,
            "fvg_low": setup.fvg_low,
            "fvg_high": setup.fvg_high,
        },
    )


def breakout_retest_vote(
    candles: Sequence[Mapping[str, Any]],
    *,
    lookback: int = 20,
    retest_tolerance: float = 0.003,
    min_breakout_body_ratio: float = 0.45,
) -> StrategyVote | None:
    """Detect a completed range breakout followed by a completed retest.

    The breakout is the penultimate candle and the retest is the final candle.
    The reference range ends before the breakout candle, preventing lookahead.
    """
    if lookback < 5 or retest_tolerance < 0 or not 0 < min_breakout_body_ratio <= 1:
        raise ValueError("Invalid breakout-retest configuration")
    if len(candles) < lookback + 2 or not _valid_candles(candles):
        return None

    prior = candles[-lookback - 2:-2]
    breakout, retest = candles[-2], candles[-1]
    prior_high = max(float(c["high"]) for c in prior)
    prior_low = min(float(c["low"]) for c in prior)

    breakout_span = max(float(breakout["high"]) - float(breakout["low"]), 1e-12)
    body_ratio = abs(float(breakout["close"]) - float(breakout["open"])) / breakout_span
    if body_ratio < min_breakout_body_ratio:
        return None

    retest_span = max(float(retest["high"]) - float(retest["low"]), 1e-12)
    close_location = (float(retest["close"]) - float(retest["low"])) / retest_span

    if (float(breakout["close"]) > prior_high
            and float(breakout["close"]) > float(breakout["open"])
            and float(retest["low"]) <= prior_high * (1 + retest_tolerance)
            and float(retest["close"]) > prior_high
            and float(retest["close"]) > float(retest["open"])):
        score = 65 + (10 if body_ratio >= 0.60 else 0) + (5 if close_location >= 0.70 else 0)
        return StrategyVote(
            strategy_id="breakout_retest",
            side="LONG",
            score=min(score, 80),
            stop_reference=min(float(retest["low"]), prior_high),
            evidence={"level": prior_high, "breakout_body_ratio": body_ratio,
                      "retest_close_location": close_location},
        )

    if (float(breakout["close"]) < prior_low
            and float(breakout["close"]) < float(breakout["open"])
            and float(retest["high"]) >= prior_low * (1 - retest_tolerance)
            and float(retest["close"]) < prior_low
            and float(retest["close"]) < float(retest["open"])):
        score = 65 + (10 if body_ratio >= 0.60 else 0) + (5 if close_location <= 0.30 else 0)
        return StrategyVote(
            strategy_id="breakout_retest",
            side="SHORT",
            score=min(score, 80),
            stop_reference=max(float(retest["high"]), prior_low),
            evidence={"level": prior_low, "breakout_body_ratio": body_ratio,
                      "retest_close_location": close_location},
        )
    return None



def _ema(values: Sequence[float], period: int) -> list[float]:
    """Return a causal EMA series; each point uses current and earlier values only."""
    if period < 2:
        raise ValueError("EMA period must be at least 2")
    alpha = 2.0 / (period + 1)
    result = []
    current = float(values[0])
    for value in values:
        current = alpha * float(value) + (1.0 - alpha) * current
        result.append(current)
    return result


def trend_pullback_vote(
    candles: Sequence[Mapping[str, Any]],
    *,
    fast_period: int = 20,
    slow_period: int = 50,
    pullback_tolerance: float = 0.004,
) -> StrategyVote | None:
    """Detect a pullback/reclaim in an established EMA trend.

    The latest completed candle must reclaim the fast EMA after the previous
    candle tested it. The slow EMA defines trend direction. No future candles
    or external indicators are used.
    """
    if fast_period < 2 or slow_period <= fast_period or pullback_tolerance < 0:
        raise ValueError("Invalid trend-pullback configuration")
    if len(candles) < slow_period + 2 or not _valid_candles(candles):
        return None

    closes = [float(c["close"]) for c in candles]
    fast = _ema(closes, fast_period)
    slow = _ema(closes, slow_period)
    previous, latest = candles[-2], candles[-1]
    fast_now, fast_previous = fast[-1], fast[-2]
    slow_now = slow[-1]
    close = float(latest["close"])
    open_ = float(latest["open"])
    low = float(latest["low"])
    high = float(latest["high"])

    if (fast_now > slow_now and close > slow_now
            and float(previous["low"]) <= fast_previous * (1 + pullback_tolerance)
            and low <= fast_now * (1 + pullback_tolerance)
            and close > fast_now and close > open_):
        span = max(high - low, 1e-12)
        close_location = (close - low) / span
        score = 65 + (10 if close_location >= 0.70 else 0)
        return StrategyVote(
            strategy_id="ema_trend_pullback",
            side="LONG",
            score=min(score, 75),
            stop_reference=low,
            evidence={"fast_ema": fast_now, "slow_ema": slow_now,
                      "close_location": close_location},
        )

    if (fast_now < slow_now and close < slow_now
            and float(previous["high"]) >= fast_previous * (1 - pullback_tolerance)
            and high >= fast_now * (1 - pullback_tolerance)
            and close < fast_now and close < open_):
        span = max(high - low, 1e-12)
        close_location = (close - low) / span
        score = 65 + (10 if close_location <= 0.30 else 0)
        return StrategyVote(
            strategy_id="ema_trend_pullback",
            side="SHORT",
            score=min(score, 75),
            stop_reference=high,
            evidence={"fast_ema": fast_now, "slow_ema": slow_now,
                      "close_location": close_location},
        )
    return None


def evaluate_strategy_registry(
    candles: Sequence[Mapping[str, Any]],
    *,
    sweep_config: StrategyConfig = StrategyConfig(),
    breakout_lookback: int = 20,
    retest_tolerance: float = 0.003,
    trend_fast_period: int = 20,
    trend_slow_period: int = 50,
) -> list[StrategyVote]:
    """Return independent votes in stable order; never merge them into a signal."""
    votes = []
    sweep = liquidity_sweep_vote(candles, sweep_config)
    if sweep is not None:
        votes.append(sweep)
    breakout = breakout_retest_vote(
        candles, lookback=breakout_lookback, retest_tolerance=retest_tolerance
    )
    if breakout is not None:
        votes.append(breakout)
    trend = trend_pullback_vote(
        candles, fast_period=trend_fast_period, slow_period=trend_slow_period
    )
    if trend is not None:
        votes.append(trend)
    return votes
