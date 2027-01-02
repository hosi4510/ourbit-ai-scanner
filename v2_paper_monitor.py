"""Monitor V2 PAPER signals for TP1, TP2 and SL using every newly closed OURBIT candle.

Alert-only monitoring. This module never places, modifies, or cancels exchange orders.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

from research_v2_data import OurbitPublicClient
from v2_paper_forward import STATE_PATH, load_state, save_state, send_telegram

TIMEFRAME_TO_API = {"Min15": "Min15", "Min60": "Min60"}


def _crossed(side: str, candle: dict[str, Any], stop: float, tp1: float, tp2: float) -> tuple[bool, bool, bool]:
    high, low = float(candle["high"]), float(candle["low"])
    if side == "LONG":
        return low <= stop, high >= tp1, high >= tp2
    if side == "SHORT":
        return high >= stop, low <= tp1, low <= tp2
    raise ValueError(f"Unsupported side: {side}")


def _archive_closed(state: dict[str, Any], trade: dict[str, Any], reason: str,
                    candle_time: int, close_price: float) -> None:
    history = state.setdefault("history", [])
    if any(item.get("key") == trade.get("key") for item in history):
        return
    archived = dict(trade)
    archived.update({
        "status": reason,
        "outcome": reason,
        "outcome_candle_time": int(candle_time),
        "outcome_close": float(close_price),
    })
    history.append(archived)


def _reconcile_sent_keys(state: dict[str, Any]) -> int:
    """Preserve sent keys whose trade records are missing, without guessing outcomes."""
    known = {
        str(item.get("key", ""))
        for bucket in ("active", "history", "unresolved")
        for item in state.get(bucket, [])
    }
    recovered = 0
    unresolved = state.setdefault("unresolved", [])
    for raw_key in state.get("sent", []):
        key = str(raw_key)
        if key in known:
            continue
        parts = key.split("|")
        record: dict[str, Any] = {
            "key": key,
            "status": "UNRESOLVED_MISSING_RECORD",
            "outcome": "UNRESOLVED_MISSING_RECORD",
            "recovery_source": "sent_key_reconciliation",
        }
        if len(parts) == 4:
            record.update({
                "symbol": parts[0],
                "timeframe": parts[1],
                "entry_candle_time": int(parts[2]) if parts[2].isdigit() else 0,
                "side": parts[3],
            })
        unresolved.append(record)
        known.add(key)
        recovered += 1
    return recovered


def _recover_non_open_active(state: dict[str, Any]) -> int:
    """Archive terminal records only when their exit evidence is present."""
    kept: list[dict[str, Any]] = []
    recovered = 0
    for trade in state.get("active", []):
        status = str(trade.get("status", "UNKNOWN"))
        if status == "OPEN":
            kept.append(trade)
            continue
        recovered += 1
        if status.startswith("CLOSED_"):
            # Never substitute entry price for a missing exit price. Preserve the
            # original record as unresolved until its actual exit evidence exists.
            close_price = trade.get("outcome_close")
            candle_time = trade.get("outcome_candle_time")
            if close_price is None or candle_time is None:
                unresolved = dict(trade)
                unresolved["status"] = "UNRESOLVED_CLOSED_MISSING_EXIT_EVIDENCE"
                unresolved["outcome"] = "UNRESOLVED_CLOSED_MISSING_EXIT_EVIDENCE"
                unresolved["original_terminal_status"] = status
                state.setdefault("unresolved", []).append(unresolved)
            else:
                _archive_closed(state, trade, status, int(candle_time), float(close_price))
        else:
            unresolved = dict(trade)
            unresolved["status"] = "UNRESOLVED_" + status
            unresolved["outcome"] = "UNRESOLVED_" + status
            state.setdefault("unresolved", []).append(unresolved)
    state["active"] = kept
    return recovered


def monitor(*, state_path: Path = STATE_PATH, client: OurbitPublicClient | None = None,
            token: str | None = None, chat_id: str | None = None,
            dry_run: bool = False) -> dict[str, int]:
    state = load_state(state_path)
    state.setdefault("active", [])
    state.setdefault("events", [])
    state.setdefault("history", [])
    client = client or OurbitPublicClient()
    kept: list[dict[str, Any]] = []
    counts = {"active_checked": 0, "candles_checked": 0, "tp1": 0, "tp2": 0, "sl": 0, "errors": 0}

    _reconcile_sent_keys(state)
    _recover_non_open_active(state)
    for trade in state["active"]:
        try:
            interval = TIMEFRAME_TO_API[trade["timeframe"]]
            candles = client.candles(trade["symbol"], interval, count=500)
            entry_time = int(trade.get("entry_candle_time", 0))
            last_checked = int(trade.get("last_checked_candle_time", entry_time))
            pending = [c for c in candles if entry_time < int(c["time"]) and int(c["time"]) > last_checked]
            if not pending:
                kept.append(trade)
                continue

            counts["active_checked"] += 1
            for candle in pending:
                candle_time = int(candle["time"])
                close_price = float(candle["close"])
                sl_hit, tp1_hit, tp2_hit = _crossed(
                    trade["side"], candle, float(trade["stop"]),
                    float(trade["target_1"]), float(trade["target_2"])
                )
                # OHLC cannot reveal intrabar ordering. Stop always wins if both
                # stop and a target were touched in the same candle.
                hits: list[tuple[str, str]] = []
                if sl_hit:
                    hits.append(("SL", "حد ضرر"))
                else:
                    if tp1_hit and not trade.get("tp1_hit", False):
                        hits.append(("TP1", "هدف اول"))
                    if tp2_hit and not trade.get("tp2_hit", False):
                        hits.append(("TP2", "هدف دوم"))

                for event, label in hits:
                    msg = (
                        f"OURBIT V2 | {trade['symbol']} | #{trade['side']}\\n"
                        f"وضعیت PAPER: برخورد به {label}\\n"
                        f"تایم‌فریم: {trade['timeframe']}\\n"
                        f"زمان کندل: {candle_time}\\n"
                        f"قیمت بسته‌شدن کندل تأیید: {close_price:.10g}\\n"
                        "این اعلان بر اساس OHLC کندل بسته‌شده است؛ ترتیب برخوردهای داخل کندل قابل تشخیص نیست.\\n"
                        "معامله خودکار: غیرفعال"
                    )
                    if dry_run:
                        print(msg)
                    else:
                        send_telegram(msg, token or os.getenv("TELEGRAM_BOT_TOKEN", ""),
                                      chat_id or os.getenv("TELEGRAM_CHAT_ID", ""))
                    state["events"].append({
                        "key": trade["key"], "event": event,
                        "candle_time": candle_time, "close": close_price,
                    })
                    if event == "TP1":
                        trade["tp1_hit"] = True
                        counts["tp1"] += 1
                    elif event == "TP2":
                        trade["tp2_hit"] = True
                        trade["status"] = "CLOSED_TP2"
                        counts["tp2"] += 1
                    elif event == "SL":
                        trade["status"] = "CLOSED_SL"
                        counts["sl"] += 1

                trade["last_checked_candle_time"] = candle_time
                counts["candles_checked"] += 1
                if trade["status"] != "OPEN":
                    _archive_closed(state, trade, trade["status"], candle_time, close_price)
                    break
                if not dry_run:
                    save_state(state, state_path)

            if trade["status"] == "OPEN":
                kept.append(trade)
            if not dry_run:
                save_state(state, state_path)
        except Exception as exc:
            counts["errors"] += 1
            print(f"MONITOR_ERROR {trade.get('symbol')}:{trade.get('timeframe')} {type(exc).__name__}: {exc}")
            kept.append(trade)

    state["active"] = kept
    # Keep complete closed-trade history; cap only the notification event log.
    state["events"] = state["events"][-10000:]
    if not dry_run:
        save_state(state, state_path)
    print("V2_PAPER_MONITOR " + json.dumps(counts, sort_keys=True))
    return counts


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description="Monitor OURBIT V2 paper TP/SL alerts")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    monitor(dry_run=args.dry_run)
