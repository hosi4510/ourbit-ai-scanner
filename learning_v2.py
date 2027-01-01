"""Conservative outcome-learning utilities for OURBIT V2 PAPER data.

Only completed PAPER trades are used. Profiles stay observational until each
side/timeframe bucket has enough samples; no legacy history or live execution.
"""
from __future__ import annotations
from collections import defaultdict
from typing import Any

MIN_CLOSED_SAMPLES = 20

def build_learning_profile(state: dict[str, Any]) -> dict[str, Any]:
    groups: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for trade in state.get("history", []):
        if trade.get("outcome") not in ("CLOSED_SL", "CLOSED_TP2", "CLOSED_BE"):
            continue
        if trade.get("side") not in ("LONG", "SHORT"):
            continue
        key = f"{trade['side']}|{trade.get('timeframe', 'UNKNOWN')}"
        groups[key].append(trade)
    profile: dict[str, Any] = {"min_samples": MIN_CLOSED_SAMPLES, "groups": {}}
    events = state.get("events", [])
    for key, trades in groups.items():
        keys = {t.get("key") for t in trades}
        tp1 = sum(1 for e in events if e.get("key") in keys and e.get("event") == "TP1")
        tp2 = sum(1 for t in trades if t.get("outcome") == "CLOSED_TP2")
        sl = sum(1 for t in trades if t.get("outcome") == "CLOSED_SL")
        n = len(trades)
        profile["groups"][key] = {
            "closed": n, "tp1": tp1, "tp2": tp2, "sl": sl,
            "tp1_rate": round(tp1 / n, 4) if n else 0.0,
            "mature": n >= MIN_CLOSED_SAMPLES,
            "mode": "READY_FOR_REVIEW" if n >= MIN_CLOSED_SAMPLES else "OBSERVE_ONLY",
        }
    return profile

def learning_summary(state: dict[str, Any]) -> dict[str, Any]:
    profile = build_learning_profile(state)
    return {
        "closed_trades": len(state.get("history", [])),
        "open_trades": sum(1 for t in state.get("active", []) if t.get("status") == "OPEN"),
        "groups": profile["groups"],
        "ready_for_adaptive_review": any(g["mature"] for g in profile["groups"].values()),
        "min_samples_per_group": MIN_CLOSED_SAMPLES,
    }
