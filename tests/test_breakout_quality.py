import unittest

import scanner


class BreakoutCandleQualityTests(unittest.TestCase):
    def test_strong_long_breakout_gets_small_bonus_without_retest_requirement(self):
        points, reason = scanner.breakout_candle_quality(
            {"open": 100.0, "high": 103.0, "low": 99.0, "close": 102.8},
            "LONG",
            {"breakout": "شکست مقاومت با تثبیت کندلی", "break_level": 101.0,
             "retest": "بدون بازآزمایی"},
            2.0,
            1.5,
        )
        self.assertEqual(points, 2)
        self.assertIn("بسته‌شدن قوی", reason)

    def test_weak_long_breakout_without_retest_is_penalized_not_rejected(self):
        points, reason = scanner.breakout_candle_quality(
            {"open": 100.0, "high": 105.0, "low": 99.0, "close": 100.5},
            "LONG",
            {"breakout": "شکست مقاومت با تثبیت کندلی", "break_level": 100.4,
             "retest": "بدون بازآزمایی"},
            2.0,
            2.0,
        )
        self.assertEqual(points, -6)
        self.assertIn("سایه برگشتی بلند", reason)
        self.assertIn("بدون پولبک", reason)

    def test_successful_retest_avoids_the_extra_no_retest_penalty(self):
        points, reason = scanner.breakout_candle_quality(
            {"open": 100.0, "high": 105.0, "low": 99.0, "close": 100.5},
            "LONG",
            {"breakout": "شکست مقاومت با تثبیت کندلی", "break_level": 100.4,
             "retest": "پولبک موفق به مقاومت شکسته‌شده"},
            2.0,
            2.0,
        )
        self.assertEqual(points, -4)
        self.assertNotIn("بدون پولبک", reason)

    def test_short_breakout_quality_is_mirrored(self):
        points, reason = scanner.breakout_candle_quality(
            {"open": 100.0, "high": 101.0, "low": 97.0, "close": 97.2},
            "SHORT",
            {"breakout": "شکست حمایت با تثبیت کندلی", "break_level": 99.0,
             "retest": "بدون بازآزمایی"},
            2.0,
            1.5,
        )
        self.assertEqual(points, 2)
        self.assertIn("بسته‌شدن قوی", reason)

    def test_non_breakout_is_not_adjusted(self):
        points, reason = scanner.breakout_candle_quality(
            {"open": 100.0, "high": 101.0, "low": 99.0, "close": 100.5},
            "LONG",
            {"breakout": "بدون شکست معتبر", "break_level": None,
             "retest": "بدون بازآزمایی"},
            1.0,
            1.5,
        )
        self.assertEqual(points, 0)
        self.assertIsNone(reason)


if __name__ == "__main__":
    unittest.main()
