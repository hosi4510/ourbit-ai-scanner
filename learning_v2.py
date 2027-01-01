"""Conservative outcome-learning utilities for OURBIT V2 PAPER data."""
from __future__ import annotations
from collections import defaultdict
from typing import Any

MIN_CLOSED_SAMPLES = 20
VALID_OUTCOMES = ("CLOSED_SL", "CLOSED_TP2", "CLOSED_BE")

def _event_parts(event: Any) -> tuple[str | None, str | None]:
    """Read current dict events and legacy pipe-delimited event strings."""
    if isinstance(event, dict):
        return event.get("key"), event.get("event")
    if isinstance(event, str):
        parts = event.split("|")
        if len(parts) >= 5:
            return "|".join(parts[:-1]), parts[-1]
    return None, None

def build_learning_profile(state: dict[str, Any]) -> dict[str, Any]:
    closed_groups: dict[str, list[dict[str, Any]]] = defaultdict(list)
    open_groups: dict[str, list[dict[str, Any]]] = defaultdict(list)
    closed_by_key: dict[str, str] = {}
    for trade in state.get("history", []):
        if trade.get("outcome") not in VALID_OUTCOMES or trade.get("side") not in ("LONG", "SHORT"):
            continue
        key = f"{trade['side']}|{trade.get('timeframe', 'UNKNOWN')}"
        closed_groups[key].append(trade)
        if trade.get("key"):
            closed_by_key[trade["key"]] = key
    for trade in state.get("active", []):
        if trade.get("status", "OPEN") != "OPEN" or trade.get("side") not in ("LONG", "SHORT"):
            continue
        key = f"{trade['side']}|{trade.get('timeframe', 'UNKNOWN')}"
        open_groups[key].append(trade)

    event_counts: dict[str, dict[str, int]] = defaultdict(lambda: defaultdict(int))
    for event in state.get("events", []):
        trade_key, event_name = _event_parts(event)
        group = closed_by_key.get(trade_key)
        if group and event_name in ("TP1", "TP2", "SL", "BE"):
            event_counts[group][event_name.lower()] += 1

    all_groups = sorted(set(closed_groups) | set(open_groups))
    groups: dict[str, Any] = {}
    for key in all_groups:
        trades = closed_groups.get(key, [])
        active = open_groups.get(key, [])
        n = len(trades)
        counts = {name: sum(1 for t in trades if t.get("outcome") == outcome)
                  for name, outcome in (("tp2", "CLOSED_TP2"), ("sl", "CLOSED_SL"), ("be", "CLOSED_BE"))}
        tp1_keys = {t.get("key") for t in trades if t.get("tp1_hit")}
        tp1_events = event_counts.get(key, {}).get("tp1", 0)
        tp1 = max(len(tp1_keys), tp1_events)
        open_tp1 = sum(1 for t in active if t.get("tp1_hit"))
        groups[key] = {
            "closed": n, "open": len(active), "open_tp1_hit": open_tp1,
            "tp1": tp1, "tp2": counts["tp2"], "sl": counts["sl"], "be": counts["be"],
            "tp1_rate": round(tp1 / n, 4) if n else None,
            "tp2_rate": round(counts["tp2"] / n, 4) if n else None,
            "sl_rate": round(counts["sl"] / n, 4) if n else None,
            "be_rate": round(counts["be"] / n, 4) if n else None,
            "mature": n >= MIN_CLOSED_SAMPLES,
            "mode": "READY_FOR_REVIEW" if n >= MIN_CLOSED_SAMPLES else "OBSERVE_ONLY",
        }
    return {"min_samples": MIN_CLOSED_SAMPLES, "groups": groups}

def learning_summary(state: dict[str, Any]) -> dict[str, Any]:
    profile = build_learning_profile(state)
    history = state.get("history", [])
    active = [t for t in state.get("active", []) if t.get("status", "OPEN") == "OPEN"]
    return {
        "closed_trades": sum(1 for t in history if t.get("outcome") in VALID_OUTCOMES),
        "open_trades": len(active),
        "open_tp1_hit": sum(1 for t in active if t.get("tp1_hit")),
        "groups": profile["groups"],
        "ready_for_adaptive_review": any(g["mature"] for g in profile["groups"].values()),
        "min_samples_per_group": MIN_CLOSED_SAMPLES,
    }
