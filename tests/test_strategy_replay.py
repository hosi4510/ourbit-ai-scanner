import unittest

from strategy_replay import INTERVAL_MS, load_candles


class PointInTimeReplayTests(unittest.TestCase):
    def test_interval_close_times_are_explicit(self):
        self.assertEqual(INTERVAL_MS["Min15"], 900_000)
        self.assertEqual(INTERVAL_MS["Min60"], 3_600_000)
        self.assertEqual(INTERVAL_MS["Hour4"], 14_400_000)

    def test_loader_groups_by_symbol_and_interval(self):
        import json
        import tempfile
        from pathlib import Path
        rows = [
            {"symbol": "BTC_USDT", "interval": "Min15", "time": 900000,
             "open": 1, "high": 2, "low": 0.5, "close": 1.5, "volume": 10},
            {"symbol": "BTC_USDT", "interval": "Hour4", "time": 0,
             "open": 1, "high": 2, "low": 0.5, "close": 1.5, "volume": 10},
        ]
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "candles.jsonl"
            path.write_text("\\n".join(json.dumps(row) for row in rows), encoding="utf-8")
            grouped = load_candles(path)
        self.assertEqual(len(grouped[("BTC_USDT", "Min15")]), 1)
        self.assertEqual(len(grouped[("BTC_USDT", "Hour4")]), 1)

    def test_loader_rejects_duplicate_timestamps(self):
        import json
        import tempfile
        from pathlib import Path
        row = {"symbol": "BTC_USDT", "interval": "Min15", "time": 900000,
               "open": 1, "high": 2, "low": 0.5, "close": 1.5, "volume": 10}
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "candles.jsonl"
            path.write_text(json.dumps(row) + "\\n" + json.dumps(row), encoding="utf-8")
            with self.assertRaises(ValueError):
                load_candles(path)


if __name__ == "__main__":
    unittest.main()
