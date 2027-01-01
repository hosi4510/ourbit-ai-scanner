"""Experimental V2 price-action setup detector.

Consumes completed OHLCV candles only. No indicators, moving averages, network calls,
legacy performance data, or order execution are used here.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Literal, Mapping, Sequence

Side = Literal["LONG", "SHORT"]


@dataclass(frozen=True)
class StrategyConfig:
    # Balanced defaults: preserve the full price-action sequence while allowing
    # enough completed candles for sweep and confirmation to develop.
    range_lookback: int = 20
    structure_lookback: int = 5
    sweep_buffer_fraction: float = 0.0001
    displacement_body_multiple: float = 1.0
    max_sweep_age: int = 12


@dataclass(frozen=True)
class Setup:
    side: Side
    sweep_index: int
    sweep_level: float
    sweep_extreme: float
    structure_level: float
    displacement_index: int
    fvg_low: float | None
    fvg_high: float | None
    score: int


def _finite_positive(x: float) -> bool:
    return x > 0 and x < float("inf")


def _valid(c: Mapping[str, float]) -> bool:
    try:
        o, h, l, close = (float(c[k]) for k in ("open", "high", "low", "close"))
        return all(map(_finite_positive, (o, h, l, close))) and h >= max(o, l, close) and l <= min(o, h, close)
    except (KeyError, TypeError, ValueError):
        return False


def _fvg(candles: Sequence[Mapping[str, float]], i: int, side: Side) -> tuple[float | None, float | None]:
    if i < 2:
        return None, None
    a, b = candles[i - 2], candles[i]
    if side == "LONG" and float(b["low"]) > float(a["high"]):
        return float(a["high"]), float(b["low"])
    if side == "SHORT" and float(b["high"]) < float(a["low"]):
        return float(b["high"]), float(a["low"])
    return None, None


def detect_setup(candles: Sequence[Mapping[str, float]], config: StrategyConfig = StrategyConfig()) -> Setup | None:
    """Detect completed liquidity sweep -> reclaim -> displacement -> structure shift."""
    n = len(candles)
    minimum = max(config.range_lookback + 2, config.structure_lookback + 3, 5)
    if n < minimum or any(not _valid(c) for c in candles):
        return None
    if (config.range_lookback < 2 or config.structure_lookback < 2
            or config.max_sweep_age < 1 or config.sweep_buffer_fraction < 0
            or config.displacement_body_multiple <= 0):
        return None

    last = n - 1
    first_sweep = max(config.range_lookback, last - config.max_sweep_age)
    for sweep_i in range(last, first_sweep - 1, -1):
        prior = candles[sweep_i - config.range_lookback:sweep_i]
        if len(prior) != config.range_lookback:
            continue
        prior_low = min(float(c["low"]) for c in prior)
        prior_high = max(float(c["high"]) for c in prior)
        sweep = candles[sweep_i]
        preceding = candles[max(0, sweep_i - 5):sweep_i]
        avg_body = sum(abs(float(c["close"]) - float(c["open"])) for c in preceding) / max(1, len(preceding))
        body_threshold = max(avg_body * config.displacement_body_multiple, 1e-12)

        # Sweep wick beyond the range, followed by a close back inside.
        if float(sweep["low"]) < prior_low * (1 - config.sweep_buffer_fraction) and float(sweep["close"]) > prior_low:
            for j in range(sweep_i + 1, last + 1):
                structure = max(float(c["high"]) for c in candles[max(0, j-config.structure_lookback):j])
                candle = candles[j]
                body = abs(float(candle["close"]) - float(candle["open"]))
                if float(candle["close"]) > float(candle["open"]) and body >= body_threshold and float(candle["close"]) > structure:
                    lo, hi = _fvg(candles, j, "LONG")
                    score = 60 + (15 if lo is not None else 0) + (10 if j == last else 0)
                    return Setup("LONG", sweep_i, prior_low, float(sweep["low"]), structure, j, lo, hi, min(score, 85))

        if float(sweep["high"]) > prior_high * (1 + config.sweep_buffer_fraction) and float(sweep["close"]) < prior_high:
            for j in range(sweep_i + 1, last + 1):
                structure = min(float(c["low"]) for c in candles[max(0, j-config.structure_lookback):j])
                candle = candles[j]
                body = abs(float(candle["close"]) - float(candle["open"]))
                if float(candle["close"]) < float(candle["open"]) and body >= body_threshold and float(candle["close"]) < structure:
                    lo, hi = _fvg(candles, j, "SHORT")
                    # Short setups receive a dedicated quality score. A bearish
                    # structure break remains the trigger, while close location,
                    # body dominance, upper-wick rejection and bearish FVG add
                    # evidence without stacking hard filters that silence scans.
                    candle_high = float(candle["high"])
                    candle_low = float(candle["low"])
                    candle_open = float(candle["open"])
                    candle_close = float(candle["close"])
                    candle_range = max(candle_high - candle_low, 1e-12)
                    close_position = (candle_close - candle_low) / candle_range
                    body_ratio = body / candle_range
                    upper_wick = candle_high - max(candle_open, candle_close)
                    score = 45
                    score += 10 if close_position <= 0.25 else 0
                    score += 10 if body_ratio >= 0.55 else 0
                    score += 10 if upper_wick >= body * 0.5 else 0
                    score += 10 if lo is not None else 0
                    score += 5 if j == last else 0
                    return Setup("SHORT", sweep_i, prior_high, float(sweep["high"]), structure, j, lo, hi, min(score, 85))
    return None
