import unittest

from analytics import summarize_performance


class PerformanceAnalyticsTests(unittest.TestCase):
    def test_metrics_use_only_scored_outcomes_and_keep_legacy_count(self):
        report = summarize_performance({
            "pending": [{"symbol": "X_USDT"}],
            "closed": [
                {"symbol": "A_USDT", "side": "SHORT", "result": "SL", "estimated_r": -1.02, "quality_score": 80},
                {"symbol": "B_USDT", "side": "SHORT", "result": "TP2", "estimated_r": 1.8, "quality_score": 90},
                {"symbol": "C_USDT", "side": "LONG", "result": "SL"},
            ],
        })
        self.assertEqual(report["closed_outcomes"], 3)
        self.assertEqual(report["pending_outcomes"], 1)
        self.assertEqual(report["scored_outcomes"], 2)
        self.assertEqual(report["unscored_legacy_outcomes"], 1)
        self.assertAlmostEqual(report["overall"]["expectancy_r"], 0.39)
        self.assertAlmostEqual(report["overall"]["profit_factor"], 1.8 / 1.02, places=4)
        self.assertEqual(report["by_side"]["LONG"]["sample_status"], "insufficient_sample")
        self.assertFalse(report["interpretation"]["estimated_r_is_actual_account_pnl"])

    def test_empty_history_is_json_safe_and_not_reviewable(self):
        report = summarize_performance({})
        self.assertEqual(report["closed_outcomes"], 0)
        self.assertIsNone(report["overall"]["expectancy_r"])
        self.assertIsNone(report["overall"]["profit_factor"])
        self.assertEqual(report["overall"]["sample_status"], "insufficient_sample")

    def test_regime_groups_use_captured_context_and_keep_legacy_visible(self):
        report = summarize_performance({"closed": [
            {"side": "LONG", "result": "TP2", "estimated_r": 1.5,
             "market_context": {"regime": "trend_up"}},
            {"side": "SHORT", "result": "SL", "estimated_r": -1.0,
             "market_context": {"regime": "range"}},
            {"side": "SHORT", "result": "SL", "estimated_r": -1.0},
        ]})
        self.assertEqual(report["by_regime"]["trend_up"]["expectancy_r"], 1.5)
        self.assertEqual(report["by_regime"]["range"]["expectancy_r"], -1.0)
        self.assertEqual(report["by_regime"]["legacy_or_unknown"]["scored_count"], 1)

    def test_quality_buckets_only_include_scored_records(self):
        report = summarize_performance({"closed": [
            {"side": "LONG", "result": "TP2", "estimated_r": 2.0, "quality_score": 88},
            {"side": "LONG", "result": "SL", "quality_score": 88},
            {"side": "SHORT", "result": "SL", "estimated_r": -1.0, "quality_score": 64},
        ]})
        self.assertEqual(report["by_quality_bucket"]["85-100"]["scored_count"], 1)
        self.assertEqual(report["by_quality_bucket"]["50-69"]["expectancy_r"], -1.0)


if __name__ == "__main__":
    unittest.main()
