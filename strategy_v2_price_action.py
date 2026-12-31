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
    range_lookback: int = 20
    structure_lookback: int = 8
    sweep_buffer_fraction: float = 0.0005
    displacement_body_multiple: float = 1.25
    max_sweep_age: int = 4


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


def _valid(c: Mapping[str, float]) -> bool:
    try:
        o, h, l, close = (float(c[k]) for k in ("open", "high", "low", "close"))
        return all(map(_finite_positive, (o, h, l, close))) and h >= max(o, l, close) and l <= min(o, h, close)
    except (KeyError, TypeError, ValueError):
        return False


def _finite_positive(x: float) -> bool:
    return x > 0 and x < float("inf")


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
    """Detect the most recent completed sweep -> reclaim -> displacement -> structure shift."""
    n = len(candles)
    minimum = max(config.range_lookback + 2, config.structure_lookback + 3, 5)
    if n < minimum or any(not _valid(c) for c in candles):
        return None
    if config.range_lookback < 2 or config.structure_lookback < 2 or config.max_sweep_age < 1:
        return None

    last = n - 1
    # Sweep must occur on a completed candle no older than max_sweep_age.
    for sweep_i in range(last, max(-1, last - config.max_sweep_age - 1), -1):
        start = max(0, sweep_i - config.range_lookback)
        prior = candles[start:sweep_i]
        if len(prior) < config.range_lookback:
            continue
        prior_low = min(float(c["low"]) for c in prior)
        prior_high = max(float(c["high"]) for c in prior)
        sweep = candles[sweep_i]
        body = abs(float(sweep["close"]) - float(sweep["open"]))
        preceding = candles[max(0, sweep_i - 5):sweep_i]
        avg_body = sum(abs(float(c["close"]) - float(c["open"])) for c in preceding) / max(1, len(preceding))

        if float(sweep["low"]) < prior_low * (1 - config.sweep_buffer_fraction) and float(sweep["close"]) > prior_low:
            side: Side = "LONG"
            extreme, level = float(sweep["low"]), prior_low
            # A later bullish candle must displace and close above prior local highs.
            for j in range(sweep_i + 1, last + 1):
                structure = max(float(c["high"]) for c in candles[max(0, j-config.structure_lookback):j])
                c = candles[j]
                bullish = float(c["close"]) > float(c["open"])
                displaced = abs(float(c["close"]) - float(c["open"])) >= max(avg_body * config.displacement_body_multiple, 1e-12)
                if bullish and displaced and float(c["close"]) > structure:
                    lo, hi = _fvg(candles, j, side)
                    score = 60 + (15 if lo is not None else 0) + (10 if j == last else 0)
                    return Setup(side, sweep_i, level, extreme, structure, j, lo, hi, min(score, 85))

        if float(sweep["high"]) > prior_high * (1 + config.sweep_buffer_fraction) and float(sweep["close"]) < prior_high:
            side = "SHORT"
            extreme, level = float(sweep["high"]), prior_high
            for j in range(sweep_i + 1, last + 1):
                structure = min(float(c["low"]) for c in candles[max(0, j-config.structure_lookback):j])
                c = candles[j]
                bearish = float(c["close"]) < float(c["open"])
                displaced = abs(float(c["close"]) - float(c["open"])) >= max(avg_body * config.displacement_body_multiple, 1e-12)
                if bearish and displaced and float(c["close"]) < structure:
                    lo, hi = _fvg(candles, j, side)
                    score = 60 + (15 if lo is not None else 0) + (10 if j == last else 0)
                    return Setup(side, sweep_i, level, extreme, structure, j, lo, hi, min(score, 85))
    return None
