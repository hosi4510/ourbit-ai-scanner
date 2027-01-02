"""Integrity audit and counterfactual partial-exit report for OURBIT V2 PAPER state.

Research only. Does not alter state, send alerts, or place exchange orders.
The partial-exit model is an explicitly hypothetical R-multiple estimate:
close 50% at TP1 (+1.5R), move the remaining stop to entry, and close the
remaining 50% at TP2 (+2.5R) or breakeven after TP1. Fees/slippage are excluded.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any


def audit_state(state: dict[str, Any], *, partial_fraction: float = 0.5,
                tp1_r: float = 1.5, tp2_r: float = 2.5) -> dict[str, Any]:
    if not 0 < partial_fraction < 1:
        raise ValueError("partial_fraction must be between 0 and 1")
    if tp1_r <= 0 or tp2_r <= tp1_r:
        raise ValueError("targets must satisfy 0 < tp1_r < tp2_r")

    sent = state.get("sent", [])
    active = state.get("active", [])
    history = state.get("history", [])
    events = state.get("events", [])
    unresolved = state.get("unresolved", [])
    records = [*active, *history, *unresolved]

    sent_set = set(sent)
    record_keys = [str(t.get("key", "")) for t in records]
    record_set = set(record_keys)
    duplicate_record_keys = sorted({k for k in record_keys if record_keys.count(k) > 1})
    duplicate_sent_keys = len(sent) - len(sent_set)
    missing_records = sorted(sent_set - record_set)
    orphan_records = sorted(record_set - sent_set)

    tp1_event_keys = {str(e.get("key")) for e in events if e.get("event") == "TP1"}
    tp2_event_keys = {str(e.get("key")) for e in events if e.get("event") == "TP2"}
    sl_event_keys = {str(e.get("key")) for e in events if e.get("event") == "SL"}
    tp1_flag_keys = {str(t.get("key")) for t in records if t.get("tp1_hit")}
    tp2_flag_keys = {str(t.get("key")) for t in records if t.get("tp2_hit")}
    event_flag_mismatch = {
        "tp1_flag_without_event": sorted(tp1_flag_keys - tp1_event_keys),
        "tp1_event_without_flag": sorted(tp1_event_keys - tp1_flag_keys),
        "tp2_flag_without_event": sorted(tp2_flag_keys - tp2_event_keys),
        "tp2_event_without_flag": sorted(tp2_event_keys - tp2_flag_keys),
    }

    closed = [t for t in history if str(t.get("status", t.get("outcome", ""))).startswith("CLOSED_")]
    counts = {"closed": len(closed), "tp2": 0, "sl": 0, "unknown": 0}
    r_values: list[float] = []
    tp2_model_r = partial_fraction * tp1_r + (1 - partial_fraction) * tp2_r
    sl_after_tp1_model_r = partial_fraction * tp1_r
    for trade in closed:
        status = str(trade.get("status", trade.get("outcome", "")))
        if status == "CLOSED_TP2":
            counts["tp2"] += 1
            r_values.append(tp2_model_r)
        elif status == "CLOSED_SL":
            counts["sl"] += 1
            r_values.append(sl_after_tp1_model_r if trade.get("tp1_hit") else -1.0)
        else:
            counts["unknown"] += 1

    modeled = len(r_values)
    return {
        "sent_count": len(sent),
        "tracked_record_count": len(records),
        "active_count": len(active),
        "history_count": len(history),
        "unresolved_count": len(unresolved),
        "duplicate_sent_keys": duplicate_sent_keys,
        "duplicate_record_keys": duplicate_record_keys,
        "sent_without_record": missing_records,
        "records_without_sent_key": orphan_records,
        "event_flag_mismatch": event_flag_mismatch,
        "event_counts": {
            name: sum(1 for e in events if e.get("event") == name)
            for name in ("TP1", "TP2", "SL")
        },
        "distinct_event_keys": {
            "tp1": len(tp1_event_keys), "tp2": len(tp2_event_keys),
            "sl": len(sl_event_keys),
        },
        "partial_exit_model": {
            "assumption": "50% at TP1; remaining 50% stop moves to breakeven; TP2 closes remainder",
            "tp1_r": tp1_r, "tp2_r": tp2_r, "partial_fraction": partial_fraction,
            "tp2_trade_r": tp2_model_r,
            "sl_after_tp1_trade_r": sl_after_tp1_model_r,
            "sl_before_tp1_trade_r": -1.0,
            "modeled_closed_trades": modeled,
            "tp2_count": counts["tp2"], "sl_count": counts["sl"],
            "unknown_outcomes": counts["unknown"],
            "gross_total_r": sum(r_values),
            "gross_average_r": sum(r_values) / modeled if modeled else 0.0,
            "warning": "Counterfactual estimate only; not realized PnL. Excludes fees, spread, slippage and execution uncertainty.",
        },
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--state", default="paper_state_v2.json")
    parser.add_argument("--partial-fraction", type=float, default=0.5)
    args = parser.parse_args()
    state = json.loads(Path(args.state).read_text(encoding="utf-8"))
    print(json.dumps(audit_state(state, partial_fraction=args.partial_fraction),
                     ensure_ascii=False, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
