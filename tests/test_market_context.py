import unittest

from market_context import build_market_context, classify_market_regime


class MarketContextTests(unittest.TestCase):
    def test_regime_classification(self):
        self.assertEqual(classify_market_regime(120, 110, 100, 25, 0.01), "trend_up")
        self.assertEqual(classify_market_regime(80, 90, 100, 25, 0.01), "trend_down")
        self.assertEqual(classify_market_regime(100, 101, 99, 15, 0.01), "range")
        self.assertEqual(classify_market_regime(100, 101, 99, 25, 0.01), "transition")
        self.assertEqual(classify_market_regime(100, 101, 99, 25, 0.04), "high_volatility")
        self.assertEqual(classify_market_regime(float("nan"), 101, 99, 25, 0.01), "unknown")

    def test_snapshot_is_versioned_and_keeps_missing_flow_explicit(self):
        snapshot = build_market_context(
            close_4h=120, ema50_4h=110, ema200_4h=100,
            ema20_1h=105, ema50_1h=100, ema20_15m=102,
            close_15m=104, open_15m=101, high_15m=106, low_15m=100,
            current_volume=150, average_volume=100, rsi_15m=62,
            adx_15m=24, atr_15m=1.2, entry=104, vwap_15m=103,
            btc_bias="صعودی", depth_imbalance=None,
            trade_imbalance=0.2, funding_rate=None,
        )
        self.assertEqual(snapshot["schema_version"], 1)
        self.assertEqual(snapshot["regime"], "trend_up")
        self.assertEqual(snapshot["volume"]["ratio"], 1.5)
        self.assertIsNone(snapshot["flow"]["depth_imbalance"])
        self.assertFalse(snapshot["data_quality"]["depth_available"])
        self.assertEqual(snapshot["btc_bias_4h"], "صعودی")


if __name__ == "__main__":
    unittest.main()
