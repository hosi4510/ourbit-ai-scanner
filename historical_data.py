"""Download and persist OURBIT historical futures candles as deduplicated JSONL.

The collector is intentionally separate from scanner.py: it never emits signals
or sends Telegram messages. Verify exchange range semantics and coverage before
using a dataset for research.
"""
from __future__ import annotations

import argparse
import json
import math
import os
import tempfile
import time
from pathlib import Path
from urllib.parse import quote

import requests

BASE_URL = os.getenv("OURBIT_BASE_URL", "https://futures.ourbit.com").rstrip("/")
INTERVAL_MS = {
    "Min1": 60_000,
    "Min5": 5 * 60_000,
    "Min15": 15 * 60_000,
    "Min60": 60 * 60_000,
    "Hour4": 4 * 60 * 60_000,
}
TIMEOUT = 20


def _rows(payload):
    value = payload
    if isinstance(value, dict):
        for key in ("data", "result", "list", "rows"):
            if value.get(key) is not None:
                value = value[key]
                break
    if isinstance(value, list):
        return value
    if isinstance(value, dict):
        for key in ("list", "rows", "items"):
            if isinstance(value.get(key), list):
                return value[key]
        columns = ("time", "open", "high", "low", "close")
        volume_key = "vol" if isinstance(value.get("vol"), list) else "volume"
        if all(isinstance(value.get(key), list) for key in columns) and isinstance(value.get(volume_key), list):
            size = min(len(value[key]) for key in (*columns, volume_key))
            return [[value["time"][i], value["open"][i], value["high"][i],
                     value["low"][i], value["close"][i], value[volume_key][i]]
                    for i in range(size)]
    raise ValueError(f"Unknown OURBIT candle response shape: {str(payload)[:300]}")


def _finite(value):
    result = float(value)
    if not math.isfinite(result):
        raise ValueError("Non-finite candle value")
    return result


def normalize_candle(row, symbol, interval):
    if isinstance(row, dict):
        raw = [
            row.get("time", row.get("timestamp", row.get("t", row.get("id")))),
            row.get("open", row.get("o")),
            row.get("high", row.get("h")),
            row.get("low", row.get("l")),
            row.get("close", row.get("c")),
            row.get("volume", row.get("vol", row.get("v"))),
        ]
    elif isinstance(row, (list, tuple)) and len(row) >= 6:
        raw = row[:6]
    else:
        raise ValueError(f"Unknown candle row: {row!r}")
    stamp = int(_finite(raw[0]))
    if stamp < 100_000_000_000:
        stamp *= 1000
    candle = {
        "symbol": symbol,
        "interval": interval,
        "time": stamp,
        "open": _finite(raw[1]),
        "high": _finite(raw[2]),
        "low": _finite(raw[3]),
        "close": _finite(raw[4]),
        "volume": _finite(raw[5]),
    }
    if stamp <= 0 or min(candle["open"], candle["high"], candle["low"], candle["close"]) <= 0:
        raise ValueError("Invalid candle timestamp or price")
    if candle["high"] < max(candle["open"], candle["close"], candle["low"]):
        raise ValueError("Invalid candle high")
    if candle["low"] > min(candle["open"], candle["close"], candle["high"]):
        raise ValueError("Invalid candle low")
    if candle["volume"] < 0:
        raise ValueError("Negative candle volume")
    return candle


def fetch_window(session, symbol, interval, start_ms, end_ms, base_url=BASE_URL):
    if interval not in INTERVAL_MS:
        raise ValueError(f"Unsupported interval: {interval}")
    path = f"/api/v1/contract/kline/{quote(symbol, safe='')}"
    payload = None
    last_error = None
    for start, end in ((int(start_ms), int(end_ms)), (int(start_ms) // 1000, int(end_ms) // 1000)):
        try:
            response = session.get(
                base_url + path,
                params={"interval": interval, "start": start, "end": end},
                timeout=TIMEOUT,
            )
            response.raise_for_status()
            candidate = response.json()
            if isinstance(candidate, dict) and candidate.get("code") not in (None, 0, 200, "0", "200"):
                raise RuntimeError(f"OURBIT API error: {candidate}")
            if _rows(candidate):
                payload = candidate
                break
        except (requests.RequestException, ValueError, RuntimeError) as exc:
            last_error = exc
    if payload is None:
        if last_error:
            raise last_error
        return []
    candles = [normalize_candle(row, symbol, interval) for row in _rows(payload)]
    now_ms = int(time.time() * 1000)
    interval_ms = INTERVAL_MS[interval]
    candles = [
        c for c in candles
        if start_ms <= c["time"] < end_ms and c["time"] + interval_ms <= now_ms
    ]
    return sorted({c["time"]: c for c in candles}.values(), key=lambda c: c["time"])


def merge_jsonl(path, candles):
    """Merge by (symbol, interval, timestamp), replacing duplicate timestamps."""
    path = Path(path)
    existing = {}
    if path.exists():
        with path.open(encoding="utf-8") as handle:
            for line_number, line in enumerate(handle, 1):
                if not line.strip():
                    continue
                try:
                    row = json.loads(line)
                    key = (row["symbol"], row["interval"], int(row["time"]))
                    existing[key] = row
                except (ValueError, KeyError, TypeError) as exc:
                    raise ValueError(f"Invalid JSONL row {line_number} in {path}: {exc}") from exc
    for row in candles:
        existing[(row["symbol"], row["interval"], int(row["time"]))] = row
    ordered = [existing[key] for key in sorted(existing)]
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(prefix=path.name, suffix=".tmp", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            for row in ordered:
                handle.write(json.dumps(row, separators=(",", ":"), allow_nan=False) + "\n")
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)
    return len(ordered)


def collect(symbol, interval, start_ms, end_ms, output, bars_per_request=300, pause_seconds=0.25):
    if interval not in INTERVAL_MS:
        raise ValueError(f"Unsupported interval: {interval}")
    if end_ms <= start_ms or bars_per_request < 1:
        raise ValueError("Invalid time range or bars_per_request")
    step = INTERVAL_MS[interval] * bars_per_request
    session = requests.Session()
    downloaded = []
    cursor = start_ms
    while cursor < end_ms:
        window_end = min(cursor + step, end_ms)
        downloaded.extend(fetch_window(session, symbol, interval, cursor, window_end))
        cursor = window_end
        if cursor < end_ms and pause_seconds > 0:
            time.sleep(pause_seconds)
    count = merge_jsonl(output, downloaded)
    timestamps = {row["time"] for row in downloaded}
    expected = max(0, (end_ms - start_ms) // INTERVAL_MS[interval])
    return {
        "symbol": symbol,
        "interval": interval,
        "downloaded": len(downloaded),
        "unique_downloaded": len(timestamps),
        "stored_total": count,
        "expected_bar_slots": expected,
        "missing_slots_estimate": max(0, expected - len(timestamps)),
        "coverage_ratio": round(len(timestamps) / expected, 4) if expected else None,
        "warning": "Coverage is estimated from time slots; inspect gaps and exchange API semantics before research.",
    }


def main():
    parser = argparse.ArgumentParser(description="Collect OURBIT futures candles into JSONL")
    parser.add_argument("--symbol", required=True)
    parser.add_argument("--interval", choices=sorted(INTERVAL_MS), default="Min15")
    parser.add_argument("--days", type=int, default=30)
    parser.add_argument("--start-ms", type=int)
    parser.add_argument("--end-ms", type=int)
    parser.add_argument("--output", default="data/ourbit_candles.jsonl")
    parser.add_argument("--bars-per-request", type=int, default=300)
    args = parser.parse_args()
    if args.days <= 0:
        parser.error("--days must be positive")
    end_ms = args.end_ms or int(time.time() * 1000)
    start_ms = args.start_ms or end_ms - args.days * 24 * 60 * 60_000
    print(json.dumps(collect(
        args.symbol, args.interval, start_ms, end_ms, args.output, args.bars_per_request
    ), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
