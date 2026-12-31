"""Genetic strategy research using causal OURBIT signal snapshots.

This module is research-only. The historical outcomes currently in performance.json
are signal-path estimates, not verified fills. Results must be labelled accordingly.
"""
from __future__ import annotations

import math
import random
from typing import Any

GENES = {
    "min_score": (40.0, 90.0),
    "min_rr": (0.8, 3.0),
    "min_relative_volume": (0.5, 2.0),
    "min_aligned_timeframes": (0.0, 3.0),
    "require_structure_alignment": (0.0, 1.0),
    "require_confirmed_trigger": (0.0, 1.0),
}


def _finite(value: Any) -> bool:
    try:
        return math.isfinite(float(value))
    except (TypeError, ValueError):
        return False


def record_to_row(record: dict[str, Any]) -> dict[str, Any] | None:
    """Convert current and legacy performance records using observed entry-time fields."""
    features = record.get("research_features") or {}
    structure = features.get("price_structure") or {}
    trend = features.get("trend") or {}
    volume = features.get("volume_participation") or {}
    breakout = structure.get("breakout_states") or {}
    advanced = record.get("advanced_context") or {}
    advanced_volume = advanced.get("volume") or {}
    relative_volume = volume.get("relative_volume", advanced_volume.get("relative_volume"))
    tp1_r, tp2_r = record.get("tp1_r"), record.get("tp2_r")
    weighted_rr = record.get("weighted_rr")
    if weighted_rr is None and _finite(tp1_r) and _finite(tp2_r):
        weighted_rr = (float(tp1_r) + float(tp2_r)) / 2.0
    side = str(record.get("side", "")).upper()
    aligned_count = trend.get("aligned_timeframes")
    if aligned_count is None:
        dow = (record.get("dow_15m", ""), record.get("dow_1h", ""), record.get("dow_4h", ""))
        aligned_word = "صعودی" if side == "LONG" else "نزولی"
        aligned_count = sum(aligned_word in str(value) for value in dow)
    aligned = structure.get("aligned")
    if aligned is None:
        market_structure = str(record.get("structure", ""))
        aligned = ("سقف و کف بالاتر" in market_structure if side == "LONG"
                   else "سقف و کف پایین‌تر" in market_structure)
    confirmed = any(state in {"break_retest", "two_close_hold"} for state in breakout.values())
    if not breakout:
        reasons = " ".join(str(value) for value in record.get("reasons", []))
        confirmed = "بازآزمایی موفق" in reasons or "پولبک موفق" in reasons or "تثبیت دوکندلی" in reasons
    try:
        row = {
            "side": side,
            "setup_score": float(record.get("raw_quality_score", record.get("quality_score"))),
            "net_rr": float(weighted_rr),
            "relative_volume": float(relative_volume),
            "aligned_timeframes": float(aligned_count),
            "structure_aligned": bool(aligned),
            "confirmed_trigger": bool(confirmed),
            "net_r": float(record.get("estimated_r")),
            "timestamp": float(record.get("candle_time", 0)),
            "tracking_type": record.get("tracking_type", "unknown"),
            "execution_status": record.get("execution_status", "unknown"),
        }
    except (TypeError, ValueError):
        return None
    if not _valid_row(row):
        return None
    return row

def _valid_row(row: dict[str, Any]) -> bool:
    required = ("side", "setup_score", "net_rr", "relative_volume",
                "aligned_timeframes", "structure_aligned", "confirmed_trigger", "net_r", "timestamp")
    if not all(key in row for key in required):
        return False
    if str(row["side"]).upper() not in ("LONG", "SHORT"):
        return False
    return all(_finite(row[key]) for key in
               ("setup_score", "net_rr", "relative_volume", "aligned_timeframes", "net_r", "timestamp"))


def accepts(genes: dict[str, float], row: dict[str, Any]) -> bool:
    """Apply entry-time features only; never inspect realized net_r."""
    if not _valid_row(row):
        return False
    return not (
        float(row["setup_score"]) < genes["min_score"]
        or float(row["net_rr"]) < genes["min_rr"]
        or float(row["relative_volume"]) < genes["min_relative_volume"]
        or float(row["aligned_timeframes"]) < genes["min_aligned_timeframes"]
        or (genes["require_structure_alignment"] >= 0.5 and not bool(row["structure_aligned"]))
        or (genes["require_confirmed_trigger"] >= 0.5 and not bool(row["confirmed_trigger"]))
    )


def _metrics(rows: list[dict[str, Any]], genes: dict[str, float],
             min_trades: int) -> dict[str, Any]:
    selected = [float(row["net_r"]) for row in rows if accepts(genes, row)]
    if len(selected) < min_trades:
        return {"trades": len(selected), "expectancy_r": None,
                "profit_factor": None, "max_drawdown_r": None, "fitness": -10.0}
    wins = sum(value for value in selected if value > 0)
    losses = -sum(value for value in selected if value < 0)
    pf = wins / losses if losses > 0 else (10.0 if wins > 0 else 0.0)
    equity = peak = max_dd = 0.0
    for value in selected:
        equity += value
        peak = max(peak, equity)
        max_dd = max(max_dd, peak - equity)
    expectancy = sum(selected) / len(selected)
    fitness = expectancy + 0.12 * min(pf, 4.0) - 0.08 * max_dd
    return {"trades": len(selected), "expectancy_r": round(expectancy, 4),
            "profit_factor": round(pf, 4), "max_drawdown_r": round(max_dd, 4),
            "net_r": round(sum(selected), 4), "fitness": round(fitness, 4)}


def _random_genes(rng: random.Random) -> dict[str, float]:
    result = {name: rng.uniform(low, high) for name, (low, high) in GENES.items()}
    result["require_structure_alignment"] = float(rng.randrange(2))
    result["require_confirmed_trigger"] = float(rng.randrange(2))
    return result


def _mutate(parent: dict[str, float], rng: random.Random) -> dict[str, float]:
    child = dict(parent)
    for name, (low, high) in GENES.items():
        if rng.random() < 0.35:
            if name.startswith("require_"):
                child[name] = float(1 - int(child[name] >= 0.5))
            else:
                child[name] = min(high, max(low, child[name] + rng.gauss(0, (high-low)*0.12)))
    return child


def _crossover(a: dict[str, float], b: dict[str, float],
               rng: random.Random) -> dict[str, float]:
    return {name: (a[name] if rng.random() < 0.5 else b[name]) for name in GENES}


def evolve_strategy(rows: list[dict[str, Any]], *, generations: int = 24,
                    population_size: int = 36, seed: int = 4510,
                    min_train_trades: int = 12, min_eval_trades: int = 5
                    ) -> dict[str, Any]:
    """Evolve on first 60%, select on next 20%, report untouched final 20%."""
    clean = sorted((row for row in rows if _valid_row(row)), key=lambda row: row["timestamp"])
    if len(clean) < 30:
        raise ValueError("At least 30 valid chronological setup records are required.")
    if generations < 1 or population_size < 6:
        raise ValueError("Use generations >= 1 and population_size >= 6.")
    n = len(clean)
    train_end, validation_end = int(n * 0.60), int(n * 0.80)
    train, validation, test = clean[:train_end], clean[train_end:validation_end], clean[validation_end:]
    if min(len(train), len(validation), len(test)) < min_eval_trades:
        raise ValueError("Each chronological split must contain enough records.")

    rng = random.Random(seed)
    population = [_random_genes(rng) for _ in range(population_size)]
    for _ in range(generations):
        ranked = sorted(population,
                        key=lambda genes: _metrics(train, genes, min_train_trades)["fitness"],
                        reverse=True)
        elite_count = max(2, population_size // 5)
        next_population = [dict(item) for item in ranked[:elite_count]]
        while len(next_population) < population_size:
            pool = ranked[:max(2, population_size // 2)]
            next_population.append(_mutate(_crossover(rng.choice(pool), rng.choice(pool), rng), rng))
        population = next_population

    champion = max(population,
                   key=lambda genes: _metrics(validation, genes, min_eval_trades)["fitness"])
    return {
        "genes": champion,
        "train": _metrics(train, champion, min_train_trades),
        "validation": _metrics(validation, champion, min_eval_trades),
        "test": _metrics(test, champion, min_eval_trades),
        "split_sizes": {"train": len(train), "validation": len(validation), "test": len(test)},
    }


def walk_forward_evaluate(rows: list[dict[str, Any]], *, folds: int = 3,
                          generations: int = 18, population_size: int = 30,
                          min_train_trades: int = 12, min_eval_trades: int = 5
                          ) -> dict[str, Any]:
    """Expanding-window walk-forward: each fold tests only later unseen records."""
    clean = sorted((row for row in rows if _valid_row(row)), key=lambda row: row["timestamp"])
    if folds < 2 or len(clean) < 60:
        raise ValueError("Walk-forward requires >=60 records and at least 2 folds.")
    first_test = int(len(clean) * 0.55)
    remaining = len(clean) - first_test
    fold_size = remaining // folds
    results = []
    for index in range(folds):
        test_start = first_test + index * fold_size
        test_end = len(clean) if index == folds - 1 else first_test + (index + 1) * fold_size
        history, future = clean[:test_start], clean[test_start:test_end]
        if len(history) < 30 or len(future) < min_eval_trades:
            continue
        evolved = evolve_strategy(history, generations=generations,
                                  population_size=population_size,
                                  seed=4510 + index,
                                  min_train_trades=min_train_trades,
                                  min_eval_trades=min_eval_trades)
        per_side = {}
        for side in ("LONG", "SHORT"):
            side_rows = [row for row in future if row["side"] == side]
            per_side[side] = _metrics(side_rows, evolved["genes"], min_eval_trades)
        results.append({
            "fold": index + 1, "history_records": len(history),
            "future_records": len(future),
            "future_all": _metrics(future, evolved["genes"], min_eval_trades),
            "future_by_side": per_side,
            "genes": evolved["genes"],
        })
    if len(results) < 2:
        raise ValueError("Not enough usable folds with the configured minimum sample.")
    return {"folds": results, "fold_count": len(results),
            "warning": "Walk-forward evaluates historical signal-path estimates, not verified exchange fills."}
