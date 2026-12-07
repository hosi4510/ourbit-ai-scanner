import unittest

from scanner import apply_directional_quality_guardrails


def sr(breakout="بدون شکست معتبر"):
    return {"breakout": breakout}


class QualityGuardrailTests(unittest.TestCase):
    def test_short_neutral_4h_and_fake_1h_is_capped(self):
        score, notes = apply_directional_quality_guardrails(
            89, "SHORT", 31.5, 20.8, "نزولی (LH/LL)",
            "ترکیبی/درحال‌تغییر", sr(), sr("شکست جعلی حمایت (سایه و برگشت)"),
            sr("شکست حمایت با تثبیت کندلی"), 1.5, 3
        )
        self.assertLessEqual(score, 74)
        self.assertTrue(any("شکست جعلی مخالف" in note for note in notes))

    def test_four_hour_fake_support_break_is_strong_short_warning(self):
        score, notes = apply_directional_quality_guardrails(
            88, "SHORT", 31.1, 33.5, "نزولی (LH/LL)",
            "ترکیبی/درحال‌تغییر", sr(), sr("شکست حمایت با تثبیت کندلی"),
            sr("شکست جعلی حمایت (سایه و برگشت)"), 1.5, 3
        )
        self.assertLessEqual(score, 70)
        self.assertTrue(any("4h" in note for note in notes))

    def test_target_room_below_1_5r_lowers_score(self):
        high, _ = apply_directional_quality_guardrails(
            90, "LONG", 55, 25, "صعودی", "صعودی",
            sr(), sr(), sr(), 1.2, 0
        )
        full, _ = apply_directional_quality_guardrails(
            90, "LONG", 55, 25, "صعودی", "صعودی",
            sr(), sr(), sr(), 1.8, 0
        )
        self.assertLess(high, full)

    def test_long_short_rsi_exhaustion_is_symmetric(self):
        short_score, _ = apply_directional_quality_guardrails(
            80, "SHORT", 28, 25, "نزولی", "نزولی",
            sr(), sr(), sr(), 1.8, 0
        )
        long_score, _ = apply_directional_quality_guardrails(
            80, "LONG", 72, 25, "صعودی", "صعودی",
            sr(), sr(), sr(), 1.8, 0
        )
        self.assertEqual(short_score, long_score)


if __name__ == "__main__":
    unittest.main()
