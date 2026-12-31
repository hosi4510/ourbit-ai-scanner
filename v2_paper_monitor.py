"""Monitor V2 PAPER signals for TP1, TP2 and SL using closed OURBIT candles.

This is alert-only monitoring. It never places, modifies, or cancels exchange orders.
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


def monitor(*, state_path: Path = STATE_PATH, client: OurbitPublicClient | None = None,
            token: str | None = None, chat_id: str | None = None,
            dry_run: bool = False) -> dict[str, int]:
    state = load_state(state_path)
    state.setdefault("active", [])
    state.setdefault("events", [])
    client = client or OurbitPublicClient()
    active = state["active"]
    kept: list[dict[str, Any]] = []
    counts = {"active_checked": 0, "tp1": 0, "tp2": 0, "sl": 0, "errors": 0}
    for trade in active:
        if trade.get("status") != "OPEN":
            continue
        try:
            interval = TIMEFRAME_TO_API[trade["timeframe"]]
            candles = client.candles(trade["symbol"], interval, count=30)
            candle = candles[-1]
            candle_time = int(candle["time"])
            if candle_time <= int(trade.get("entry_candle_time", 0)) or candle_time <= int(trade.get("last_checked_candle_time", 0)):
                kept.append(trade)
                continue
            counts["active_checked"] += 1
            sl_hit, tp1_hit, tp2_hit = _crossed(
                trade["side"], candle, float(trade["stop"]),
                float(trade["target_1"]), float(trade["target_2"])
            )
            # OHLC cannot reveal the order of intrabar touches. If SL and a target
            # are both inside the same candle, choose SL first (conservative).
            events: list[tuple[str, str]] = []
            if sl_hit:
                events.append(("SL", "حد ضرر"))
            else:
                if tp1_hit and not trade.get("tp1_hit", False):
                    events.append(("TP1", "هدف اول"))
                if tp2_hit and not trade.get("tp2_hit", False):
                    events.append(("TP2", "هدف دوم"))
            for event, label in events:
                msg = (
                    f"OURBIT V2 | {trade['symbol']} | #{trade['side']}\\n"
                    f"وضعیت PAPER: برخورد به {label}\\n"
                    f"تایم‌فریم: {trade['timeframe']}\\n"
                    f"قیمت بسته‌شدن کندل تأیید: {float(candle['close']):.10g}\\n"
                    "این اعلان بر اساس OHLC کندل بسته‌شده است؛ ترتیب برخوردهای داخل کندل قابل تشخیص نیست.\\n"
                    "معامله خودکار: غیرفعال"
                )
                if dry_run:
                    print(msg)
                else:
                    send_telegram(msg, token or os.getenv("TELEGRAM_BOT_TOKEN", ""),
                                  chat_id or os.getenv("TELEGRAM_CHAT_ID", ""))
                state["events"].append(f"{trade['key']}|{event}")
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
                if not dry_run:
                    save_state(state, state_path)
            trade["last_checked_candle_time"] = candle_time
            if trade["status"] == "OPEN":
                kept.append(trade)
            if not dry_run:
                save_state(state, state_path)
        except Exception as exc:
            counts["errors"] += 1
            print(f"MONITOR_ERROR {trade.get('symbol')}:{trade.get('timeframe')} {type(exc).__name__}: {exc}")
            kept.append(trade)
    state["active"] = kept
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
