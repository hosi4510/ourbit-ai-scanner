import unittest

from curriculum_overlay import evaluate_curriculum_overlay


class CurriculumOverlayTests(unittest.TestCase):
    def evaluate(self, side="LONG"):
        return evaluate_curriculum_overlay(
            side=side,
            structure="سقف و کف بالاتر" if side == "LONG" else "سقف و کف پایین‌تر",
            dow_15m="صعودی" if side == "LONG" else "نزولی",
            dow_1h="صعودی" if side == "LONG" else "نزولی",
            dow_4h="صعودی" if side == "LONG" else "نزولی",
            sr_15m={"breakout": "شکست مقاومت" if side == "LONG" else "شکست حمایت",
                    "retest": "پولبک موفق"},
            sr_1h={}, rsi_value=55 if side == "LONG" else 45,
            adx_value=22, vwap_value=99 if side == "LONG" else 101,
            entry=100, volume_ok=True, candle_trigger=True,
            stop=98 if side == "LONG" else 102,
            tp1=103 if side == "LONG" else 97,
            tp2=105 if side == "LONG" else 95,
            risk_budget=0.30, estimated_total_loss=0.29,
            btc_bias="صعودی" if side == "LONG" else "نزولی",
        )

    def test_long_and_short_are_evaluated_symmetrically(self):
        for side in ("LONG", "SHORT"):
            result = self.evaluate(side)
            self.assertEqual(result["mode"], "shadow_only")
            self.assertEqual(result["total_checks"], 10)
            self.assertGreaterEqual(result["passed_checks"], 9)

    def test_overlay_never_changes_signal_score(self):
        self.assertEqual(self.evaluate()["score_impact"], 0)

    def test_overlay_does_not_claim_instructor_exact_rules(self):
        self.assertFalse(self.evaluate()["instructor_exact_rules_claimed"])


if __name__ == "__main__":
    unittest.main()
