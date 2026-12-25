import unittest

from scanner import build_research_feature_snapshot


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


if __name__ == "__main__":
    unittest.main()
