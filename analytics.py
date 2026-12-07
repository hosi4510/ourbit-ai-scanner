"""Read-only performance analytics for OURBIT scanner signal-path outcomes.

This module deliberately does not alter scanner decisions or learn parameters.
It summarizes only outcomes already stored in performance.json and labels the
limits of the available sample.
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

    scored_count = sum(_finite_number(item.get("estimated_r")) is not None for item in closed)
    return {
        "schema_version": 1,
        "scope": "signal_path_only_not_verified_account_pnl",
        "closed_outcomes": len(closed),
        "pending_outcomes": len(pending),
        "scored_outcomes": scored_count,
        "unscored_legacy_outcomes": len(closed) - scored_count,
        "overall": _summarize(closed),
        "by_side": by_side,
        "by_quality_bucket": by_quality_bucket,
        "by_regime": by_regime,
        "result_counts": dict(sorted(result_counts.items())),
        "interpretation": {
            "minimum_scored_sample_for_directional_review": MIN_SAMPLE_FOR_DIRECTIONAL_REVIEW,
            "quality_score_is_win_probability": False,
            "estimated_r_is_actual_account_pnl": False,
            "limitations": [
                "Estimated R uses the scanner's hypothetical 50% TP1 / 50% TP2-or-stop model and configured cost estimate.",
                "Legacy outcomes without estimated_r are counted but excluded from expectancy and profit factor.",
                "No historical market-regime labels or verified fills are available in the current outcome records.",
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
