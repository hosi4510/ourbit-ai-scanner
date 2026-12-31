"""Research-only genetic strategy selector for precomputed, causal setup records.

Each row represents a setup generated using information available at its entry
time. Features must be frozen at entry; net_r is the subsequently observed,
cost-adjusted outcome. This module never places orders and never promotes rules.
"""
from __future__ import annotations

import math
import random
from typing import Any

GENES = {
    "min_score": (40.0, 90.0),
    "min_rr": (0.8, 3.0),
    "min_relative_volume": (0.5, 2.0),
    "min_entry_quality": (30.0, 90.0),
    "require_structure_alignment": (0.0, 1.0),
    "require_confirmed_trigger": (0.0, 1.0),
}


def _finite(value: Any) -> bool:
    try:
        return math.isfinite(float(value))
    except (TypeError, ValueError):
        return False


def _valid_row(row: dict[str, Any]) -> bool:
    required = ("side", "setup_score", "net_rr", "relative_volume",
                "entry_quality", "structure_aligned", "confirmed_trigger", "net_r")
    if not all(key in row for key in required):
        return False
    if str(row["side"]).upper() not in ("LONG", "SHORT"):
        return False
    return all(_finite(row[key]) for key in
               ("setup_score", "net_rr", "relative_volume", "entry_quality", "net_r"))


def accepts(genes: dict[str, float], row: dict[str, Any]) -> bool:
    """Apply only entry-time features; realized net_r is never a filter input."""
    if not _valid_row(row):
        return False
    if float(row["setup_score"]) < genes["min_score"]:
        return False
    if float(row["net_rr"]) < genes["min_rr"]:
        return False
    if float(row["relative_volume"]) < genes["min_relative_volume"]:
        return False
    if float(row["entry_quality"]) < genes["min_entry_quality"]:
        return False
    if genes["require_structure_alignment"] >= 0.5 and not bool(row["structure_aligned"]):
        return False
    if genes["require_confirmed_trigger"] >= 0.5 and not bool(row["confirmed_trigger"]):
        return False
    return True


def _metrics(rows: list[dict[str, Any]], genes: dict[str, float],
             min_trades: int) -> dict[str, Any]:
    selected = [float(row["net_r"]) for row in rows if accepts(genes, row)]
    if len(selected) < min_trades:
        return {"trades": len(selected), "expectancy_r": None,
                "profit_factor": None, "max_drawdown_r": None, "fitness": -10.0}
    wins = sum(value for value in selected if value > 0)
    losses = -sum(value for value in selected if value < 0)
    pf = wins / losses if losses > 0 else (10.0 if wins > 0 else 0.0)
    equity = peak = 0.0
    max_dd = 0.0
    for value in selected:
        equity += value
        peak = max(peak, equity)
        max_dd = max(max_dd, peak - equity)
    expectancy = sum(selected) / len(selected)
    # Reward positive expectancy and PF; penalize drawdown and tiny samples.
    fitness = expectancy + 0.12 * min(pf, 4.0) - 0.08 * max_dd
    return {"trades": len(selected), "expectancy_r": expectancy,
            "profit_factor": pf, "max_drawdown_r": max_dd, "fitness": fitness}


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
    """Evolve entry filters on chronological train data; select on validation.

    The final chronological test partition is evaluated exactly once after
    selection. Caller must supply records in chronological order, with features
    computed strictly at entry and net_r after exit, net of realistic costs.
    """
    clean = [row for row in rows if _valid_row(row)]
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
        ranked = sorted(
            population,
            key=lambda genes: _metrics(train, genes, min_train_trades)["fitness"],
            reverse=True,
        )
        elite_count = max(2, population_size // 5)
        next_population = [dict(item) for item in ranked[:elite_count]]
        while len(next_population) < population_size:
            parent_a = rng.choice(ranked[:max(2, population_size // 2)])
            parent_b = rng.choice(ranked[:max(2, population_size // 2)])
            child = _crossover(parent_a, parent_b, rng)
            next_population.append(_mutate(child, rng))
        population = next_population

    # Validation selects the candidate; the test set does not influence evolution.
    champion = max(
        population,
        key=lambda genes: _metrics(validation, genes, min_eval_trades)["fitness"],
    )
    return {
        "genes": champion,
        "train": _metrics(train, champion, min_train_trades),
        "validation": _metrics(validation, champion, min_eval_trades),
        "test": _metrics(test, champion, min_eval_trades),
        "split_sizes": {"train": len(train), "validation": len(validation), "test": len(test)},
        "warning": "Research result only. Test performance is not a guarantee; use walk-forward and paper trading before any production change.",
    }
