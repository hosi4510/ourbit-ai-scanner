import unittest

from scanner import entry_quality_assessment, trend_quality_score


class EntryQualityTests(unittest.TestCase):
    def test_agt_like_breakout_is_flagged_without_hard_rejection(self):
        result = entry_quality_assessment(
            "LONG", "شکست مقاومت با تثبیت کندلی", "بدون بازآزمایی",
            0.824, 69.6, 0.72, 0.18
        )
        self.assertTrue(result["weak_breakout_combo"])
        self.assertLessEqual(result["score"], 40)
        self.assertEqual(result["score_adjustment"], -6)

    def test_confirmed_retest_and_strong_volume_improve_entry_quality(self):
        result = entry_quality_assessment(
            "LONG", "شکست مقاومت با تثبیت کندلی",
            "پولبک موفق به مقاومت شکسته‌شده", 1.35, 58, 0.78, 0.12
        )
        self.assertGreater(result["score"], 60)
        self.assertFalse(result["weak_breakout_combo"])
        self.assertEqual(result["score_adjustment"], 0)

    def test_failed_break_is_penalized(self):
        result = entry_quality_assessment(
            "LONG", "شکست ناموفق مقاومت (بازگشت زیر سطح)",
            "بازگشت به زیر سطح شکست", 1.1, 58, 0.7, 0.2
        )
        self.assertLessEqual(result["score"], 45)

    def test_short_logic_is_mirrored(self):
        result = entry_quality_assessment(
            "SHORT", "شکست حمایت با تثبیت کندلی", "بدون بازآزمایی",
            0.82, 31, 0.7, 0.2
        )
        self.assertTrue(result["weak_breakout_combo"])

    def test_trend_quality_is_independent_of_entry_quality(self):
        trend = trend_quality_score(
            "LONG", "سقف و کف بالاتر", "صعودی (HH/HL)",
            "صعودی (HH/HL)", "ترکیبی/درحال‌تغییر", 36.9, "trending"
        )
        entry = entry_quality_assessment(
            "LONG", "شکست مقاومت با تثبیت کندلی", "بدون بازآزمایی",
            0.824, 69.6, 0.72, 0.18
        )["score"]
        self.assertGreaterEqual(trend, 70)
        self.assertLess(entry, 40)
        self.assertGreater(trend, entry)


if __name__ == "__main__":
    unittest.main()
