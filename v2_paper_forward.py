"""Forward-paper signal runner for OURBIT V2.

This runner can publish Telegram alerts marked PAPER only. It has no exchange
credentials, order-placement code, or live execution path.
"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
from typing import Any

import requests

from research_v2_data import OurbitPublicClient
from signal_v2 import SignalCandidate, build_candidate, format_telegram_preview
from strategy_v2_price_action import detect_setup
from learning_v2 import learning_summary

STATE_PATH = Path(os.getenv("V2_PAPER_STATE_FILE", "paper_state_v2.json"))
MAX_MESSAGES = max(1, int(os.getenv("V2_MAX_MESSAGES_PER_RUN", "10")))


def signal_key(symbol: str, timeframe: str, candle_time: int, side: str) -> str:
    return f"{symbol}|{timeframe}|{int(candle_time)}|{side}"


def load_state(path: Path = STATE_PATH) -> dict[str, Any]:
    if not path.exists():
        return {"schema": "ourbit-v2-paper-state-1", "sent": [], "active": [], "events": []}
    data = json.loads(path.read_text(encoding="utf-8"))
    if data.get("schema") != "ourbit-v2-paper-state-1" or not isinstance(data.get("sent"), list):
        raise ValueError("Unsupported or malformed V2 paper state; refusing to reset deduplication")
    data.setdefault("active", [])
    data.setdefault("events", [])
    if not isinstance(data["active"], list) or not isinstance(data["events"], list):
        raise ValueError("Malformed V2 paper monitoring state; refusing to reset")
    return data


def save_state(state: dict[str, Any], path: Path = STATE_PATH) -> None:
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(state, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    temporary.replace(path)


def send_telegram(text: str, token: str, chat_id: str, session: requests.Session | None = None) -> None:
    if not token or not chat_id:
        raise RuntimeError("Telegram credentials are missing")
    client = session or requests.Session()
    response = client.post(
        f"https://api.telegram.org/bot{token}/sendMessage",
        json={"chat_id": chat_id, "text": text, "disable_web_page_preview": True},
        timeout=20,
    )
    response.raise_for_status()
    payload = response.json()
    if not payload.get("ok"):
        raise RuntimeError(f"Telegram rejected message: {payload}")


def collect_candidates(symbol_limit: int = 100, candle_count: int = 240,
                       client: OurbitPublicClient | None = None) -> tuple[list[tuple[int, str, SignalCandidate]], dict[str, str]]:
    client = client or OurbitPublicClient()
    candidates: list[tuple[int, str, SignalCandidate]] = []
    errors: dict[str, str] = {}
    diagnostics = {
        "symbols_returned": 0,
        "timeframes_checked": 0,
        "candles_ok": 0,
        "detector_no_setup": 0,
        "setup_detected": 0,
        "candidate_rejected_after_setup": 0,
    }
    symbols = client.symbols(limit=symbol_limit)
    diagnostics["symbols_returned"] = len(symbols)
    for symbol in symbols:
        for timeframe in ("Min15", "Min60"):
            diagnostics["timeframes_checked"] += 1
            try:
                candles = client.candles(symbol, timeframe, count=candle_count)
                diagnostics["candles_ok"] += 1
                setup = detect_setup(candles)
                if setup is None:
                    diagnostics["detector_no_setup"] += 1
                    continue
                diagnostics["setup_detected"] += 1
                candidate = build_candidate(symbol, timeframe, candles)
                if candidate is None:
                    diagnostics["candidate_rejected_after_setup"] += 1
                    continue
                candidates.append((int(candles[-1]["time"]), symbol, candidate))
            except Exception as exc:
                errors[f"{symbol}:{timeframe}"] = str(exc)
    candidates.sort(key=lambda item: (item[0], item[2].score), reverse=True)
    # Aggregate counts only. Never print account data, credentials, or candle payloads.
    print("V2_DIAGNOSTICS " + json.dumps(diagnostics, sort_keys=True))
    return candidates, errors


def run(*, dry_run: bool = False, symbol_limit: int = 100, candle_count: int = 240,
        state_path: Path = STATE_PATH, token: str | None = None, chat_id: str | None = None) -> dict[str, int]:
    state = load_state(state_path)
    sent = set(str(item) for item in state["sent"])
    candidates, errors = collect_candidates(symbol_limit, candle_count)
    new_count = 0
    attempted = 0
    for candle_time, symbol, candidate in candidates:
        key = signal_key(symbol, candidate.timeframe, candle_time, candidate.side)
        if key in sent:
            continue
        if attempted >= MAX_MESSAGES:
            break
        message = format_telegram_preview(candidate)
        if dry_run:
            print(message)
        else:
            send_telegram(message, token or os.getenv("TELEGRAM_BOT_TOKEN", ""),
                          chat_id or os.getenv("TELEGRAM_CHAT_ID", ""))
        attempted += 1
        sent.add(key)
        state["sent"].append(key)
        state["active"].append({
            "key": key,
            "symbol": candidate.symbol,
            "timeframe": candidate.timeframe,
            "side": candidate.side,
            "entry": candidate.entry,
            "stop": candidate.stop,
            "target_1": candidate.target_1,
            "target_2": candidate.target_2,
            "entry_candle_time": candle_time,
            "last_checked_candle_time": candle_time,
            "tp1_hit": False,
            "tp2_hit": False,
            "setup_score": candidate.score,
            "sweep_distance_fraction": abs(candidate.entry - candidate.sweep_extreme) / candidate.entry,
            "has_fvg": candidate.fvg_low is not None and candidate.fvg_high is not None,
            "status": "OPEN",
        })
        new_count += 1
        if not dry_run:
            save_state(state, state_path)
    state["sent"] = state["sent"][-5000:]
    if dry_run:
        print(f"DRY_RUN candidates={len(candidates)} new={new_count} errors={len(errors)}")
    else:
        save_state(state, state_path)
    learning = learning_summary(state)
    print("V2_LEARNING " + json.dumps(learning, sort_keys=True))
    return {"symbols_scanned": symbol_limit, "candidates": len(candidates),
            "new_alerts": new_count, "errors": len(errors)}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="OURBIT V2 forward-paper alerts")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--symbols", type=int, default=100)
    parser.add_argument("--candles", type=int, default=240)
    args = parser.parse_args()
    result = run(dry_run=args.dry_run, symbol_limit=args.symbols, candle_count=args.candles)
    print(json.dumps(result, sort_keys=True))
