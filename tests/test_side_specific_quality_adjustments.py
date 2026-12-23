import unittest

import scanner


class SideSpecificQualityAdjustmentTests(unittest.TestCase):
    def make_sr(self, breakout="بدون شکست معتبر", retest="بدون بازآزمایی"):
        return {"breakout": breakout, "retest": retest}

    def test_short_gets_small_bonus_for_confirmed_15m_and_1h_retests(self):
        score, reasons = scanner.apply_side_specific_quality_adjustments(
            70, "SHORT", "سقف و کف پایین‌تر", "trending",
            self.make_sr("شکست حمایت با تثبیت کندلی", "پولبک موفق به حمایت شکسته‌شده"),
            self.make_sr("شکست حمایت با تثبیت کندلی", "پولبک موفق به حمایت شکسته‌شده"),
            self.make_sr(),
        )
        self.assertEqual(score, 74)
        self.assertTrue(any("15m و 1h" in reason for reason in reasons))

    def test_ranging_short_is_penalized_but_not_rejected(self):
        score, reasons = scanner.apply_side_specific_quality_adjustments(
            70, "SHORT", "سقف و کف پایین‌تر", "ranging",
            self.make_sr("شکست حمایت با تثبیت کندلی", "بدون بازآزمایی"),
            self.make_sr(), self.make_sr(),
        )
        self.assertEqual(score, 67)
        self.assertTrue(reasons)

    def test_mixed_short_structure_without_retest_gets_small_penalty(self):
        score, _ = scanner.apply_side_specific_quality_adjustments(
            70, "SHORT", "ترکیبی/رنج", "trending",
            self.make_sr("شکست حمایت با تثبیت کندلی", "بدون بازآزمایی"),
            self.make_sr(), self.make_sr(),
        )
        self.assertEqual(score, 68)

    def test_long_15m_retest_and_higher_timeframe_break_get_small_bonus(self):
        score, reasons = scanner.apply_side_specific_quality_adjustments(
            70, "LONG", "سقف و کف بالاتر", "trending",
            self.make_sr("شکست مقاومت با تثبیت کندلی", "پولبک موفق به مقاومت شکسته‌شده"),
            self.make_sr("شکست مقاومت با تثبیت کندلی", "بدون بازآزمایی"),
            self.make_sr(),
        )
        self.assertEqual(score, 74)
        self.assertEqual(len(reasons), 2)

    def test_long_is_not_penalized_for_mixed_higher_timeframe_context(self):
        score, _ = scanner.apply_side_specific_quality_adjustments(
            70, "LONG", "سقف و کف بالاتر", "transition",
            self.make_sr("شکست مقاومت با تثبیت کندلی", "بدون بازآزمایی"),
            self.make_sr(), self.make_sr(),
        )
        self.assertEqual(score, 70)

    def test_adjustment_is_bounded(self):
        score, _ = scanner.apply_side_specific_quality_adjustments(
            99, "SHORT", "سقف و کف پایین‌تر", "trending",
            self.make_sr("شکست حمایت با تثبیت کندلی", "پولبک موفق"),
            self.make_sr("شکست حمایت با تثبیت کندلی", "پولبک موفق"),
            self.make_sr(),
        )
        self.assertEqual(score, 100)


if __name__ == "__main__":
    unittest.main()
