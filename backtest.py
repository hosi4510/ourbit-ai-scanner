"""Conservative event-driven execution simulator for precomputed signal candidates.

Signals must be generated independently from candles using point-in-time features.
Entries occur at the first bar strictly after signal_time_ms. This module does not
reconstruct scanner signals and must not be described as a full strategy backtest
until a no-lookahead strategy adapter has been implemented and validated.
"""
from __future__ import annotations

import argparse
import json
import math
import statistics
from pathlib import Path
from typing import Any


def _number(value, name):
    result = float(value)
    if not math.isfinite(result):
        raise ValueError(f"{name} must be finite")
    return result


def _validate_candles(candles):
    ordered = sorted(candles, key=lambda row: (str(row.get("symbol", "")), str(row.get("interval", "")), int(row["time"])))
    seen = set()
    for candle in ordered:
        stamp = int(candle["time"])
        key = (str(candle.get("symbol", "")), str(candle.get("interval", "")), stamp)
        if key in seen:
            raise ValueError(f"Duplicate candle timestamp for {key[0]}: {stamp}")
        seen.add(key)
        o, h, low, close = (_number(candle[k], k) for k in ("open", "high", "low", "close"))
        if min(o, h, low, close) <= 0 or h < max(o, low, close) or low > min(o, h, close):
            raise ValueError(f"Invalid OHLC values at {stamp}")
    return ordered


def _metrics(trades, unresolved):
    values = [trade["net_r"] for trade in trades]
    wins = [value for value in values if value > 0]
    losses = [value for value in values if value < 0]
    gross_win, gross_loss = sum(wins), abs(sum(losses))
    equity = peak = max_drawdown = 0.0
    for value in values:
        equity += value
        peak = max(peak, equity)
        max_drawdown = max(max_drawdown, peak - equity)
    return {
        "trade_count": len(values),
        "unresolved_count": unresolved,
        "win_rate": round(len(wins) / len(values), 4) if values else None,
        "expectancy_r": round(statistics.fmean(values), 4) if values else None,
        "median_r": round(statistics.median(values), 4) if values else None,
        "profit_factor": round(gross_win / gross_loss, 4) if gross_loss else None,
        "max_drawdown_r": round(max_drawdown, 4),
        "gross_profit_r": round(gross_win, 4),
        "gross_loss_r": round(gross_loss, 4),
    }


def simulate_signal(signal, candles, fee_rate=0.0006, slippage_rate=0.0005, max_holding_bars=96):
    side = str(signal["side"]).upper()
    if side not in ("LONG", "SHORT"):
        raise ValueError("side must be LONG or SHORT")
    signal_time = int(signal["signal_time_ms"])
    stop = _number(signal["stop"], "stop")
    tp1 = _number(signal["tp1"], "tp1")
    tp2 = _number(signal["tp2"], "tp2")
    symbol = str(signal["symbol"])
    risk_distance = abs(_number(signal["reference_entry"], "reference_entry") - stop)
    if risk_distance <= 0:
        raise ValueError("reference_entry and stop must differ")
    if fee_rate < 0 or slippage_rate < 0 or max_holding_bars < 1:
        raise ValueError("Costs must be non-negative and max_holding_bars positive")

    selected_interval = str(signal.get("interval", "Min15"))
    bars = [bar for bar in candles if str(bar.get("symbol", symbol)) == symbol
            and str(bar.get("interval", selected_interval)) == selected_interval
            and int(bar["time"]) > signal_time]
    if not bars:
        return None
    interval_ms = {"Min1": 60_000, "Min5": 300_000, "Min15": 900_000,
                   "Min60": 3_600_000, "Hour4": 14_400_000}.get(str(signal.get("interval", "Min15")))
    if interval_ms is not None and "interval" in bars[0]:
        if int(bars[0]["time"]) != signal_time + interval_ms:
            return None
    entry_bar = bars[0]
    raw_entry = _number(entry_bar["open"], "entry open")
    entry = raw_entry * (1 + slippage_rate if side == "LONG" else 1 - slippage_rate)
    risk = abs(entry - stop)
    if risk <= 0:
        raise ValueError("Entry is at the stop")
    if (side == "LONG" and (tp1 <= entry or tp2 <= entry or stop >= entry)) or (
        side == "SHORT" and (tp1 >= entry or tp2 >= entry or stop <= entry)
    ):
        raise ValueError("Signal levels are not ordered correctly for side")

    tp1_done = False
    realized_gross_r = 0.0
    exit_reason = "TIME_EXIT"
    exit_time = None
    last_bar = None
    previous_stamp = None
    for bar in bars[:max_holding_bars]:
        stamp = int(bar["time"])
        if interval_ms is not None and "interval" in bar and previous_stamp is not None:
            if stamp != previous_stamp + interval_ms:
                return None
        previous_stamp = stamp
        last_bar = bar
        high, low = _number(bar["high"], "high"), _number(bar["low"], "low")
        open_price, close = _number(bar["open"], "open"), _number(bar["close"], "close")
        stamp = int(bar["time"])
        if side == "LONG":
            stop_hit = low <= stop
            tp1_hit = high >= tp1
            tp2_hit = high >= tp2
        else:
            stop_hit = high >= stop
            tp1_hit = low <= tp1
            tp2_hit = low <= tp2

        # If stop and any target are both touched in one OHLC bar, assume stop first.
        if stop_hit:
            stop_fill = min(open_price, stop) if side == "LONG" else max(open_price, stop)
            exit_fill = stop_fill * (1 - slippage_rate if side == "LONG" else 1 + slippage_rate)
            if tp1_done:
                # TP1's half was already booked on the bar that first reached it.
                realized_gross_r += 0.5 * ((exit_fill - entry) / risk if side == "LONG" else (entry - exit_fill) / risk)
            else:
                realized_gross_r = ((exit_fill - entry) / risk if side == "LONG" else (entry - exit_fill) / risk)
            exit_reason, exit_time = "SL", stamp
            break

        if not tp1_done and tp1_hit:
            tp1_done = True
            realized_gross_r += 0.5 * ((tp1 - entry) / risk if side == "LONG" else (entry - tp1) / risk)
        if tp1_done and tp2_hit:
            realized_gross_r += 0.5 * ((tp2 - entry) / risk if side == "LONG" else (entry - tp2) / risk)
            exit_reason, exit_time = "TP2", stamp
            break
    else:
        if len(bars) < max_holding_bars:
            # End-of-file is not a legitimate time exit; the future path is missing.
            return None
        if last_bar is not None:
            close = _number(last_bar["close"], "close")
            exit_fill = close * (1 - slippage_rate if side == "LONG" else 1 + slippage_rate)
            remaining = 0.5 if tp1_done else 1.0
            remaining_r = (exit_fill - entry) / risk if side == "LONG" else (entry - exit_fill) / risk
            realized_gross_r += remaining * remaining_r
            exit_time = int(last_bar["time"])

    # Slippage is already reflected in entry/exit fill prices; subtract fees only.
    cost_r = (2 * fee_rate) * entry / risk
    net_r = realized_gross_r - cost_r
    return {
        "symbol": symbol,
        "side": side,
        "signal_time_ms": signal_time,
        "entry_time_ms": int(entry_bar["time"]),
        "exit_time_ms": exit_time,
        "entry_price": round(entry, 12),
        "exit_reason": exit_reason,
        "tp1_hit": tp1_done,
        "gross_r": round(realized_gross_r, 6),
        "estimated_cost_r": round(cost_r, 6),
        "net_r": round(net_r, 6),
        "execution_model": "next_bar_open; adverse_slippage; stop_first_if_same_bar",
    }


def run_backtest(signals, candles, fee_rate=0.0006, slippage_rate=0.0005, max_holding_bars=96):
    bars = _validate_candles(candles)
    ordered_signals = sorted(signals, key=lambda row: int(row["signal_time_ms"]))
    trades, unresolved = [], 0
    for signal in ordered_signals:
        result = simulate_signal(signal, bars, fee_rate, slippage_rate, max_holding_bars)
        if result is None:
            unresolved += 1
        else:
            trades.append(result)
    return {
        "schema_version": 1,
        "scope": "event_simulation_only_not_full_scanner_backtest",
        "assumptions": {
            "entry": "first candle with timestamp strictly greater than signal_time_ms, filled at open",
            "same_bar_stop_target": "stop is assumed first; conservative OHLC ambiguity handling",
            "partial_exit": "50% at TP1, 50% at TP2 or later stop/time exit",
            "costs": "fee_rate and slippage_rate are applied on entry and exit notional",
            "funding": "not modeled; add verified historical funding before relying on results",
            "concurrency": "signals are evaluated independently; portfolio overlap and capital constraints are not modeled",
        },
        "metrics": _metrics(trades, unresolved),
        "trades": trades,
    }


def chronological_split(items, train_ratio=0.70, validation_ratio=0.15):
    if train_ratio <= 0 or validation_ratio <= 0 or train_ratio + validation_ratio >= 1:
        raise ValueError("Invalid chronological split ratios")
    ordered = sorted(items, key=lambda item: int(item["signal_time_ms"]))
    n = len(ordered)
    train_end = int(n * train_ratio)
    validation_end = train_end + int(n * validation_ratio)
    return {
        "train": ordered[:train_end],
        "validation": ordered[train_end:validation_end],
        "test": ordered[validation_end:],
        "method": "chronological_no_shuffle",
    }


def main():
    parser = argparse.ArgumentParser(description="Simulate precomputed OURBIT signal candidates")
    parser.add_argument("--signals", required=True, help="JSON file containing a list of signal candidates")
    parser.add_argument("--candles", required=True, help="JSONL candle file from historical_data.py")
    parser.add_argument("--output", default="backtest_report.json")
    parser.add_argument("--fee-rate", type=float, default=0.0006)
    parser.add_argument("--slippage-rate", type=float, default=0.0005)
    parser.add_argument("--max-holding-bars", type=int, default=96)
    args = parser.parse_args()
    signals = json.loads(Path(args.signals).read_text(encoding="utf-8"))
    candles = [json.loads(line) for line in Path(args.candles).read_text(encoding="utf-8").splitlines() if line.strip()]
    report = run_backtest(signals, candles, args.fee_rate, args.slippage_rate, args.max_holding_bars)
    Path(args.output).write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report["metrics"], ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
