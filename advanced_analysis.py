"""Deterministic, OHLCV-only advanced market context.

These are transparent heuristics, not claims to detect institutional orders or
predict price. Order blocks are explicitly labelled as candle-based proxies.
"""
import math


def _finite(value):
    return isinstance(value, (int, float)) and math.isfinite(float(value))


def _mean(values):
    return sum(values) / len(values) if values else 0.0


def _ema(values, period):
    if len(values) < period:
        return None
    result = _mean(values[:period])
    alpha = 2.0 / (period + 1.0)
    for value in values[period:]:
        result = alpha * value + (1.0 - alpha) * result
    return result


def _body(candle):
    return abs(candle["close"] - candle["open"])


def _range(candle):
    return max(0.0, candle["high"] - candle["low"])


def candle_pattern_analysis(candles):
    """Recognize a small set of common, close-confirmed candle patterns."""
    if len(candles) < 2:
        return {"patterns": [], "long_points": 0, "short_points": 0}
    c, p = candles[-1], candles[-2]
    span = _range(c)
    if span <= 0:
        return {"patterns": [], "long_points": 0, "short_points": 0}
    body = _body(c)
    upper = c["high"] - max(c["open"], c["close"])
    lower = min(c["open"], c["close"]) - c["low"]
    patterns, long_points, short_points = [], 0, 0

    if (c["close"] > c["open"] and p["close"] < p["open"]
            and c["open"] <= p["close"] and c["close"] >= p["open"]):
        patterns.append("engulfing_bullish")
        long_points += 3
    if (c["close"] < c["open"] and p["close"] > p["open"]
            and c["open"] >= p["close"] and c["close"] <= p["open"]):
        patterns.append("engulfing_bearish")
        short_points += 3
    if body / span <= 0.30 and lower >= body * 2 and upper <= max(body, span * 0.15):
        patterns.append("hammer_or_bullish_pin")
        long_points += 2
    if body / span <= 0.30 and upper >= body * 2 and lower <= max(body, span * 0.15):
        patterns.append("shooting_star_or_bearish_pin")
        short_points += 2
    if body / span <= 0.10:
        patterns.append("doji")
    if c["high"] < p["high"] and c["low"] > p["low"]:
        patterns.append("inside_bar")
    if c["high"] > p["high"] and c["low"] < p["low"]:
        patterns.append("outside_bar")
    return {"patterns": patterns, "long_points": long_points, "short_points": short_points}


def liquidity_sweep_analysis(candles, lookback=20):
    """Detect a wick through a prior range extreme followed by a close back inside."""
    if len(candles) < lookback + 1:
        return {"signal": "none", "long_points": 0, "short_points": 0}
    prior = candles[-lookback-1:-1]
    current = candles[-1]
    prior_high = max(c["high"] for c in prior)
    prior_low = min(c["low"] for c in prior)
    swept_low = current["low"] < prior_low and current["close"] > prior_low
    swept_high = current["high"] > prior_high and current["close"] < prior_high
    if swept_low and not swept_high:
        return {"signal": "sell_side_liquidity_sweep", "level": prior_low,
                "long_points": 4, "short_points": 0}
    if swept_high and not swept_low:
        return {"signal": "buy_side_liquidity_sweep", "level": prior_high,
                "long_points": 0, "short_points": 4}
    if swept_low and swept_high:
        return {"signal": "two_sided_sweep", "level": None,
                "long_points": 0, "short_points": 0}
    return {"signal": "none", "level": None, "long_points": 0, "short_points": 0}


def fair_value_gap_analysis(candles, max_age=12):
    """Find the latest unfilled three-candle wick gap (FVG) in recent history."""
    if len(candles) < 3:
        return {"direction": "none", "lower": None, "upper": None,
                "long_points": 0, "short_points": 0}
    start = max(2, len(candles) - max_age)
    found = None
    for i in range(start, len(candles)):
        left, middle, right = candles[i-2], candles[i-1], candles[i]
        if left["high"] < right["low"] and middle["close"] > middle["open"]:
            lower, upper, direction = left["high"], right["low"], "bullish"
        elif left["low"] > right["high"] and middle["close"] < middle["open"]:
            lower, upper, direction = right["high"], left["low"], "bearish"
        else:
            continue
        # A gap is considered mitigated when a later candle trades through it.
        later = candles[i+1:]
        if direction == "bullish":
            mitigated = any(c["low"] <= lower for c in later)
        else:
            mitigated = any(c["high"] >= upper for c in later)
        if not mitigated:
            found = {"direction": direction, "lower": lower, "upper": upper}
    if not found:
        return {"direction": "none", "lower": None, "upper": None,
                "long_points": 0, "short_points": 0}
    found["long_points"] = 2 if found["direction"] == "bullish" else 0
    found["short_points"] = 2 if found["direction"] == "bearish" else 0
    return found


def order_block_proxy_analysis(candles, lookback=30):
    """Heuristic last-opposite-candle zone before a displacement/BOS candle.

    This is not exchange order-flow data and must not be interpreted as verified
    institutional positioning.
    """
    if len(candles) < lookback + 2:
        return {"direction": "none", "lower": None, "upper": None,
                "long_points": 0, "short_points": 0}
    sample = candles[-lookback-1:]
    prior = sample[:-1]
    current = sample[-1]
    prior_high = max(c["high"] for c in prior[-lookback:])
    prior_low = min(c["low"] for c in prior[-lookback:])
    span = _range(current)
    if span <= 0:
        return {"direction": "none", "lower": None, "upper": None,
                "long_points": 0, "short_points": 0}
    displacement_up = (current["close"] > prior_high and
                       current["close"] > current["open"] and
                       _body(current) / span >= 0.60)
    displacement_down = (current["close"] < prior_low and
                         current["close"] < current["open"] and
                         _body(current) / span >= 0.60)
    if not (displacement_up or displacement_down):
        return {"direction": "none", "lower": None, "upper": None,
                "long_points": 0, "short_points": 0}
    direction = "bullish" if displacement_up else "bearish"
    for candle in reversed(prior[-8:]):
        opposite = candle["close"] < candle["open"] if displacement_up else candle["close"] > candle["open"]
        if opposite:
            return {
                "direction": direction, "lower": candle["low"], "upper": candle["high"],
                "long_points": 2 if displacement_up else 0,
                "short_points": 2 if displacement_down else 0,
            }
    return {"direction": "none", "lower": None, "upper": None,
            "long_points": 0, "short_points": 0}


def volume_profile_analysis(candles, period=20):
    """Relative volume, OBV slope and Chaikin money-flow proxy from OHLCV."""
    if len(candles) < period + 2:
        return {"relative_volume": None, "obv_trend": "unknown", "cmf": None,
                "long_points": 0, "short_points": 0}
    sample = candles[-period-1:]
    volumes = [max(0.0, c["volume"]) for c in sample]
    baseline = _mean(volumes[:-1])
    relative_volume = volumes[-1] / baseline if baseline > 0 else None
    obv = [0.0]
    for previous, current in zip(sample[:-1], sample[1:]):
        delta = current["volume"]
        if current["close"] > previous["close"]:
            obv.append(obv[-1] + delta)
        elif current["close"] < previous["close"]:
            obv.append(obv[-1] - delta)
        else:
            obv.append(obv[-1])
    obv_trend = "bullish" if obv[-1] > obv[0] else "bearish" if obv[-1] < obv[0] else "flat"
    mfv, total_volume = 0.0, 0.0
    for candle in sample:
        span = _range(candle)
        multiplier = ((2 * candle["close"] - candle["high"] - candle["low"]) / span) if span else 0.0
        volume = max(0.0, candle["volume"])
        mfv += multiplier * volume
        total_volume += volume
    cmf = mfv / total_volume if total_volume > 0 else None
    long_points = 0
    short_points = 0
    if relative_volume is not None and relative_volume >= 1.5:
        long_points += 1 if obv_trend == "bullish" else 0
        short_points += 1 if obv_trend == "bearish" else 0
    if cmf is not None:
        long_points += 2 if cmf >= 0.10 else 0
        short_points += 2 if cmf <= -0.10 else 0
    return {"relative_volume": relative_volume, "obv_trend": obv_trend, "cmf": cmf,
            "long_points": long_points, "short_points": short_points}


def market_regime_analysis(candles, adx_value=None, atr_value=None):
    """Classify trend/range/volatility regime without forcing a trade direction."""
    if len(candles) < 55:
        return {"regime": "unknown", "trend": "unknown", "atr_pct": None}
    closes = [c["close"] for c in candles]
    fast, slow = _ema(closes, 20), _ema(closes, 50)
    price = closes[-1]
    if not fast or not slow or price <= 0:
        return {"regime": "unknown", "trend": "unknown", "atr_pct": None}
    trend = "bullish" if fast > slow and price > fast else "bearish" if fast < slow and price < fast else "mixed"
    atr_pct = (atr_value / price) if atr_value is not None and price > 0 else None
    if atr_pct is not None and atr_pct >= 0.04:
        regime = "high_volatility"
    elif _finite(adx_value) and adx_value >= 25 and trend != "mixed":
        regime = "trending"
    elif _finite(adx_value) and adx_value < 18:
        regime = "ranging"
    else:
        regime = "transition"
    return {"regime": regime, "trend": trend, "atr_pct": atr_pct}


def advanced_market_context(candles, adx_value=None, atr_value=None):
    """Bundle OHLCV-derived context with directional evidence and explainable labels."""
    # Treat malformed/insufficient optional analysis results as neutral evidence.
    # A missing sub-analysis must never crash the whole candidate pipeline.
    patterns = candle_pattern_analysis(candles) or {"patterns": [], "long_points": 0, "short_points": 0}
    sweep = liquidity_sweep_analysis(candles) or {"signal": "none", "long_points": 0, "short_points": 0}
    fvg = fair_value_gap_analysis(candles) or {"direction": "none", "long_points": 0, "short_points": 0}
    ob = order_block_proxy_analysis(candles) or {"direction": "none", "long_points": 0, "short_points": 0}
    volume = volume_profile_analysis(candles) or {"relative_volume": None, "obv_trend": "unknown", "cmf": None, "long_points": 0, "short_points": 0}
    regime = market_regime_analysis(candles, adx_value, atr_value) or {"regime": "unknown", "trend": "unknown", "atr_pct": None}
    long_points = sum(x.get("long_points", 0) for x in (patterns, sweep, fvg, ob, volume))
    short_points = sum(x.get("short_points", 0) for x in (patterns, sweep, fvg, ob, volume))
    return {
        "regime": regime, "patterns": patterns, "liquidity_sweep": sweep,
        "fvg": fvg, "order_block_proxy": ob, "volume": volume,
        "long_points": long_points, "short_points": short_points,
    }
