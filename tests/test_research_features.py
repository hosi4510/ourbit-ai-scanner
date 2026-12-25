import unittest

from scanner import build_research_feature_snapshot, build_research_feature_analytics


class ResearchFeatureSnapshotTests(unittest.TestCase):
    def setUp(self):
        self.sr_long = {
            "breakout": "شکست مقاومت با تثبیت دوکندلی",
            "retest": "پولبک موفق به مقاومت شکسته‌شده",
        }
        self.sr_short = {
            "breakout": "شکست حمایت با تثبیت کندلی",
            "retest": "پولبک موفق به حمایت شکسته‌شده",
        }
        self.volume = {
            "relative_volume": 1.8,
            "obv_trend": "bullish",
            "cmf": 0.14,
        }
        self.advanced = {
            "patterns": {"patterns": ["engulfing_bullish"]},
            "liquidity_sweep": {"signal": "sell_side_liquidity_sweep"},
            "fvg": {"direction": "bullish"},
            "order_block_proxy": {"direction": "bullish"},
        }

    def build(self, side="LONG"):
        sr = self.sr_long if side == "LONG" else self.sr_short
        return build_research_feature_snapshot(
            side=side,
            regime="trending",
            structure="سقف و کف بالاتر" if side == "LONG" else "سقف و کف پایین‌تر",
            dow_15m="صعودی (HH/HL)" if side == "LONG" else "نزولی (LH/LL)",
            dow_1h="ترکیبی/درحال‌تغییر",
            dow_4h="صعودی (HH/HL)" if side == "LONG" else "نزولی (LH/LL)",
            sr_15m=sr, sr_1h=sr, sr_4h=sr,
            volume_context=self.volume,
            advanced_context=self.advanced,
            rsi_value=58.0, adx_value=27.0, atr_pct=0.012,
            vwap_aligned=True, entry_drift_atr=0.2,
            tp1_r=1.5, tp2_r=2.5, target_basis="structure",
        )

    def test_long_snapshot_groups_features_without_changing_score(self):
        result = self.build("LONG")
        self.assertEqual(result["schema"], "ourbit_research_features_v1")
        self.assertTrue(result["price_structure"]["aligned"])
        self.assertEqual(result["trend"]["aligned_timeframes"], 2)
        self.assertEqual(result["price_structure"]["breakout_states"]["15m"], "break_retest")
        self.assertEqual(result["volume_participation"]["relative_volume"], 1.8)
        self.assertTrue(result["entry_execution"]["vwap_aligned"])

    def test_short_snapshot_uses_bearish_alignment(self):
        result = self.build("SHORT")
        self.assertEqual(result["side"], "SHORT")
        self.assertTrue(result["price_structure"]["aligned"])
        self.assertEqual(result["trend"]["aligned_timeframes"], 2)
        self.assertEqual(result["price_structure"]["breakout_states"]["15m"], "break_retest")

    def test_missing_optional_features_remain_unknown_or_none(self):
        result = build_research_feature_snapshot(
            "LONG", "unknown", "نامشخص", "نامشخص", "نامشخص", "نامشخص",
            {}, {}, {}, {}, {}, 50.0, None, None, False, 0.1, 1.5, 2.5, "fallback",
        )
        self.assertIsNone(result["volume_participation"]["relative_volume"])
        self.assertEqual(result["ohlcv_pattern_proxies"]["fvg_direction"], "unknown")
        self.assertEqual(result["price_structure"]["breakout_states"]["15m"], "none_or_unaligned")



class ResearchFeatureAnalyticsTests(unittest.TestCase):
    def test_outcomes_are_stratified_by_side_and_features(self):
        def record(side, result, regime, aligned, breakout, relative_volume):
            return {
                "side": side,
                "estimated_r": result,
                "research_features": {
                    "schema": "ourbit_research_features_v1",
                    "regime": regime,
                    "trend": {"aligned_timeframes": aligned},
                    "price_structure": {"breakout_states": {"15m": breakout}},
                    "volume_participation": {"relative_volume": relative_volume},
                },
            }

        records = [
            record("LONG", 1.0, "trending", 3, "break_retest", 1.8),
            record("LONG", -1.0, "trending", 3, "break_retest", 1.8),
            record("SHORT", 0.5, "ranging", 1, "initial_break", 0.8),
        ]
        result = build_research_feature_analytics(records, min_reliable_samples=2)

        long_group = result["by_side"]["LONG"]["regime"]["trending"]
        self.assertEqual(long_group["sample_count"], 2)
        self.assertEqual(long_group["win_rate_pct"], 50.0)
        self.assertTrue(long_group["reliable_sample"])
        self.assertNotIn("trending", result["by_side"]["SHORT"]["regime"])
        self.assertEqual(
            result["by_side"]["LONG"]["breakout_15m"]["break_retest"]["sample_count"], 2
        )
        short_volume = result["by_side"]["SHORT"]["relative_volume_bucket"]["0.75-1.00x"]
        self.assertEqual(short_volume["sample_count"], 1)
        self.assertFalse(short_volume["reliable_sample"])


if __name__ == "__main__":
    unittest.main()
