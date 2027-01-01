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
        candidate = build_candidate("BTC_USDT", "Min1", bullish_setup_candles())
        self.assertIsNotNone(candidate)
        self.assertEqual(candidate.timeframe, "Min1")
        self.assertEqual(candidate.side, "LONG")
        self.assertGreater(candidate.entry, candidate.stop)
        self.assertGreater(candidate.target_2, candidate.target_1)
        self.assertEqual(candidate.status, "PAPER_CANDIDATE")

    def test_accepts_one_candle_after_confirmation_if_structure_holds(self):
        candles = bullish_setup_candles()
        candles.append({"open": 102.7, "high": 103.2, "low": 102.4,
                        "close": 103.0, "volume": 11.0})
        candidate = build_candidate("BTC_USDT", "Min15", candles)
        self.assertIsNotNone(candidate)
        self.assertEqual(candidate.displacement_index, len(candles) - 2)
        self.assertEqual(candidate.entry, candles[-1]["close"])

    def test_rejects_recent_setup_if_structure_is_lost(self):
        candles = bullish_setup_candles()
        candles.append({"open": 102.7, "high": 103.0, "low": 99.8,
                        "close": 100.5, "volume": 11.0})
        self.assertIsNone(build_candidate("BTC_USDT", "Min15", candles))

    def test_rejects_confirmation_older_than_configured_window(self):
        candles = bullish_setup_candles()
        candles.extend([
            {"open": 102.7, "high": 103.2, "low": 102.4, "close": 103.0, "volume": 11.0},
            {"open": 103.0, "high": 103.3, "low": 102.7, "close": 103.1, "volume": 11.0},
            {"open": 103.1, "high": 103.4, "low": 102.8, "close": 103.2, "volume": 11.0},
        ])
        self.assertIsNone(build_candidate("BTC_USDT", "Min15", candles, max_confirmation_age=2))

    def test_rejects_non_usdt_or_unsupported_timeframe(self):
        candles = bullish_setup_candles()
        self.assertIsNone(build_candidate("BTC_USDC", "Min15", candles))
        self.assertIsNone(build_candidate("BTC_USDT", "Min5", candles))

    def test_preview_is_explicitly_paper_only(self):
        candidate = build_candidate("BTC_USDT", "Min15", bullish_setup_candles())
        self.assertIsNotNone(candidate)
        preview = format_telegram_preview(candidate)
        self.assertIn("فقط هشدار کاغذی", preview)
        self.assertIn("تایم‌فریم: M01", format_telegram_preview(
            build_candidate("BTC_USDT", "Min1", bullish_setup_candles())
        ))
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
