import unittest

from scanner import format_execution_options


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
