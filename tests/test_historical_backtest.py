import tempfile
import unittest
from pathlib import Path

from historical_data import merge_jsonl, normalize_candle
from backtest import chronological_split, run_backtest, simulate_signal


class HistoricalDataTests(unittest.TestCase):
    def test_normalizes_seconds_to_milliseconds(self):
        row = normalize_candle([1700000000, 10, 12, 9, 11, 100], "X_USDT", "Min15")
        self.assertEqual(row["time"], 1700000000000)
        self.assertEqual(row["symbol"], "X_USDT")

    def test_jsonl_merge_is_idempotent(self):
        rows = [
            {"symbol": "X_USDT", "interval": "Min15", "time": 1000, "open": 1, "high": 2, "low": 1, "close": 2, "volume": 5},
            {"symbol": "X_USDT", "interval": "Min15", "time": 1000, "open": 1, "high": 2, "low": 1, "close": 2, "volume": 5},
        ]
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "candles.jsonl"
            self.assertEqual(merge_jsonl(path, rows), 1)
            self.assertEqual(merge_jsonl(path, rows), 1)


class BacktestTests(unittest.TestCase):
    def test_entry_is_strictly_after_signal_timestamp(self):
        signal = {"symbol": "X_USDT", "side": "LONG", "signal_time_ms": 1000,
                  "reference_entry": 100, "stop": 95, "tp1": 105, "tp2": 110}
        candles = [
            {"symbol": "X_USDT", "time": 1000, "open": 100, "high": 120, "low": 80, "close": 100},
            {"symbol": "X_USDT", "time": 2000, "open": 100, "high": 101, "low": 99, "close": 100},
            {"symbol": "X_USDT", "time": 3000, "open": 100, "high": 100, "low": 99, "close": 100},
        ]
        result = simulate_signal(signal, candles, fee_rate=0, slippage_rate=0, max_holding_bars=1)
        self.assertEqual(result["entry_time_ms"], 2000)

    def test_stop_wins_ambiguous_same_bar(self):
        signal = {"symbol": "X_USDT", "side": "LONG", "signal_time_ms": 1000,
                  "reference_entry": 100, "stop": 95, "tp1": 105, "tp2": 110}
        candles = [
            {"symbol": "X_USDT", "time": 2000, "open": 100, "high": 112, "low": 94, "close": 108},
        ]
        result = simulate_signal(signal, candles, fee_rate=0, slippage_rate=0)
        self.assertEqual(result["exit_reason"], "SL")
        self.assertAlmostEqual(result["gross_r"], -1.0)

    def test_missing_bar_makes_path_unresolved(self):
        signal = {"symbol": "X_USDT", "side": "LONG", "interval": "Min15",
                  "signal_time_ms": 900000, "reference_entry": 100,
                  "stop": 95, "tp1": 105, "tp2": 110}
        candles = [
            {"symbol": "X_USDT", "interval": "Min15", "time": 1800000,
             "open": 100, "high": 101, "low": 99, "close": 100},
            {"symbol": "X_USDT", "interval": "Min15", "time": 3600000,
             "open": 100, "high": 112, "low": 99, "close": 110},
        ]
        self.assertIsNone(simulate_signal(signal, candles))

    def test_multi_symbol_dataset_allows_same_timestamp(self):
        candles = [
            {"symbol": "X_USDT", "time": 2000, "open": 100, "high": 101, "low": 99, "close": 100},
            {"symbol": "Y_USDT", "time": 2000, "open": 200, "high": 201, "low": 199, "close": 200},
        ]
        report = run_backtest([], candles)
        self.assertEqual(report["metrics"]["trade_count"], 0)

    def test_partial_tp1_then_stop(self):
        signal = {"symbol": "X_USDT", "side": "LONG", "signal_time_ms": 1000,
                  "reference_entry": 100, "stop": 95, "tp1": 105, "tp2": 110}
        candles = [
            {"symbol": "X_USDT", "time": 2000, "open": 100, "high": 106, "low": 99, "close": 105},
            {"symbol": "X_USDT", "time": 3000, "open": 105, "high": 106, "low": 94, "close": 96},
        ]
        result = simulate_signal(signal, candles, fee_rate=0, slippage_rate=0)
        self.assertEqual(result["exit_reason"], "SL")
        self.assertAlmostEqual(result["gross_r"], 0.0)

    def test_slippage_is_not_charged_twice(self):
        signal = {"symbol": "X_USDT", "side": "LONG", "signal_time_ms": 1000,
                  "reference_entry": 100, "stop": 95, "tp1": 105, "tp2": 110}
        candles = [
            {"symbol": "X_USDT", "time": 2000, "open": 100, "high": 100, "low": 94, "close": 95},
        ]
        result = simulate_signal(signal, candles, fee_rate=0, slippage_rate=0.001)
        self.assertEqual(result["estimated_cost_r"], 0.0)
        self.assertLess(result["gross_r"], -1.0)

    def test_truncated_forward_history_is_unresolved(self):
        signal = {"symbol": "X_USDT", "side": "LONG", "signal_time_ms": 1000,
                  "reference_entry": 100, "stop": 95, "tp1": 105, "tp2": 110}
        candles = [
            {"symbol": "X_USDT", "time": 2000, "open": 100, "high": 101, "low": 99, "close": 100},
        ]
        self.assertIsNone(simulate_signal(signal, candles, max_holding_bars=3))

    def test_no_future_bar_is_unresolved(self):
        signal = {"symbol": "X_USDT", "side": "SHORT", "signal_time_ms": 2000,
                  "reference_entry": 100, "stop": 105, "tp1": 95, "tp2": 90}
        candles = [{"symbol": "X_USDT", "time": 2000, "open": 100, "high": 101, "low": 99, "close": 100}]
        report = run_backtest([signal], candles)
        self.assertEqual(report["metrics"]["unresolved_count"], 1)
        self.assertEqual(report["metrics"]["trade_count"], 0)

    def test_chronological_split_never_shuffles(self):
        items = [{"signal_time_ms": i} for i in range(20, 0, -1)]
        split = chronological_split(items)
        self.assertEqual([x["signal_time_ms"] for x in split["train"]], list(range(1, 15)))
        self.assertEqual([x["signal_time_ms"] for x in split["test"]], [18, 19, 20])


if __name__ == "__main__":
    unittest.main()
