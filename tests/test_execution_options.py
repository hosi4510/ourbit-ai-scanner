import unittest
from unittest.mock import patch

import scanner
from scanner import format_execution_options, validate_execution_option


class ExecutionOptionsFormattingTests(unittest.TestCase):
    def test_formats_independent_market_and_limit_levels(self):
        options = [
            {"type": "MARKET", "entry": 100.0, "stop": 98.0,
             "tp1": 103.0, "tp2": 105.0, "tp1_r": 1.5, "tp2_r": 2.5,
             "weighted_rr": 1.8, "stop_basis": "swing low",
             "target_basis": "structure"},
            {"type": "LIMIT", "entry": 99.0, "stop": 97.0,
             "tp1": 102.0, "tp2": 104.0, "tp1_r": 1.5, "tp2_r": 2.5,
             "weighted_rr": 1.8, "stop_basis": "support",
             "target_basis": "structure"},
        ]
        message = format_execution_options(options)
        self.assertIn("MARKET: ورود 100", message)
        self.assertIn("LIMIT: ورود 99", message)
        self.assertIn("حد ضرر 98", message)
        self.assertIn("حد ضرر 97", message)
        self.assertNotIn("LIMIT: ناحیه معتبر پیدا نشد", message)


    def test_validates_long_plan_and_calculates_its_own_sizing(self):
        result = validate_execution_option("LONG", {
            "entry": 100.0, "stop": 98.0, "tp1": 103.0, "tp2": 105.0,
            "target_basis": "structure",
        })
        self.assertTrue(result["valid"])
        self.assertGreater(result["weighted_rr"], 0.70)
        self.assertAlmostEqual(result["risk_budget"], 1.0)
        self.assertLessEqual(result["margin"], 20.0)
        self.assertAlmostEqual(result["estimated_total_loss"], 1.0)

    def test_validates_short_plan_in_the_correct_direction(self):
        result = validate_execution_option("SHORT", {
            "entry": 100.0, "stop": 102.0, "tp1": 97.0, "tp2": 95.0,
            "target_basis": "structure",
        })
        self.assertTrue(result["valid"])

    def test_rejects_stop_or_targets_on_the_wrong_side(self):
        result = validate_execution_option("LONG", {
            "entry": 100.0, "stop": 101.0, "tp1": 103.0, "tp2": 105.0,
            "target_basis": "structure",
        })
        self.assertFalse(result["valid"])
        self.assertEqual(result["validation_reason"], "levels_not_in_trade_direction")

    def test_rejects_plan_with_insufficient_structural_room(self):
        result = validate_execution_option("LONG", {
            "entry": 100.0, "stop": 98.0, "tp1": 103.0, "tp2": 105.0,
            "target_basis": "فضای آزاد تا مانع کمتر از 1.0R",
        })
        self.assertFalse(result["valid"])
        self.assertEqual(result["validation_reason"], "insufficient_room_to_target")

    def test_rejects_tp1_below_minimum_r(self):
        result = validate_execution_option("LONG", {
            "entry": 100.0, "stop": 98.0, "tp1": 101.0, "tp2": 105.0,
            "target_basis": "structure",
        })
        self.assertFalse(result["valid"])
        self.assertEqual(result["validation_reason"], "tp1_r_below_minimum")

    def test_rejects_duplicate_targets(self):
        result = validate_execution_option("LONG", {
            "entry": 100.0, "stop": 98.0, "tp1": 103.0, "tp2": 103.0,
            "target_basis": "structure",
        })
        self.assertFalse(result["valid"])
        self.assertEqual(result["validation_reason"], "levels_not_in_trade_direction")

    def test_rejects_invalid_risk_configuration(self):
        with patch.object(scanner, "RISK_PERCENT", 150.0):
            result = validate_execution_option("LONG", {
                "entry": 100.0, "stop": 98.0, "tp1": 103.0, "tp2": 105.0,
                "target_basis": "structure",
            })
        self.assertFalse(result["valid"])
        self.assertEqual(result["validation_reason"], "invalid_risk_or_margin_configuration")

    def test_rejects_invalid_reward_risk_threshold_configuration(self):
        with patch.object(scanner, "MIN_TP1_R", float("nan")):
            result = validate_execution_option("LONG", {
                "entry": 100.0, "stop": 98.0, "tp1": 103.0, "tp2": 105.0,
                "target_basis": "structure",
            })
        self.assertFalse(result["valid"])
        self.assertEqual(result["validation_reason"], "invalid_risk_or_margin_configuration")
    def test_formats_independent_sizing_for_valid_plan(self):
        option = {
            "type": "MARKET", "entry": 100.0, "stop": 98.0,
            "tp1": 103.0, "tp2": 105.0, "tp1_r": 1.5, "tp2_r": 2.5,
            "weighted_rr": 1.8, "valid": True, "risk_budget": 1.0,
            "estimated_total_loss": 1.0, "notional": 46.51,
            "margin": 4.65, "leverage": 10,
        }
        message = format_execution_options([option])
        self.assertIn("ریسک هدف: 1.00 USDT", message)
        self.assertIn("اهرم برآوردی: 10x", message)
    def test_explains_when_no_valid_limit_zone_exists(self):
        message = format_execution_options(
            [{"type": "MARKET", "entry": 100.0, "stop": 98.0,
              "tp1": 103.0, "tp2": 105.0, "tp1_r": 1.5, "tp2_r": 2.5,
              "weighted_rr": 1.8}],
            "no nearby support zone"
        )
        self.assertIn("LIMIT: ناحیه معتبر پیدا نشد", message)
        self.assertIn("no nearby support zone", message)


if __name__ == "__main__":
    unittest.main()
