"""Forward-paper signal runner for OURBIT V2.

This runner can publish Telegram alerts marked PAPER only. It has no exchange
credentials, order-placement code, or live execution path.
"""
from __future__ import annotations

import argparse
import json
import os
import time
from pathlib import Path
from typing import Any

import requests

from research_v2_data import OurbitPublicClient
from signal_v2 import SignalCandidate, build_candidate, format_telegram_preview
from strategy_v2_price_action import detect_setup
from learning_v2 import learning_summary

STATE_PATH = Path(os.getenv("V2_PAPER_STATE_FILE", "paper_state_v2.json"))
MAX_MESSAGES = max(1, int(os.getenv("V2_MAX_MESSAGES_PER_RUN", "10")))
TIMEFRAME_MS = {"Min15": 15 * 60_000, "Min60": 60 * 60_000}


def signal_age_ms(candle_time: int, timeframe: str, now_ms: int) -> int:
    """Age since the closed candle became available, not since it opened."""
    if timeframe not in TIMEFRAME_MS:
        raise ValueError(f"Unsupported timeframe: {timeframe}")
    return max(0, int(now_ms) - (int(candle_time) + TIMEFRAME_MS[timeframe]))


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
    """Fetch symbol/timeframe candles concurrently to reduce alert latency.

    Injected clients (used by tests) stay sequential. Production workers each
    own a requests session to avoid sharing a Session across threads.
    """
    from concurrent.futures import ThreadPoolExecutor, as_completed

    scan_started = time.perf_counter()
    source = client or OurbitPublicClient()
    symbols_started = time.perf_counter()
    symbols = source.symbols(limit=symbol_limit)
    symbols_fetch_ms = round((time.perf_counter() - symbols_started) * 1000)
    diagnostics = {
        "symbols_returned": len(symbols),
        "timeframes_checked": len(symbols) * 2,
        "candles_ok": 0,
        "detector_no_setup": 0,
        "setup_detected": 0,
        "candidate_rejected_after_setup": 0,
        "fetch_workers": 1 if client is not None else 8,
    }
    candidates: list[tuple[int, str, SignalCandidate]] = []
    errors: dict[str, str] = {}

    def evaluate(symbol: str, timeframe: str, worker: OurbitPublicClient):
        candles = worker.candles(symbol, timeframe, count=candle_count)
        setup = detect_setup(candles)
        if setup is None:
            return symbol, timeframe, int(candles[-1]["time"]), None, "no_setup"
        candidate = build_candidate(symbol, timeframe, candles)
        if candidate is None:
            return symbol, timeframe, int(candles[-1]["time"]), None, "rejected"
        return symbol, timeframe, int(candles[-1]["time"]), candidate, "candidate"

    tasks = [(symbol, timeframe) for symbol in symbols for timeframe in ("Min15", "Min60")]
    if client is not None:
        results = []
        for symbol, timeframe in tasks:
            try:
                results.append(evaluate(symbol, timeframe, client))
            except Exception as exc:
                errors[f"{symbol}:{timeframe}"] = str(exc)
    else:
        results = []
        with ThreadPoolExecutor(max_workers=8) as pool:
            futures = {
                pool.submit(evaluate, symbol, timeframe, OurbitPublicClient()): (symbol, timeframe)
                for symbol, timeframe in tasks
            }
            for future in as_completed(futures):
                symbol, timeframe = futures[future]
                try:
                    results.append(future.result())
                except Exception as exc:
                    errors[f"{symbol}:{timeframe}"] = str(exc)

    for _, symbol, candle_time, candidate, status in results:
        diagnostics["candles_ok"] += 1
        if status == "no_setup":
            diagnostics["detector_no_setup"] += 1
        elif status == "rejected":
            diagnostics["setup_detected"] += 1
            diagnostics["candidate_rejected_after_setup"] += 1
        else:
            diagnostics["setup_detected"] += 1
            candidates.append((candle_time, symbol, candidate))
    candidates.sort(key=lambda item: (item[0], item[2].score), reverse=True)
    diagnostics["symbols_fetch_ms"] = symbols_fetch_ms
    diagnostics["candle_fetch_and_evaluate_ms"] = round((time.perf_counter() - symbols_started) * 1000) - symbols_fetch_ms
    diagnostics["collect_candidates_total_ms"] = round((time.perf_counter() - scan_started) * 1000)
    print("V2_DIAGNOSTICS " + json.dumps(diagnostics, sort_keys=True))
    print("V2_SCAN_ERRORS " + json.dumps({"count": len(errors)}, sort_keys=True))
    return candidates, errors

def run(*, dry_run: bool = False, symbol_limit: int = 100, candle_count: int = 240,
        state_path: Path = STATE_PATH, token: str | None = None, chat_id: str | None = None) -> dict[str, int]:
    run_started = time.perf_counter()
    run_started_at_ms = int(time.time() * 1000)
    state = load_state(state_path)
    sent = set(str(item) for item in state["sent"])
    candidates, errors = collect_candidates(symbol_limit, candle_count)
    scan_finished_at_ms = int(time.time() * 1000)
    print("V2_TIMING " + json.dumps({"phase": "scan_complete", "run_started_at_ms": run_started_at_ms, "scan_finished_at_ms": scan_finished_at_ms, "scan_duration_ms": round((time.perf_counter() - run_started) * 1000), "candidate_count": len(candidates), "scan_error_count": len(errors)}, sort_keys=True))
    new_count = 0
    attempted = 0
    for candle_time, symbol, candidate in candidates:
        key = signal_key(symbol, candidate.timeframe, candle_time, candidate.side)
        if key in sent:
            continue
        if attempted >= MAX_MESSAGES:
            break
        message = format_telegram_preview(candidate)
        send_started = time.perf_counter()
        send_started_at_ms = int(time.time() * 1000)
        age_ms = signal_age_ms(candle_time, candidate.timeframe, send_started_at_ms)
        if dry_run:
            print(message)
        else:
            send_telegram(message, token or os.getenv("TELEGRAM_BOT_TOKEN", ""),
                          chat_id or os.getenv("TELEGRAM_CHAT_ID", ""))
        send_duration_ms = round((time.perf_counter() - send_started) * 1000)
        print("V2_ALERT_TIMING " + json.dumps({"symbol": symbol, "timeframe": candidate.timeframe, "side": candidate.side, "candle_open_time_ms": candle_time, "candle_close_time_ms": candle_time + TIMEFRAME_MS[candidate.timeframe], "signal_age_at_send_ms": age_ms, "send_started_at_ms": send_started_at_ms, "send_duration_ms": send_duration_ms, "dry_run": dry_run}, sort_keys=True))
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
    print("V2_TIMING " + json.dumps({"phase": "run_complete", "total_duration_ms": round((time.perf_counter() - run_started) * 1000), "alerts_attempted": attempted, "alerts_recorded": new_count, "dry_run": dry_run}, sort_keys=True))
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
