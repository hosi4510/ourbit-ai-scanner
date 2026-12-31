import unittest

from signal_v2 import build_candidate, candidate_to_dict, format_telegram_preview
from strategy_v2_price_action import StrategyConfig


def bullish_setup_candles():
    # 20-bar range, sweep below its low and reclaim, then bullish displacement
    # through the local swing high. All values are deterministic synthetic data.
    candles = []
    for i in range(20):
        base = 100.0 + (i % 3) * 0.1
        candles.append({"open": base, "high": 101.0, "low": 99.0,
                        "close": base + 0.05, "volume": 10.0})
    candles.append({"open": 99.0, "high": 100.0, "low": 97.5,
                    "close": 99.5, "volume": 12.0})
    candles.append({"open": 99.6, "high": 103.0, "low": 99.4,
                    "close": 102.8, "volume": 14.0})
    return candles


class SignalV2Tests(unittest.TestCase):
    def test_builds_long_candidate_from_latest_confirmed_setup(self):
        candidate = build_candidate("BTC_USDT", "Min15", bullish_setup_candles())
        self.assertIsNotNone(candidate)
        self.assertEqual(candidate.side, "LONG")
        self.assertGreater(candidate.entry, candidate.stop)
        self.assertGreater(candidate.target_2, candidate.target_1)
        self.assertEqual(candidate.status, "PAPER_CANDIDATE")

    def test_rejects_non_usdt_or_unsupported_timeframe(self):
        candles = bullish_setup_candles()
        self.assertIsNone(build_candidate("BTC_USDC", "Min15", candles))
        self.assertIsNone(build_candidate("BTC_USDT", "Min5", candles))

    def test_preview_is_explicitly_paper_only(self):
        candidate = build_candidate("BTC_USDT", "Min15", bullish_setup_candles())
        self.assertIsNotNone(candidate)
        preview = format_telegram_preview(candidate)
        self.assertIn("فقط هشدار کاغذی", preview)
        self.assertIn("معامله خودکار: غیرفعال", preview)

    def test_serialization_is_json_friendly(self):
        candidate = build_candidate("BTC_USDT", "Min15", bullish_setup_candles())
        self.assertIsNotNone(candidate)
        data = candidate_to_dict(candidate)
        self.assertEqual(data["symbol"], "BTC_USDT")
        self.assertEqual(data["side"], "LONG")

    def test_invalid_targets_raise(self):
        with self.assertRaises(ValueError):
            build_candidate("BTC_USDT", "Min15", bullish_setup_candles(),
                            target_1_r=2.0, target_2_r=1.5)


if __name__ == "__main__":
    unittest.main()
