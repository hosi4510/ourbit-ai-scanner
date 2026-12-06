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


    def test_feature_diagnostics_are_univariate_and_require_minimum_sample(self):
        closed = []
        for index in range(30):
            closed.append({
                "symbol": "X_USDT",
                "side": "LONG" if index % 2 == 0 else "SHORT",
                "estimated_r": 1.0 if index % 3 == 0 else -0.5,
                "market_context": {
                    "regime": "trend_up",
                    "btc_bias_4h": "bullish",
                    "momentum": {"rsi_15m": 45.0, "adx_15m": 24.0},
                    "volatility": {"atr_pct": 0.008},
                    "volume": {"ratio": 1.2},
                    "price_action": {
                        "close_vs_vwap": "above",
                        "candle_body_pct": 0.5,
                        "close_location": 0.7,
                    },
                    "flow": {"depth_imbalance": None, "trade_imbalance": 0.1},
                    "trend": {
                        "close_4h_vs_ema50": "above",
                        "ema50_4h_vs_ema200": "above",
                        "ema20_1h_vs_ema50": "above",
                        "close_15m_vs_ema20": "above",
                    },
                },
            })
        closed.append({
            "symbol": "Y_USDT", "estimated_r": 2.0,
            "market_context": {"regime": "range", "momentum": {"rsi_15m": 32}},
        })
        report = summarize_performance({"closed": closed})
        diagnostics = report["feature_diagnostics"]
        self.assertEqual(diagnostics["scored_outcomes_with_context"], 31)
        self.assertEqual(
            diagnostics["categorical"]["regime"]["trend_up"]["scored_count"], 30
        )
        self.assertEqual(
            diagnostics["categorical"]["regime"]["trend_up"]["sample_status"],
            "reviewable",
        )
        self.assertEqual(
            diagnostics["categorical"]["regime"]["range"]["sample_status"],
            "insufficient_sample",
        )
        self.assertEqual(
            diagnostics["numeric_buckets"]["rsi_15m"]["[40, 50)"]["scored_count"],
            30,
        )
        self.assertNotIn("depth_imbalance", diagnostics["numeric_buckets"])
        self.assertFalse(diagnostics["methodology"]["causal_inference"])
        self.assertIn("X_USDT", report["by_symbol"])

    def test_feature_diagnostics_ignore_unscored_and_missing_snapshots(self):
        report = summarize_performance({"closed": [
            {"symbol": "OLD", "result": "SL"},
            {"symbol": "NEW", "estimated_r": -1.0, "market_context": {}},
            {"symbol": "BAD", "estimated_r": float("nan"),
             "market_context": {"regime": "trend_up"}},
        ]})
        diagnostics = report["feature_diagnostics"]
        self.assertEqual(diagnostics["scored_outcomes_with_context"], 1)
        self.assertEqual(diagnostics["categorical"], {})
        self.assertEqual(diagnostics["numeric_buckets"], {})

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
