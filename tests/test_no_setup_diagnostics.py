import unittest

import scanner


class NoSetupDiagnosticsTests(unittest.TestCase):
    def setUp(self):
        scanner.NO_SETUP_DIAGNOSTICS.clear()

    def test_records_independent_setup_components(self):
        scanner.record_no_setup_diagnostics(
            long_bias=True,
            short_bias=False,
            long_rsi_ok=True,
            short_rsi_ok=False,
            volume_ok=True,
        )
        self.assertEqual(scanner.NO_SETUP_DIAGNOSTICS["total"], 1)
        self.assertEqual(scanner.NO_SETUP_DIAGNOSTICS["long_bias"], 1)
        self.assertNotIn("short_bias", scanner.NO_SETUP_DIAGNOSTICS)
        self.assertEqual(scanner.NO_SETUP_DIAGNOSTICS["long_rsi_ok"], 1)
        self.assertEqual(scanner.NO_SETUP_DIAGNOSTICS["volume_ok"], 1)

    def test_counts_multiple_symbols_without_double_counting_total(self):
        scanner.record_no_setup_diagnostics(long_bias=True, short_trigger=True)
        scanner.record_no_setup_diagnostics(short_bias=True, volume_ok=True)
        self.assertEqual(scanner.NO_SETUP_DIAGNOSTICS["total"], 2)
        self.assertEqual(scanner.NO_SETUP_DIAGNOSTICS["long_bias"], 1)
        self.assertEqual(scanner.NO_SETUP_DIAGNOSTICS["short_trigger"], 1)
        self.assertEqual(scanner.NO_SETUP_DIAGNOSTICS["short_bias"], 1)
        self.assertEqual(scanner.NO_SETUP_DIAGNOSTICS["volume_ok"], 1)

    def test_summary_logs_when_only_component_diagnostics_exist(self):
        scanner.ANALYSIS_REJECTIONS.clear()
        scanner.record_no_setup_diagnostics(long_bias=True)
        with self.assertLogs(level="INFO") as captured:
            scanner.log_analysis_rejection_summary()
        self.assertTrue(any("No-setup component diagnostics" in line for line in captured.output))



class ShortShadowNearMissTests(unittest.TestCase):
    def test_records_rsi_edge_candidate_without_live_alert(self):
        reason = scanner.short_shadow_near_miss_reason(
            True, 0.99, 1.00, 62, True, 1.10, True, 0.65
        )
        self.assertEqual(reason, "RSI 58-65")

    def test_records_marginal_volume_candidate(self):
        reason = scanner.short_shadow_near_miss_reason(
            True, 0.99, 1.00, 55, True, 0.55, True, 0.65
        )
        self.assertIn("relative volume", reason)

    def test_rejects_candidates_with_opposing_bias_or_no_trigger(self):
        self.assertIsNone(scanner.short_shadow_near_miss_reason(
            False, 0.99, 1.00, 62, True, 1.10, True, 0.65
        ))
        self.assertIsNone(scanner.short_shadow_near_miss_reason(
            True, 0.99, 1.00, 62, False, 1.10, True, 0.65
        ))

    def test_does_not_relax_multiple_core_conditions(self):
        self.assertIsNone(scanner.short_shadow_near_miss_reason(
            True, 0.99, 1.00, 62, True, 0.40, True, 0.65
        ))
        self.assertIsNone(scanner.short_shadow_near_miss_reason(
            True, 1.01, 1.00, 62, True, 1.10, True, 0.65
        ))


if __name__ == "__main__":
    unittest.main()
