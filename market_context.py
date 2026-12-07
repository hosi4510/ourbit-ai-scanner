"""Versioned, point-in-time market context snapshots for signal research.

Snapshots contain only values known when the alert is created. They are
descriptive research features, not predictions or trading instructions.
"""
from __future__ import annotations

import math
from typing import Any


def _finite(value: Any) -> float | None:
    try:
        result = float(value)
    except (TypeError, ValueError):
        return None
    return result if math.isfinite(result) else None


def classify_market_regime(
    close_4h: float,
    ema50_4h: float,
    ema200_4h: float,
    adx_15m: float,
    atr_pct: float,
) -> str:
    """Conservative regime label using only already-computed scanner features."""
    values = [_finite(x) for x in (close_4h, ema50_4h, ema200_4h, adx_15m, atr_pct)]
    close, ema50, ema200, adx, volatility = values
    if any(value is None for value in values):
        return "unknown"
    if volatility >= 0.03:
        return "high_volatility"
    if adx < 18:
        return "range"
    if close > ema50 > ema200 and adx >= 20:
        return "trend_up"
    if close < ema50 < ema200 and adx >= 20:
        return "trend_down"
    return "transition"


def build_market_context(
    *,
    close_4h: float,
    ema50_4h: float,
    ema200_4h: float,
    ema20_1h: float,
    ema50_1h: float,
    ema20_15m: float,
    close_15m: float,
    open_15m: float,
    high_15m: float,
    low_15m: float,
    current_volume: float,
    average_volume: float,
    rsi_15m: float,
    adx_15m: float,
    atr_15m: float,
    entry: float,
    vwap_15m: float,
    btc_bias: str,
    depth_imbalance: float | None,
    trade_imbalance: float | None,
    funding_rate: float | None,
) -> dict[str, Any]:
    """Build a JSON-safe, versioned snapshot without future candle information."""
    candle_range = max(high_15m - low_15m, 0.0)
    return {
        "schema_version": 1,
        "regime": classify_market_regime(
            close_4h, ema50_4h, ema200_4h, adx_15m,
            atr_15m / entry if entry > 0 else float("nan"),
        ),
        "trend": {
            "close_4h_vs_ema50": "above" if close_4h > ema50_4h else "below",
            "ema50_4h_vs_ema200": "above" if ema50_4h > ema200_4h else "below",
            "ema20_1h_vs_ema50": "above" if ema20_1h > ema50_1h else "below",
            "close_15m_vs_ema20": "above" if close_15m > ema20_15m else "below",
        },
        "momentum": {
            "rsi_15m": _finite(rsi_15m),
            "adx_15m": _finite(adx_15m),
        },
        "volatility": {
            "atr_15m": _finite(atr_15m),
            "atr_pct": _finite(atr_15m / entry if entry > 0 else None),
        },
        "volume": {
            "current_15m": _finite(current_volume),
            "average_20_closed_15m": _finite(average_volume),
            "ratio": _finite(current_volume / average_volume if average_volume > 0 else None),
        },
        "price_action": {
            "close_vs_vwap": "above" if close_15m > vwap_15m else "below",
            "candle_body_pct": _finite(abs(close_15m - open_15m) / candle_range if candle_range > 0 else None),
            "close_location": _finite((close_15m - low_15m) / candle_range if candle_range > 0 else None),
        },
        "flow": {
            "depth_imbalance": _finite(depth_imbalance),
            "trade_imbalance": _finite(trade_imbalance),
            "funding_rate": _finite(funding_rate),
        },
        "btc_bias_4h": str(btc_bias or "unknown"),
        "data_quality": {
            "depth_available": depth_imbalance is not None,
            "trade_flow_available": trade_imbalance is not None,
            "funding_available": funding_rate is not None,
        },
    }
