import unittest

import scanner


class CandleDataQualityTests(unittest.TestCase):
    def candle(self, timestamp, **overrides):
        row = {
            "time": timestamp,
            "open": 10.0,
            "high": 12.0,
            "low": 9.0,
            "close": 11.0,
            "volume": 100.0,
        }
        row.update(overrides)
        return row

    def test_accepts_valid_ohlcv_candle(self):
        self.assertTrue(scanner.valid_ohlcv_candle(self.candle(1_700_000_000)))

    def test_rejects_ohlc_prices_outside_reported_range(self):
        self.assertFalse(scanner.valid_ohlcv_candle(
            self.candle(1_700_000_000, open=13.0)
        ))
        self.assertFalse(scanner.valid_ohlcv_candle(
            self.candle(1_700_000_000, close=8.0)
        ))

    def test_rejects_nonpositive_prices_and_negative_volume(self):
        self.assertFalse(scanner.valid_ohlcv_candle(
            self.candle(1_700_000_000, low=0.0)
        ))
        self.assertFalse(scanner.valid_ohlcv_candle(
            self.candle(1_700_000_000, volume=-1.0)
        ))

    def test_rejects_nonfinite_values_and_invalid_timestamps(self):
        self.assertFalse(scanner.valid_ohlcv_candle(
            self.candle(0)
        ))
        self.assertFalse(scanner.valid_ohlcv_candle(
            self.candle(1_700_000_000, volume=float("nan"))
        ))

    def test_deduplicates_and_sorts_candles_by_timestamp(self):
        earlier = self.candle(2000)
        duplicate_old = self.candle(1000, close=10.5)
        duplicate_new = self.candle(1000, close=10.8)
        cleaned = scanner.clean_ohlcv_candles(
            [earlier, duplicate_old, duplicate_new]
        )
        self.assertEqual([item["time"] for item in cleaned], [1000, 2000])
        self.assertEqual(cleaned[0]["close"], 10.8)


if __name__ == "__main__":
    unittest.main()
