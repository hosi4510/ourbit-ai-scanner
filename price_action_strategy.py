"""Indicator-free price-action strategy v2 for OURBIT USDT-M perpetuals.

Signals are based on confirmed liquidity sweeps/reclaims and breakout-retests.
All inputs must be closed, chronologically ordered OHLCV candles.
"""
from __future__ import annotations

from typing import Any


def _valid(c: dict[str, Any]) -> bool:
    try:
        o, h, low, close = (float(c[k]) for k in ("open", "high", "low", "close"))
        return low > 0 and h >= max(o, close) and low <= min(o, close)
    except (KeyError, TypeError, ValueError):
        return False


def _body_ratio(c: dict[str, Any]) -> float:
    span = max(float(c["high"]) - float(c["low"]), 1e-12)
    return abs(float(c["close"]) - float(c["open"])) / span


def _close_location(c: dict[str, Any]) -> float:
    span = max(float(c["high"]) - float(c["low"]), 1e-12)
    return (float(c["close"]) - float(c["low"])) / span


def _swing_bias(candles: list[dict[str, Any]]) -> str:
    """Use two confirmed, non-overlapping price ranges, not moving averages."""
    if len(candles) < 12:
        return "mixed"
    a, b = candles[-12:-6], candles[-6:]
    ah, bh = max(x["high"] for x in a), max(x["high"] for x in b)
    al, bl = min(x["low"] for x in a), min(x["low"] for x in b)
    if bh > ah and bl > al:
        return "bullish"
    if bh < ah and bl < al:
        return "bearish"
    return "mixed"


def _sweep_setup(candles: list[dict[str, Any]], side: str, lookback: int = 20):
    """Find a sweep, close back through the level, then a later confirmation."""
    if len(candles) < lookback + 3:
        return None
    # Search recent completed bars, leaving at least one later confirmation bar.
    for i in range(len(candles) - 2, max(lookback, len(candles) - 7) - 1, -1):
        prior = candles[i-lookback:i]
        swept = candles[i]
        confirm = candles[i+1]
        if side == "LONG":
            level = min(x["low"] for x in prior)
            reclaimed = swept["low"] < level and swept["close"] > level
            confirmed = (confirm["close"] > swept["high"]
                         and confirm["close"] > confirm["open"]
                         and _close_location(confirm) >= 0.60)
            if reclaimed and confirmed:
                return {"level": level, "sweep_extreme": swept["low"],
                        "confirmation_close": confirm["close"]}
        else:
            level = max(x["high"] for x in prior)
            reclaimed = swept["high"] > level and swept["close"] < level
            confirmed = (confirm["close"] < swept["low"]
                         and confirm["close"] < confirm["open"]
                         and _close_location(confirm) <= 0.40)
            if reclaimed and confirmed:
                return {"level": level, "sweep_extreme": swept["high"],
                        "confirmation_close": confirm["close"]}
    return None


def _breakout_retest(candles: list[dict[str, Any]], side: str, lookback: int = 20):
    if len(candles) < lookback + 2:
        return None
    # Search recent breakout bars with a subsequent completed retest bar.
    for i in range(len(candles) - 2, max(lookback, len(candles) - 7) - 1, -1):
        prior = candles[i-lookback:i]
        breakout, retest = candles[i], candles[i+1]
        if side == "LONG":
            level = max(x["high"] for x in prior)
            broke = breakout["close"] > level and _body_ratio(breakout) >= 0.45
            held = retest["low"] <= level * 1.003 and retest["close"] > level
            confirmed = retest["close"] > retest["open"]
        else:
            level = min(x["low"] for x in prior)
            broke = breakout["close"] < level and _body_ratio(breakout) >= 0.45
            held = retest["high"] >= level * 0.997 and retest["close"] < level
            confirmed = retest["close"] < retest["open"]
        if broke and held and confirmed:
            return {"level": level, "breakout_close": breakout["close"],
                    "retest_close": retest["close"]}
    return None


def evaluate_price_action(m15: list[dict[str, Any]],
                          h1: list[dict[str, Any]] | None = None) -> dict[str, Any] | None:
    """Return best LONG/SHORT setup or None; no indicators are used.

    A setup needs a confirmed 15m liquidity sweep/reclaim or breakout/retest,
    a non-opposing 1h swing structure, a nearby invalidation point and a
    minimum 1.5R structural reward opportunity (checked by the caller).
    """
    if len(m15) < 25 or not all(_valid(c) for c in m15[-25:]):
        return None
    h1 = h1 or []
    h1_bias = _swing_bias(h1) if len(h1) >= 12 else "mixed"
    candidates = []
    for side in ("LONG", "SHORT"):
        sweep = _sweep_setup(m15, side)
        retest = _breakout_retest(m15, side)
        if not sweep and not retest:
            continue
        if side == "LONG" and h1_bias == "bearish":
            continue
        if side == "SHORT" and h1_bias == "bullish":
            continue
        kind = "LIQUIDITY_SWEEP_RECLAIM" if sweep else "BREAKOUT_RETEST"
        evidence = sweep or retest
        current = m15[-1]
        # Invalidation is beyond the actual sweep/retest structure, not a fixed
        # indicator distance. Caller must reject non-positive or oversized risk.
        stop = (min(float(evidence.get("sweep_extreme", evidence.get("level"))),
                    float(current["low"])) if side == "LONG" else
                max(float(evidence.get("sweep_extreme", evidence.get("level"))),
                    float(current["high"])))
        score = 70 + (8 if h1_bias == ("bullish" if side == "LONG" else "bearish") else 0)
        score += 5 if sweep else 0
        candidates.append({
            "side": side, "setup_type": kind, "score": min(score, 90),
            "level": float(evidence["level"]), "stop_reference": stop,
            "higher_timeframe_structure": h1_bias, "evidence": evidence,
            "method": "closed-candle price action; no MA/RSI/MACD/ADX/VWAP",
        })
    if not candidates:
        return None
    return max(candidates, key=lambda x: x["score"])
