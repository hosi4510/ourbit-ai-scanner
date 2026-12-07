"""Point-in-time replay of the actual scanner against closed historical candles.

The report includes directional candidate and quality-gate rejection diagnostics.

This imports scanner.analyze and supplies only candles closed by each replay
timestamp. Live ticker, order-flow and funding inputs are unavailable historically
and are explicitly replaced by last closed price / null values.
"""
from __future__ import annotations

import argparse
import json
from collections import Counter, defaultdict
from pathlib import Path
from unittest.mock import patch

import backtest
import scanner

INTERVAL_MS = {"Min15": 900_000, "Min60": 3_600_000, "Hour4": 14_400_000}
SCANNER_INTERVAL = {"Min15": "Min15", "Min60": "Min60", "Hour4": "Hour4"}


def load_candles(path):
    grouped = defaultdict(list)
    with Path(path).open(encoding="utf-8") as handle:
        for line_no, line in enumerate(handle, 1):
            if not line.strip():
                continue
            row = json.loads(line)
            interval = row.get("interval")
            if interval not in INTERVAL_MS:
                continue
            grouped[(str(row["symbol"]), interval)].append(row)
    for key in grouped:
        grouped[key].sort(key=lambda row: int(row["time"]))
        stamps = [int(row["time"]) for row in grouped[key]]
        if len(stamps) != len(set(stamps)):
            raise ValueError(f"Duplicate timestamps in {key}")
    return grouped


def _metrics(trades, unresolved):
    return backtest._metrics(trades, unresolved)


def replay(candles_by_key, fee_rate=0.0006, slippage_rate=0.0005,
           max_holding_bars=96, min_history_4h=220):
    symbols = sorted({symbol for symbol, interval in candles_by_key if interval == "Min15"})
    btc_4h = candles_by_key.get(("BTC_USDT", "Hour4"), [])
    reports = {}
    all_trades = []
    total_unresolved = 0
    accepted_by_side = Counter()
    rejected_by_side = Counter()
    rejection_reasons = Counter()

    for symbol in symbols:
        m15_all = candles_by_key.get((symbol, "Min15"), [])
        h1_all = candles_by_key.get((symbol, "Min60"), [])
        h4_all = candles_by_key.get((symbol, "Hour4"), [])
        if not m15_all or len(h4_all) < min_history_4h or len(h1_all) < 80:
            reports[symbol] = {"status": "insufficient_history", "trades": 0}
            continue

        h1_cursor = h4_cursor = 0
        blocked_until_ms = -1
        symbol_trades = []
        unresolved = 0
        accepted_candidates = 0
        analysis_errors = 0
        symbol_accepted_by_side = Counter()
        symbol_rejected_by_side = Counter()

        for index, signal_bar in enumerate(m15_all):
            signal_time = int(signal_bar["time"])
            signal_close_time = signal_time + INTERVAL_MS["Min15"]
            if signal_time <= blocked_until_ms:
                continue

            while h1_cursor < len(h1_all) and int(h1_all[h1_cursor]["time"]) + INTERVAL_MS["Min60"] <= signal_close_time:
                h1_cursor += 1
            while h4_cursor < len(h4_all) and int(h4_all[h4_cursor]["time"]) + INTERVAL_MS["Hour4"] <= signal_close_time:
                h4_cursor += 1
            h1 = h1_all[:h1_cursor]
            h4 = h4_all[:h4_cursor]
            m15 = m15_all[:index + 1]
            if len(m15) < 60 or len(h1) < 80 or len(h4) < min_history_4h:
                continue

            def point_in_time_candles(requested_symbol, interval, count):
                source = m15 if interval == "Min15" and requested_symbol == symbol else (
                    h1 if interval == "Min60" and requested_symbol == symbol else
                    h4 if interval == "Hour4" and requested_symbol == symbol else None
                )
                if source is None:
                    if requested_symbol == "BTC_USDT" and interval == "Hour4":
                        btc_available = [c for c in btc_4h if int(c["time"]) + INTERVAL_MS["Hour4"] <= signal_close_time]
                        source = btc_available
                    else:
                        source = candles_by_key.get((requested_symbol, interval), [])
                        source = [c for c in source if int(c["time"]) + INTERVAL_MS[interval] <= signal_close_time]
                if len(source) < min(count, 60):
                    raise ValueError(f"Insufficient point-in-time {interval} candles for {requested_symbol}")
                return source[-count:]

            def point_in_time_price(requested_symbol):
                if requested_symbol != symbol:
                    raise ValueError("Historical replay only supplies the active symbol close")
                return float(m15[-1]["close"])

            def historical_optional_data(_requested_symbol):
                return {"depth_imbalance": None, "trade_imbalance": None, "funding_rate": None}

            def historical_btc_bias():
                source = [c for c in btc_4h if int(c["time"]) + INTERVAL_MS["Hour4"] <= signal_close_time]
                if len(source) < 200:
                    return "ناموجود"
                closes = [float(c["close"]) for c in source[-220:]]
                fast, slow = scanner.ema(closes, 50), scanner.ema(closes, 200)
                if closes[-1] > fast > slow:
                    return "صعودی"
                if closes[-1] < fast < slow:
                    return "نزولی"
                return "خنثی"

            scanner.QUALITY_GATE_AUDIT = []
            try:
                with patch.object(scanner, "get_candles", side_effect=point_in_time_candles) as _p1, patch.object(scanner, "get_live_price", side_effect=point_in_time_price) as _p2, patch.object(scanner, "optional_market_data", side_effect=historical_optional_data) as _p3, patch.object(scanner, "btc_market_bias", side_effect=historical_btc_bias):
                    candidate = scanner.analyze(symbol)
            except Exception:
                analysis_errors += 1
                continue

            # Capture only deterministic quality-gate rejections from this
            # point-in-time decision. Other no-setup conditions are not
            # mislabelled as quality-gate rejections.
            for rejected in scanner.QUALITY_GATE_AUDIT:
                rejected_side = rejected.get("side", "UNKNOWN")
                reason = rejected.get("rejection_reason", "unspecified")
                rejected_by_side[rejected_side] += 1
                symbol_rejected_by_side[rejected_side] += 1
                rejection_reasons[reason] += 1

            if not candidate:
                continue
            accepted_candidates += 1
            accepted_by_side[candidate["side"]] += 1
            symbol_accepted_by_side[candidate["side"]] += 1
            signal = {
                "symbol": symbol,
                "side": candidate["side"],
                "signal_time_ms": signal_time,
                "reference_entry": candidate["entry"],
                "stop": candidate["stop"],
                "tp1": candidate["tp1"],
                "tp2": candidate["tp2"],
                "interval": "Min15",
            }
            future = m15_all[index + 1:]
            outcome = backtest.simulate_signal(
                signal, future, fee_rate=fee_rate,
                slippage_rate=slippage_rate,
                max_holding_bars=max_holding_bars,
            )
            if outcome is None:
                unresolved += 1
                total_unresolved += 1
                # Do not generate overlapping alerts while this candidate's
                # outcome cannot be resolved from the available history.
                blocked_until_ms = int(m15_all[-1]["time"])
                continue
            outcome["quality_score"] = candidate["quality_score"]
            outcome["adx"] = candidate["adx"]
            outcome["tp1_r"] = candidate["tp1_r"]
            symbol_trades.append(outcome)
            all_trades.append(outcome)
            blocked_until_ms = int(outcome["exit_time_ms"])

        reports[symbol] = {
            "status": "ok",
            "candidate_count": accepted_candidates,
            "accepted_by_side": dict(symbol_accepted_by_side),
            "quality_gate_rejections_by_side": dict(symbol_rejected_by_side),
            "analysis_error_count": analysis_errors,
            "metrics": _metrics(symbol_trades, unresolved),
            "trades": len(symbol_trades),
        }

    by_side = {}
    for side in ("LONG", "SHORT"):
        subset = [trade for trade in all_trades if trade["side"] == side]
        by_side[side] = _metrics(subset, 0)

    ordered = sorted(all_trades, key=lambda trade: trade["signal_time_ms"])
    n = len(ordered)
    a, b = int(n * 0.70), int(n * 0.85)
    slices = {
        "train": ordered[:a],
        "validation": ordered[a:b],
        "test": ordered[b:],
    }
    chronological = {name: _metrics(rows, 0) for name, rows in slices.items()}

    return {
        "schema_version": 1,
        "scope": "point_in_time_replay_of_scanner_analyze",
        "important_limitations": [
            "Only closed OHLCV candles are used; live ticker is replaced by the latest closed 15m close.",
            "Historical order-book, trade-flow and funding data are unavailable and are set to null.",
            "BTC bias uses only BTC 4h candles closed by the replay timestamp.",
            "Funding payments, portfolio margin, liquidation, contract multipliers and exact exchange fills are not modeled.",
            "Signals are evaluated sequentially per symbol; portfolio-wide concurrent exposure is not modeled.",
            "Results depend on historical candle coverage and exchange API semantics; inspect coverage before interpreting metrics.",
        ],
        "assumptions": {
            "entry_reference": "last closed 15m close, matching replay-time ticker proxy",
            "signal_bar": "latest 15m candle is included only after its close time",
            "higher_timeframes": "only candles whose close time is at or before the 15m decision time",
            "execution": "next 15m open, adverse slippage, stop-first on same-bar ambiguity, fees",
            "overlap": "one unresolved signal per symbol at a time",
        },
        "summary": {
            "symbol_count": len(symbols),
            "trade_count": len(all_trades),
            "unresolved_count": total_unresolved,
            "overall": _metrics(all_trades, total_unresolved),
            "by_side": by_side,
            "accepted_candidates_by_side": dict(accepted_by_side),
            "quality_gate_rejections_by_side": dict(rejected_by_side),
            "quality_gate_rejection_reasons": dict(rejection_reasons),
            "chronological_slices": chronological,
        },
        "per_symbol": reports,
        "trades": all_trades,
    }


def main():
    parser = argparse.ArgumentParser(description="Point-in-time OURBIT scanner replay")
    parser.add_argument("--candles", required=True, help="Combined JSONL file with Min15, Min60 and Hour4 candles")
    parser.add_argument("--output", default="scanner_replay_report.json")
    parser.add_argument("--fee-rate", type=float, default=0.0006)
    parser.add_argument("--slippage-rate", type=float, default=0.0005)
    parser.add_argument("--max-holding-bars", type=int, default=96)
    args = parser.parse_args()
    report = replay(load_candles(args.candles), args.fee_rate, args.slippage_rate, args.max_holding_bars)
    Path(args.output).write_text(json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    print(json.dumps(report["summary"], ensure_ascii=False, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
