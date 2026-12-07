"""Read-only performance analytics for OURBIT scanner signal-path outcomes.

All feature slices are observational diagnostics, not causal findings. This
module never changes signal generation, risk sizing, thresholds, or learning.
"""
from __future__ import annotations

import argparse
import json
import math
import statistics
from pathlib import Path
from typing import Any

MIN_SAMPLE_FOR_DIRECTIONAL_REVIEW = 30
QUALITY_BUCKETS = ((0, 49, "0-49"), (50, 69, "50-69"),
                   (70, 84, "70-84"), (85, 100, "85-100"))

# Fixed, predeclared buckets reduce the temptation to tune boundaries to outcomes.
NUMERIC_FEATURES = {
    "rsi_15m": ("momentum.rsi_15m", (0, 30, 40, 50, 60, 70, 100)),
    "adx_15m": ("momentum.adx_15m", (0, 15, 20, 25, 40, 1000)),
    "atr_pct": ("volatility.atr_pct", (0, 0.003, 0.006, 0.01, 0.02, 0.03, 1)),
    "relative_volume": ("volume.ratio", (0, 0.7, 0.9, 1.1, 1.5, 2, 1000)),
    "candle_body_pct": ("price_action.candle_body_pct", (0, 0.2, 0.4, 0.6, 0.8, 1.000001)),
    "close_location": ("price_action.close_location", (0, 0.2, 0.4, 0.6, 0.8, 1.000001)),
    "depth_imbalance": ("flow.depth_imbalance", (-1.000001, -0.5, -0.2, 0, 0.2, 0.5, 1.000001)),
    "trade_imbalance": ("flow.trade_imbalance", (-1.000001, -0.5, -0.2, 0, 0.2, 0.5, 1.000001)),
}
CATEGORICAL_FEATURES = {
    "regime": "regime",
    "btc_bias_4h": "btc_bias_4h",
    "close_4h_vs_ema50": "trend.close_4h_vs_ema50",
    "ema50_4h_vs_ema200": "trend.ema50_4h_vs_ema200",
    "ema20_1h_vs_ema50": "trend.ema20_1h_vs_ema50",
    "close_15m_vs_ema20": "trend.close_15m_vs_ema20",
    "close_vs_vwap": "price_action.close_vs_vwap",
}


def _finite_number(value: Any) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def _summarize(items: list[dict[str, Any]]) -> dict[str, Any]:
    scored = [item for item in items if _finite_number(item.get("estimated_r")) is not None]
    values = [_finite_number(item.get("estimated_r")) for item in scored]
    values = [value for value in values if value is not None]
    positive = [value for value in values if value > 0]
    negative = [value for value in values if value < 0]
    gross_profit = sum(positive)
    gross_loss = abs(sum(negative))
    sample_size = len(values)

    return {
        "outcome_count": len(items),
        "scored_count": sample_size,
        "unscored_count": len(items) - sample_size,
        "positive_r_count": len(positive),
        "negative_r_count": len(negative),
        "breakeven_r_count": sample_size - len(positive) - len(negative),
        "positive_r_rate": round(len(positive) / sample_size, 4) if sample_size else None,
        "expectancy_r": round(statistics.fmean(values), 4) if sample_size else None,
        "median_r": round(statistics.median(values), 4) if sample_size else None,
        "profit_factor": round(gross_profit / gross_loss, 4) if gross_loss > 0 else None,
        "gross_profit_r": round(gross_profit, 4),
        "gross_loss_r": round(gross_loss, 4),
        "sample_status": "reviewable" if sample_size >= MIN_SAMPLE_FOR_DIRECTIONAL_REVIEW else "insufficient_sample",
    }


def _nested_value(mapping: Any, path: str) -> Any:
    value = mapping
    for part in path.split("."):
        if not isinstance(value, dict):
            return None
        value = value.get(part)
    return value


def _numeric_bucket(value: float, edges: tuple[float, ...]) -> str | None:
    if value < edges[0] or value >= edges[-1]:
        return None
    for lower, upper in zip(edges, edges[1:]):
        if lower <= value < upper:
            return f"[{lower:g}, {upper:g})"
    return None


def _feature_diagnostics(closed: list[dict[str, Any]]) -> dict[str, Any]:
    """Univariate, pre-bucketed associations on scored outcomes only."""
    scored = [item for item in closed if _finite_number(item.get("estimated_r")) is not None]
    categorical: dict[str, Any] = {}
    numeric: dict[str, Any] = {}

    for feature, path in CATEGORICAL_FEATURES.items():
        groups: dict[str, list[dict[str, Any]]] = {}
        for item in scored:
            context = item.get("market_context")
            value = _nested_value(context, path) if isinstance(context, dict) else None
            if value is None or str(value).strip() == "":
                continue
            groups.setdefault(str(value), []).append(item)
        if groups:
            categorical[feature] = {
                key: _summarize(group) for key, group in sorted(groups.items())
            }

    for feature, (path, edges) in NUMERIC_FEATURES.items():
        groups = {}
        for item in scored:
            context = item.get("market_context")
            raw = _nested_value(context, path) if isinstance(context, dict) else None
            value = _finite_number(raw)
            bucket = _numeric_bucket(value, edges) if value is not None else None
            if bucket is not None:
                groups.setdefault(bucket, []).append(item)
        if groups:
            numeric[feature] = {
                key: _summarize(group) for key, group in sorted(groups.items())
            }

    return {
        "scored_outcomes_with_context": sum(
            isinstance(item.get("market_context"), dict) for item in scored
        ),
        "categorical": categorical,
        "numeric_buckets": numeric,
        "methodology": {
            "type": "univariate_observational_slices",
            "minimum_scored_sample_for_directional_review": MIN_SAMPLE_FOR_DIRECTIONAL_REVIEW,
            "numeric_bucket_edges_are_fixed": True,
            "causal_inference": False,
            "multiple_comparison_warning": (
                "Many feature slices are explored. Apparent winners may be noise; "
                "confirm hypotheses on a later untouched sample before changing rules."
            ),
            "limitations": [
                "Only point-in-time market_context snapshots and scored signal-path outcomes are included.",
                "Missing feature values are excluded from that feature's groups, not imputed.",
                "Groups below the minimum sample are descriptive only.",
                "Feature associations do not establish causation or a profitable trading rule.",
            ],
        },
    }


def summarize_performance(performance: dict[str, Any]) -> dict[str, Any]:
    """Return transparent aggregate metrics without treating them as live PnL."""
    closed = [item for item in performance.get("closed", []) if isinstance(item, dict)]
    pending = [item for item in performance.get("pending", []) if isinstance(item, dict)]

    result_counts: dict[str, int] = {}
    for item in closed:
        result = str(item.get("result") or "UNKNOWN")
        result_counts[result] = result_counts.get(result, 0) + 1

    by_side: dict[str, Any] = {}
    for side in ("LONG", "SHORT", "UNKNOWN"):
        group = [item for item in closed
                 if str(item.get("side") or "UNKNOWN").upper() == side]
        if group:
            by_side[side] = _summarize(group)

    by_quality_bucket: dict[str, Any] = {}
    for low, high, label in QUALITY_BUCKETS:
        group = [item for item in closed
                 if _finite_number(item.get("estimated_r")) is not None
                 and _finite_number(item.get("quality_score")) is not None
                 and low <= _finite_number(item.get("quality_score")) <= high]
        if group:
            by_quality_bucket[label] = _summarize(group)

    by_regime: dict[str, Any] = {}
    regime_groups: dict[str, list[dict[str, Any]]] = {}
    for item in closed:
        context = item.get("market_context")
        regime = context.get("regime") if isinstance(context, dict) else None
        regime = str(regime or "legacy_or_unknown")
        regime_groups.setdefault(regime, []).append(item)
    for regime, group in sorted(regime_groups.items()):
        by_regime[regime] = _summarize(group)

    by_symbol: dict[str, Any] = {}
    symbol_groups: dict[str, list[dict[str, Any]]] = {}
    for item in closed:
        symbol = str(item.get("symbol") or "UNKNOWN")
        symbol_groups.setdefault(symbol, []).append(item)
    for symbol, group in sorted(symbol_groups.items()):
        by_symbol[symbol] = _summarize(group)

    scored_count = sum(_finite_number(item.get("estimated_r")) is not None for item in closed)
    return {
        "schema_version": 2,
        "scope": "signal_path_only_not_verified_account_pnl",
        "closed_outcomes": len(closed),
        "pending_outcomes": len(pending),
        "scored_outcomes": scored_count,
        "unscored_legacy_outcomes": len(closed) - scored_count,
        "overall": _summarize(closed),
        "by_side": by_side,
        "by_quality_bucket": by_quality_bucket,
        "by_regime": by_regime,
        "by_symbol": by_symbol,
        "feature_diagnostics": _feature_diagnostics(closed),
        "result_counts": dict(sorted(result_counts.items())),
        "interpretation": {
            "minimum_scored_sample_for_directional_review": MIN_SAMPLE_FOR_DIRECTIONAL_REVIEW,
            "quality_score_is_win_probability": False,
            "estimated_r_is_actual_account_pnl": False,
            "limitations": [
                "Estimated R uses the scanner's hypothetical 50% TP1 / 50% TP2-or-stop model and configured cost estimate.",
                "Legacy outcomes without estimated_r are counted but excluded from expectancy and profit factor.",
                "Legacy outcomes without market_context are excluded from feature diagnostics.",
                "Feature slices are observational and must not be interpreted as causal or used as automatic strategy changes.",
                "Groups below the minimum sample are descriptive only and should not drive strategy changes.",
            ],
        },
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Summarize OURBIT scanner performance.json")
    parser.add_argument("path", nargs="?", default="performance.json")
    parser.add_argument("--output", help="Optional output JSON path; defaults to stdout")
    args = parser.parse_args()

    performance = json.loads(Path(args.path).read_text(encoding="utf-8"))
    report = summarize_performance(performance)
    rendered = json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False) + "\n"
    if args.output:
        Path(args.output).write_text(rendered, encoding="utf-8")
    else:
        print(rendered, end="")


if __name__ == "__main__":
    main()
