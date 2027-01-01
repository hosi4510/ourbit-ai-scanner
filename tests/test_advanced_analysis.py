import unittest

from advanced_analysis import (
    advanced_market_context,
    candle_pattern_analysis,
    fair_value_gap_analysis,
    liquidity_sweep_analysis,
    market_regime_analysis,
    order_block_proxy_analysis,
    volume_profile_analysis,
)


def candle(open_, high, low, close, volume=100.0):
    return {"open": open_, "high": high, "low": low, "close": close, "volume": volume}


class AdvancedMarketAnalysisTests(unittest.TestCase):
    def test_bullish_engulfing_is_detected(self):
        rows = [candle(10, 11, 9, 9.5), candle(9.4, 11.2, 9.2, 11)]
        result = candle_pattern_analysis(rows)
        self.assertIn("engulfing_bullish", result["patterns"])
        self.assertGreater(result["long_points"], 0)

    def test_sell_side_liquidity_sweep_requires_close_back_above_level(self):
        rows = [candle(10, 11, 9, 10) for _ in range(20)]
        rows.append(candle(10, 10.5, 8.5, 9.8))
        result = liquidity_sweep_analysis(rows)
        self.assertEqual(result["signal"], "sell_side_liquidity_sweep")
        self.assertGreater(result["long_points"], 0)

    def test_bullish_fvg_is_detected_when_not_mitigated(self):
        rows = [
            candle(10, 10.5, 9.5, 10),
            candle(10, 12, 10, 11.8),
            candle(11.5, 12.5, 11, 12),
        ]
        result = fair_value_gap_analysis(rows)
        self.assertEqual(result["direction"], "bullish")
        self.assertGreater(result["upper"], result["lower"])

    def test_fvg_that_is_later_filled_is_not_reported(self):
        rows = [
            candle(10, 10.5, 9.5, 10),
            candle(10, 12, 10, 11.8),
            candle(11.5, 12.5, 11, 12),
            candle(12, 12.2, 9.0, 9.5),
        ]
        self.assertEqual(fair_value_gap_analysis(rows)["direction"], "none")

    def test_order_block_is_explicitly_a_proxy_zone(self):
        rows = [candle(10, 10.5, 9.5, 10) for _ in range(32)]
        rows[-2] = candle(10, 10.2, 9.0, 9.5)
        rows[-1] = candle(10, 12, 9.9, 11.8)
        result = order_block_proxy_analysis(rows)
        self.assertEqual(result["direction"], "bullish")
        self.assertIsNotNone(result["lower"])

    def test_volume_analysis_returns_relative_volume_obv_and_cmf(self):
        rows = [candle(10+i, 11+i, 9+i, 10.5+i, 100) for i in range(22)]
        rows[-1]["volume"] = 250
        result = volume_profile_analysis(rows)
        self.assertAlmostEqual(result["relative_volume"], 2.5)
        self.assertEqual(result["obv_trend"], "bullish")
        self.assertIsNotNone(result["cmf"])

    def test_market_regime_detects_high_volatility(self):
        rows = [candle(100+i, 110+i, 90+i, 105+i) for i in range(60)]
        result = market_regime_analysis(rows, adx_value=30, atr_value=8)
        self.assertEqual(result["regime"], "high_volatility")

    def test_bundle_treats_none_optional_modules_as_neutral(self):
        import advanced_analysis as module
        original = (
            module.candle_pattern_analysis, module.liquidity_sweep_analysis,
            module.fair_value_gap_analysis, module.order_block_proxy_analysis,
            module.volume_profile_analysis, module.market_regime_analysis,
        )
        try:
            module.candle_pattern_analysis = lambda *args: None
            module.liquidity_sweep_analysis = lambda *args: None
            module.fair_value_gap_analysis = lambda *args: None
            module.order_block_proxy_analysis = lambda *args: None
            module.volume_profile_analysis = lambda *args: None
            module.market_regime_analysis = lambda *args: None
            result = module.advanced_market_context(
                [candle(10, 11, 9, 10) for _ in range(5)]
            )
            self.assertEqual(result["long_points"], 0)
            self.assertEqual(result["short_points"], 0)
            self.assertEqual(result["regime"]["regime"], "unknown")
        finally:
            (module.candle_pattern_analysis, module.liquidity_sweep_analysis,
             module.fair_value_gap_analysis, module.order_block_proxy_analysis,
             module.volume_profile_analysis, module.market_regime_analysis) = original

    def test_bundle_has_directional_points_and_all_modules(self):
        rows = [candle(100+i, 102+i, 99+i, 101.5+i, 100+i) for i in range(60)]
        result = advanced_market_context(rows, adx_value=28, atr_value=1.5)
        for key in ("regime", "patterns", "liquidity_sweep", "fvg",
                    "order_block_proxy", "volume", "long_points", "short_points"):
            self.assertIn(key, result)


if __name__ == "__main__":
    unittest.main()
