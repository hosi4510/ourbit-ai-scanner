import unittest

from scanner import choose_execution_plan


class ExecutionPlanTests(unittest.TestCase):
    def test_long_ema_pullback_within_one_atr_selects_limit(self):
        plan = choose_execution_plan("LONG", 100.0, 99.1, 98.9, 1.0, {})
        self.assertEqual(plan["type"], "LIMIT")
        self.assertAlmostEqual(plan["entry"], 99.1)

    def test_short_ema_pullback_within_one_atr_selects_limit(self):
        plan = choose_execution_plan("SHORT", 100.0, 100.9, 101.1, 1.0, {})
        self.assertEqual(plan["type"], "LIMIT")
        self.assertAlmostEqual(plan["entry"], 100.9)

    def test_distant_ema_keeps_market_and_explains_why(self):
        plan = choose_execution_plan("LONG", 100.0, 98.8, 98.5, 1.0, {})
        self.assertEqual(plan["type"], "MARKET")
        self.assertIn("EMA20", plan["reason"])

    def test_nearby_confirmed_support_selects_limit(self):
        plan = choose_execution_plan(
            "LONG", 100.0, 98.0, 97.0, 1.0,
            {"1h": {"support": 99.5, "support_touches": 2, "retest": "بدون بازآزمایی"}}
        )
        self.assertEqual(plan["type"], "LIMIT")
        self.assertAlmostEqual(plan["entry"], 99.5)


if __name__ == "__main__":
    unittest.main()
