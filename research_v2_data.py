"""Fresh public OURBIT market-data adapter for the isolated V2 research track.

This module intentionally has no access to state.json or performance.json.
It downloads public candles and emits timestamped raw OHLCV snapshots only.
"""
from __future__ import annotations

import json
import math
import os
import time
from pathlib import Path
from typing import Any
from urllib.parse import quote

import requests

BASE_URL = os.getenv("OURBIT_BASE_URL", "https://futures.ourbit.com").rstrip("/")
INTERVALS = {"Min1": 60_000, "Min15": 15 * 60_000, "Min60": 60 * 60_000}


def _unwrap(payload: Any) -> Any:
    if isinstance(payload, dict):
        for key in ("data", "result", "list", "rows"):
            if payload.get(key) is not None:
                return payload[key]
    return payload


def _rows(payload: Any) -> list[Any]:
    value = _unwrap(payload)
    if isinstance(value, list):
        return value
    if isinstance(value, dict):
        for key in ("list", "rows", "items"):
            if isinstance(value.get(key), list):
                return value[key]
        keys = ("time", "open", "high", "low", "close", "vol")
        if all(isinstance(value.get(k), list) for k in keys):
            n = min(len(value[k]) for k in keys)
            return [[value["time"][i], value["open"][i], value["high"][i],
                     value["low"][i], value["close"][i], value["vol"][i]] for i in range(n)]
    raise ValueError("Unrecognized OURBIT response shape")


def _number(value: Any) -> float:
    result = float(value)
    if not math.isfinite(result):
        raise ValueError("Non-finite numeric field")
    return result


def normalize_candle(row: Any) -> dict[str, float | int]:
    if isinstance(row, (list, tuple)) and len(row) >= 6:
        values = row[:6]
    elif isinstance(row, dict):
        values = [row.get("time", row.get("timestamp", row.get("t"))),
                  row.get("open", row.get("o")), row.get("high", row.get("h")),
                  row.get("low", row.get("l")), row.get("close", row.get("c")),
                  row.get("volume", row.get("vol", row.get("v", 0)))]
    else:
        raise ValueError("Invalid candle row")
    candle = {"time": int(_number(values[0])), "open": _number(values[1]),
              "high": _number(values[2]), "low": _number(values[3]),
              "close": _number(values[4]), "volume": _number(values[5])}
    o, h, low, c, v = (candle[k] for k in ("open", "high", "low", "close", "volume"))
    if candle["time"] <= 0 or min(o, h, low, c) <= 0 or v < 0 or h < max(o, c, low) or low > min(o, c):
        raise ValueError("Invalid OHLCV geometry")
    return candle


class OurbitPublicClient:
    def __init__(self, base_url: str = BASE_URL, session: requests.Session | None = None,
                 timeout: float = 15.0):
        self.base_url = base_url.rstrip("/")
        self.session = session or requests.Session()
        self.session.headers.update({"User-Agent": "ourbit-v2-research/0.1"})
        self.timeout = timeout

    def get(self, path: str, params: dict[str, Any] | None = None) -> Any:
        response = self.session.get(self.base_url + path, params=params, timeout=self.timeout)
        response.raise_for_status()
        payload = response.json()
        if isinstance(payload, dict) and payload.get("code") not in (None, 0, 200, "0", "200"):
            raise RuntimeError(f"OURBIT API error: {payload.get('code')}")
        return payload

    def symbol_audit(self, limit: int = 100) -> tuple[list[str], dict[str, Any]]:
        contracts = _rows(self.get("/api/v1/contract/detail"))
        tickers = _rows(self.get("/api/v1/contract/ticker"))
        audit: dict[str, Any] = {
            "contract_rows_received": len(contracts),
            "non_object_contract_rows": 0,
            "excluded_missing_symbol": 0,
            "excluded_not_usdt_margined": 0,
            "excluded_not_usdt_settled": 0,
            "excluded_non_usdt_symbol_suffix": 0,
            "excluded_inactive": 0,
            "excluded_hidden": 0,
            "eligible_contracts": 0,
            "eligible_contracts_without_ticker": 0,
            "ticker_rows_received": len(tickers),
            "excluded_invalid_ticker": 0,
            "selected_symbols": 0,
            "contract_type_fields_present": 0,
            "contract_type_values": {},
        }
        eligible = set()
        for item in contracts:
            if not isinstance(item, dict):
                audit["non_object_contract_rows"] += 1
                continue
            symbol = str(item.get("symbol", "")).upper()
            if not symbol:
                audit["excluded_missing_symbol"] += 1
                continue
            contract_type = str(item.get("contractType", item.get("type", ""))).strip()
            if contract_type:
                audit["contract_type_fields_present"] += 1
                audit["contract_type_values"][contract_type] = (
                    audit["contract_type_values"].get(contract_type, 0) + 1
                )
            if str(item.get("quoteCoin", "")).upper() != "USDT":
                audit["excluded_not_usdt_margined"] += 1
                continue
            if str(item.get("settleCoin", "")).upper() != "USDT":
                audit["excluded_not_usdt_settled"] += 1
                continue
            if not symbol.endswith("_USDT"):
                audit["excluded_non_usdt_symbol_suffix"] += 1
                continue
            if str(item.get("state", "0")) != "0":
                audit["excluded_inactive"] += 1
                continue
            if item.get("isHidden", False):
                audit["excluded_hidden"] += 1
                continue
            eligible.add(symbol)
        audit["eligible_contracts"] = len(eligible)
        ranked = []
        ticker_symbols = set()
        for item in tickers:
            if not isinstance(item, dict):
                continue
            symbol = str(item.get("symbol", "")).upper()
            if symbol not in eligible:
                continue
            ticker_symbols.add(symbol)
            try:
                price = _number(item.get("last", item.get("lastPrice", 0)))
                volume = _number(item.get("amount", item.get("turnover", item.get("quoteVolume", 0))) or 0)
            except (TypeError, ValueError):
                audit["excluded_invalid_ticker"] += 1
                continue
            if price > 0:
                ranked.append((symbol, volume))
            else:
                audit["excluded_invalid_ticker"] += 1
        audit["eligible_contracts_without_ticker"] = len(eligible - ticker_symbols)
        ranked.sort(key=lambda x: x[1], reverse=True)
        selected = [s for s, _ in ranked[:max(1, limit)]]
        audit["selected_symbols"] = len(selected)
        return selected, audit

    def symbols(self, limit: int = 100) -> list[str]:
        return self.symbol_audit(limit)[0]

    def candles(self, symbol: str, interval: str, count: int = 240,
                now_ms: int | None = None) -> list[dict[str, float | int]]:
        if interval not in INTERVALS:
            raise ValueError(f"Unsupported interval: {interval}")
        now = int(now_ms if now_ms is not None else time.time() * 1000)
        step = INTERVALS[interval]
        path = f"/api/v1/contract/kline/{quote(symbol, safe='')}"
        start, end = now - step * (count + 4), now
        errors = []
        rows = []
        for params in ({"interval": interval, "start": start, "end": end},
                       {"interval": interval},
                       {"interval": interval, "start": start // 1000, "end": end // 1000}):
            try:
                rows = _rows(self.get(path, params))
                if rows:
                    break
            except (ValueError, RuntimeError, requests.RequestException) as exc:
                errors.append(str(exc))
        if not rows:
            raise ValueError(f"No {interval} candles for {symbol}: {'; '.join(errors)}")
        by_time = {}
        for raw in rows:
            try:
                candle = normalize_candle(raw)
            except (ValueError, TypeError, OverflowError):
                continue
            # Normalize seconds timestamps if an API variant returns them.
            if candle["time"] < 10_000_000_000:
                candle["time"] *= 1000
            if candle["time"] + step <= now:
                by_time[candle["time"]] = candle
        result = [by_time[t] for t in sorted(by_time)]
        if len(result) < min(30, count):
            raise ValueError(f"Insufficient closed candles for {symbol} {interval}: {len(result)}")
        return result[-count:]


def collect_snapshot(output: str = "v2_market_snapshot.json", limit: int = 30,
                     count: int = 240, client: OurbitPublicClient | None = None) -> dict[str, Any]:
    client = client or OurbitPublicClient()
    snapshot: dict[str, Any] = {
        "schema": "ourbit-v2-raw-ohlcv-1",
        "collected_at_ms": int(time.time() * 1000),
        "source": "public OURBIT futures API",
        "symbols": {},
        "errors": {},
        "universe_audit": {},
    }
    selected_symbols, audit = client.symbol_audit(limit=limit)
    snapshot["universe_audit"] = audit
    for symbol in selected_symbols:
        snapshot["symbols"][symbol] = {}
        for interval in INTERVALS:
            try:
                snapshot["symbols"][symbol][interval] = client.candles(symbol, interval, count=count)
            except Exception as exc:
                snapshot["errors"][f"{symbol}:{interval}"] = str(exc)
        if not snapshot["symbols"][symbol]:
            del snapshot["symbols"][symbol]
    Path(output).write_text(json.dumps(snapshot, separators=(",", ":")), encoding="utf-8")
    return snapshot


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description="Collect fresh public OURBIT V2 OHLCV data")
    parser.add_argument("--output", default="v2_market_snapshot.json")
    parser.add_argument("--symbols", type=int, default=30)
    parser.add_argument("--candles", type=int, default=240)
    args = parser.parse_args()
    result = collect_snapshot(args.output, args.symbols, args.candles)
    print(f"snapshot={args.output} symbols={len(result['symbols'])} errors={len(result['errors'])}")
