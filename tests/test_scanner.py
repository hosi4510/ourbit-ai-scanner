import unittest
from datetime import timedelta
from unittest.mock import patch

import scanner


class DirectionalDiagnosticsTests(unittest.TestCase):
    def setUp(self):
        scanner.ANALYSIS_FUNNEL.clear()

    def test_funnel_counts_components_separately_per_side(self):
        scanner.record_analysis_funnel(
            "LONG", bias=True, price_side=True, rsi=False, trigger=True,
            volume=True, not_overextended=True, setup_ready=False
        )
        scanner.record_analysis_funnel(
            "SHORT", bias=True, price_side=False, rsi=True, trigger=True,
            volume=True, not_overextended=True, setup_ready=False
        )
        self.assertEqual(scanner.ANALYSIS_FUNNEL["LONG"]["scanned"], 1)
        self.assertEqual(scanner.ANALYSIS_FUNNEL["LONG"]["bias"], 1)
        self.assertEqual(scanner.ANALYSIS_FUNNEL["LONG"]["rsi"], 0)
        self.assertEqual(scanner.ANALYSIS_FUNNEL["SHORT"]["price_side"], 0)
        self.assertEqual(scanner.ANALYSIS_FUNNEL["SHORT"]["setup_ready"], 0)

    def test_long_shadow_near_miss_only_relaxes_rsi_or_volume(self):
        reason = scanner.long_shadow_near_miss_reason(
            True, 101.0, 100.0, 40.0, True, 0.80, True, min_relative_volume=0.90
        )
        self.assertIn("RSI 38-42", reason)
        self.assertIn("relative volume", reason)

    def test_long_shadow_near_miss_rejects_missing_directional_context(self):
        self.assertIsNone(scanner.long_shadow_near_miss_reason(
            False, 101.0, 100.0, 40.0, True, 0.80, True, min_relative_volume=0.90
        ))
        self.assertIsNone(scanner.long_shadow_near_miss_reason(
            True, 99.0, 100.0, 40.0, True, 0.80, True, min_relative_volume=0.90
        ))


class ExecutionPlanTests(unittest.TestCase):
    def test_long_uses_limit_for_aligned_ema20_pullback(self):
        plan = scanner.choose_execution_plan("LONG", 105, 102, 100, 5)
        self.assertEqual(plan["type"], "LIMIT")
        self.assertEqual(plan["entry"], 102)

    def test_short_uses_limit_for_aligned_ema20_pullback(self):
        plan = scanner.choose_execution_plan("SHORT", 95, 98, 100, 5)
        self.assertEqual(plan["type"], "LIMIT")
        self.assertEqual(plan["entry"], 98)

    def test_market_when_price_is_not_stretched(self):
        plan = scanner.choose_execution_plan("LONG", 102, 101.7, 100, 5)
        self.assertEqual(plan["type"], "MARKET")
        self.assertEqual(plan["entry"], 102)

    def test_market_when_ema_is_not_vwap_aligned(self):
        plan = scanner.choose_execution_plan("LONG", 105, 102, 103, 5)
        self.assertEqual(plan["type"], "MARKET")

    def test_market_when_ema_is_on_wrong_side(self):
        plan = scanner.choose_execution_plan("LONG", 100, 101, 99, 5)
        self.assertEqual(plan["type"], "MARKET")

    def test_long_can_use_nearby_multi_touch_support_limit(self):
        sr = {"15m": {"support": 103.0, "support_touches": 3}}
        plan = scanner.choose_execution_plan("LONG", 105.0, 0, 0, 5, sr)
        self.assertEqual(plan["type"], "LIMIT")
        self.assertEqual(plan["entry"], 103.0)
        self.assertIn("support", plan["reason"])

    def test_short_can_use_nearby_multi_touch_resistance_limit(self):
        sr = {"1h": {"resistance": 97.0, "resistance_touches": 2}}
        plan = scanner.choose_execution_plan("SHORT", 95.0, 0, 0, 5, sr)
        self.assertEqual(plan["type"], "LIMIT")
        self.assertEqual(plan["entry"], 97.0)

    def test_s_r_limit_is_not_placed_on_wrong_side_of_market(self):
        sr = {"15m": {"support": 106.0, "support_touches": 4}}
        plan = scanner.choose_execution_plan("LONG", 105.0, 0, 0, 5, sr)
        self.assertEqual(plan["type"], "MARKET")

    def test_limit_is_not_selected_for_distant_s_r_level(self):
        sr = {"4h": {"support": 95.0, "support_touches": 5}}
        plan = scanner.choose_execution_plan("LONG", 105.0, 0, 0, 5, sr)
        self.assertEqual(plan["type"], "MARKET")


class SignalSideSafetyTests(unittest.TestCase):
    def test_disabled_direction_is_suppressed_case_insensitively(self):
        self.assertFalse(scanner.signal_side_enabled("SHORT", {"short"}))

    def test_other_direction_remains_enabled(self):
        self.assertTrue(scanner.signal_side_enabled("LONG", {"SHORT"}))

    def test_direction_is_enabled_when_quarantine_is_empty(self):
        self.assertTrue(scanner.signal_side_enabled("SHORT", set()))


class SignalControlTests(unittest.TestCase):
    def test_pending_signal_blocks_same_symbol(self):
        performance = {"pending": [{"symbol": "BTC_USDT"}], "closed": []}
        self.assertIn("هنوز", scanner.signal_block_reason(performance, "BTC_USDT"))

    def test_recent_closed_signal_triggers_cooldown(self):
        now = scanner.datetime(2026, 12, 6, 12, 0, tzinfo=scanner.timezone.utc)
        performance = {"pending": [], "closed": [{
            "symbol": "ETH_USDT",
            "closed_at": "2026-12-06T11:30:00+00:00",
        }]}
        self.assertIn("وقفه", scanner.signal_block_reason(performance, "ETH_USDT", now))

    def test_old_closed_signal_does_not_trigger_cooldown(self):
        now = scanner.datetime(2026, 12, 6, 12, 0, tzinfo=scanner.timezone.utc)
        performance = {"pending": [], "closed": [{
            "symbol": "ETH_USDT",
            "closed_at": "2026-12-06T10:00:00+00:00",
        }]}
        self.assertIsNone(scanner.signal_block_reason(performance, "ETH_USDT", now))

    def test_partial_tp1_then_stop_uses_half_exit_model(self):
        item = {"entry": 100.0, "stop": 95.0, "tp1": 110.0, "tp2": 120.0}
        expected = 0.5 * 2.0 - 0.5 - (100.0 * scanner.EST_ROUND_TRIP_COST / 5.0)
        self.assertAlmostEqual(scanner.estimated_outcome_r(item, "TP1_THEN_SL"), round(expected, 4))

    def test_stop_before_tp1_is_negative_one_r_before_costs(self):
        item = {"entry": 100.0, "stop": 95.0, "tp1": 110.0, "tp2": 120.0}
        expected = -1.0 - (100.0 * scanner.EST_ROUND_TRIP_COST / 5.0)
        self.assertAlmostEqual(scanner.estimated_outcome_r(item, "SL"), round(expected, 4))


class SameCandleResolutionTests(unittest.TestCase):
    def setUp(self):
        self.item = {
            "symbol": "TEST_USDT",
            "side": "LONG",
            "entry": 100.0,
            "stop": 95.0,
            "tp1": 105.0,
            "tp2": 110.0,
            "tp1_hit": False,
        }
        self.performance = {}

    @patch.object(scanner, "enqueue_outcome_alert")
    @patch.object(scanner, "get_candles_in_range")
    def test_stop_and_target_in_same_one_minute_is_ambiguous(self, get_minutes, enqueue):
        get_minutes.return_value = [{
            "time": 1_700_000_000,
            "low": 94.0,
            "high": 106.0,
        }]
        candle = {"time": 1_700_000_000}
        result = scanner.resolve_same_15m_candle(self.item, candle, self.performance)
        self.assertEqual(result, "AMBIGUOUS_SL_TP_SAME_1M_CANDLE")
        enqueue.assert_not_called()

    @patch.object(scanner, "enqueue_outcome_alert")
    @patch.object(scanner, "get_candles_in_range")
    def test_stop_first_returns_stop_loss(self, get_minutes, enqueue):
        get_minutes.return_value = [
            {"time": 1_700_000_000, "low": 94.0, "high": 101.0},
            {"time": 1_700_000_060, "low": 100.0, "high": 106.0},
        ]
        result = scanner.resolve_same_15m_candle(
            self.item, {"time": 1_700_000_000}, self.performance
        )
        self.assertEqual(result, "SL")
        enqueue.assert_not_called()

    @patch.object(scanner, "enqueue_outcome_alert")
    @patch.object(scanner, "get_candles_in_range")
    def test_tp1_then_tp2_in_order_returns_tp2(self, get_minutes, enqueue):
        get_minutes.return_value = [
            {"time": 1_700_000_000, "low": 100.0, "high": 106.0},
            {"time": 1_700_000_060, "low": 106.0, "high": 111.0},
        ]
        result = scanner.resolve_same_15m_candle(
            self.item, {"time": 1_700_000_000}, self.performance
        )
        self.assertEqual(result, "TP2")
        self.assertTrue(self.item["tp1_hit"])
        self.assertEqual(enqueue.call_count, 2)

    @patch.object(scanner, "enqueue_outcome_alert")
    @patch.object(scanner, "get_candles_in_range")
    def test_after_tp1_stop_returns_partial_then_stop(self, get_minutes, enqueue):
        self.item["tp1_hit"] = True
        get_minutes.return_value = [
            {"time": 1_700_000_000, "low": 94.0, "high": 101.0},
        ]
        result = scanner.resolve_same_15m_candle(
            self.item, {"time": 1_700_000_000}, self.performance
        )
        self.assertEqual(result, "TP1_THEN_SL")
        enqueue.assert_not_called()



    def test_short_countertrend_to_btc_and_4h_can_pass_with_1h_and_15m_retest(self):
        sr = {"breakout": "شکست حمایت با تثبیت کندلی",
              "retest": "پولبک موفق", "short_points": 12}
        allowed, reason, cap = scanner.higher_timeframe_direction_gate(
            "SHORT", "نزولی (LH/LL)", "صعودی (HH/HL)",
            "صعودی", sr, structure="سقف و کف پایین‌تر",
            dow_15m="ترکیبی/درحال‌تغییر"
        )
        self.assertTrue(allowed)
        self.assertIn("پولبک معتبر 15m", reason)
        self.assertEqual(cap, 69)

    def test_short_countertrend_to_4h_still_rejected_without_15m_retest(self):
        sr = {"breakout": "بدون شکست معتبر",
              "retest": "بدون بازآزمایی", "short_points": 0}
        allowed, _, _ = scanner.higher_timeframe_direction_gate(
            "SHORT", "نزولی (LH/LL)", "صعودی (HH/HL)",
            "صعودی", sr, structure="سقف و کف پایین‌تر"
        )
        self.assertFalse(allowed)

class DedicatedShortValidationGateTests(unittest.TestCase):
    def setUp(self):
        self.args = {
            "entry": 98.0,
            "vwap_value": 100.0,
            "adx_value": 24.0,
            "rsi_value": 46.0,
            "btc_bias": "نزولی",
            "dow_15m": "نزولی (LH/LL)",
            "dow_1h": "نزولی (LH/LL)",
            "dow_4h": "نزولی (LH/LL)",
            "sr_15m": {"breakout": "شکست حمایت با تثبیت کندلی",
                       "retest": "پولبک موفق", "short_points": 12},
            "short_reclaim": False,
            "volume_ok": True,
            "bearish_close_strength": 0.72,
            "structure": "سقف و کف پایین‌تر",
        }

    def test_aligned_confirmed_short_passes(self):
        allowed, reason = scanner.short_validation_gate(**self.args)
        self.assertTrue(allowed)
        self.assertIn("VWAP", reason)

    def test_low_volume_short_without_15m_retest_is_rejected(self):
        args = dict(self.args, relative_volume=0.85,
                    sr_15m={"breakout": "شکست حمایت با تثبیت دوکندلی",
                            "retest": "بدون بازآزمایی", "short_points": 10})
        allowed, reason = scanner.short_validation_gate(**args)
        self.assertFalse(allowed)
        self.assertIn("حجم نسبی", reason)

    def test_low_volume_short_with_confirmed_15m_retest_remains_eligible(self):
        args = dict(self.args, relative_volume=0.85)
        allowed, _ = scanner.short_validation_gate(**args)
        self.assertTrue(allowed)

    def test_ranging_low_adx_short_without_retest_is_rejected(self):
        args = dict(self.args, regime="ranging", adx_value=17.0,
                    sr_15m={"breakout": "شکست حمایت با تثبیت کندلی",
                            "retest": "بدون بازآزمایی", "short_points": 6})
        allowed, reason = scanner.short_validation_gate(**args)
        self.assertFalse(allowed)
        self.assertIn("رژیم رنج", reason)

    def test_short_against_bullish_btc_can_pass_with_confirmed_support_retest(self):
        args = dict(self.args, btc_bias="صعودی")
        allowed, reason = scanner.short_validation_gate(**args)
        self.assertTrue(allowed)
        self.assertIn("rejection", reason)

    def test_confirmed_short_support_retest_can_override_lagging_bullish_15m_dow(self):
        args = dict(self.args, dow_15m="صعودی (HH/HL)")
        allowed, reason = scanner.short_validation_gate(**args)
        self.assertTrue(allowed)
        self.assertIn("trigger/rejection", reason)

    def test_neutral_15m_can_pass_with_confirmed_support_break_and_retest(self):
        args = dict(self.args, dow_15m="ترکیبی/درحال‌تغییر",
                    bearish_close_strength=0.40)
        allowed, _ = scanner.short_validation_gate(**args)
        self.assertTrue(allowed)

    def test_neutral_15m_can_pass_with_decisive_bearish_close(self):
        args = dict(self.args, dow_15m="ترکیبی/درحال‌تغییر",
                    sr_15m={"breakout": "بدون شکست معتبر",
                            "retest": "بدون بازآزمایی", "short_points": 0},
                    short_reclaim=False, bearish_close_strength=0.68)
        allowed, _ = scanner.short_validation_gate(**args)
        self.assertTrue(allowed)

    def test_short_against_bullish_market_structure_is_rejected(self):
        args = dict(self.args, structure="سقف و کف بالاتر", sr_15m={"breakout": "بدون شکست معتبر", "retest": "بدون بازآزمایی", "short_points": 0})
        allowed, reason = scanner.short_validation_gate(**args)
        self.assertFalse(allowed)
        self.assertIn("HH/HL", reason)

    def test_short_with_bullish_four_hour_dow_is_left_to_htf_gate(self):
        args = dict(self.args, dow_4h="صعودی (HH/HL)")
        allowed, _ = scanner.short_validation_gate(**args)
        self.assertTrue(allowed)
        htf_allowed, reason, cap = scanner.higher_timeframe_direction_gate(
            "SHORT", args["dow_1h"], args["dow_4h"], args["btc_bias"],
            args["sr_15m"], structure=args["structure"], dow_15m=args["dow_15m"]
        )
        self.assertTrue(htf_allowed)
        self.assertIn("4h", reason)
        self.assertEqual(cap, 69)

    def test_short_can_pass_with_mixed_1h_if_4h_is_bearish(self):
        args = dict(self.args, dow_1h="ترکیبی/درحال‌تغییر")
        allowed, _ = scanner.short_validation_gate(**args)
        self.assertTrue(allowed)

    def test_short_rejects_when_neither_1h_nor_4h_is_bearish(self):
        args = dict(self.args, dow_1h="ترکیبی/درحال‌تغییر",
                    dow_4h="ترکیبی/درحال‌تغییر")
        allowed, reason = scanner.short_validation_gate(**args)
        self.assertFalse(allowed)
        self.assertIn("1h یا 4h", reason)

    def test_short_accepts_moderate_adx_and_rsi_in_wider_confirmation_band(self):
        args = dict(self.args, adx_value=17.0, rsi_value=60.0)
        allowed, _ = scanner.short_validation_gate(**args)
        self.assertTrue(allowed)

    def test_oversold_short_is_rejected(self):
        args = dict(self.args, rsi_value=25.0)
        allowed, reason = scanner.short_validation_gate(**args)
        self.assertFalse(allowed)
        self.assertIn("RSI", reason)

    def test_short_above_vwap_is_rejected(self):
        args = dict(self.args, entry=101.0, sr_15m={"breakout": "بدون شکست معتبر", "retest": "بدون بازآزمایی", "short_points": 0})
        allowed, reason = scanner.short_validation_gate(**args)
        self.assertFalse(allowed)
        self.assertIn("VWAP", reason)

    def test_bearish_continuation_can_pass_without_waiting_for_s_r_retest(self):
        args = dict(self.args, sr_15m={"breakout": "بدون شکست معتبر",
                                      "retest": "بدون بازآزمایی", "short_points": 0},
                    short_reclaim=False, bearish_close_strength=0.72)
        allowed, _ = scanner.short_validation_gate(**args)
        self.assertTrue(allowed)

    def test_weak_bearish_candle_without_retest_is_rejected(self):
        args = dict(self.args, sr_15m={"breakout": "بدون شکست معتبر",
                                      "retest": "بدون بازآزمایی", "short_points": 0},
                    short_reclaim=False, bearish_close_strength=0.40)
        allowed, reason = scanner.short_validation_gate(**args)
        self.assertFalse(allowed)
        self.assertIn("trigger", reason)

    def test_short_with_rsi_reset_at_33_is_not_automatically_rejected(self):
        args = dict(self.args, rsi_value=33.0)
        allowed, _ = scanner.short_validation_gate(**args)
        self.assertTrue(allowed)

    def test_short_ema_rejection_can_pass_with_full_alignment(self):
        args = dict(self.args, sr_15m={"breakout": "بدون شکست معتبر",
                                       "retest": "بدون بازآزمایی", "short_points": 0},
                    short_reclaim=True)
        allowed, _ = scanner.short_validation_gate(**args)
        self.assertTrue(allowed)


class BalancedLongReclaimTests(unittest.TestCase):
    def candle(self, low=99.2, close=101.0, open_=100.0):
        return {"low": low, "close": close, "open": open_}

    def test_controlled_ema_retest_passes_within_035_atr(self):
        self.assertTrue(scanner.long_reclaim_confirmation(
            self.candle(low=99.2), 100.0, 2.0, 0.60
        ))

    def test_retest_too_deep_is_rejected(self):
        self.assertFalse(scanner.long_reclaim_confirmation(
            self.candle(low=100.8), 100.0, 2.0, 0.70
        ))

    def test_weak_bullish_close_is_rejected(self):
        self.assertFalse(scanner.long_reclaim_confirmation(
            self.candle(), 100.0, 2.0, 0.50
        ))

    def test_bearish_candle_is_rejected(self):
        self.assertFalse(scanner.long_reclaim_confirmation(
            self.candle(open_=101.0, close=100.5), 100.0, 2.0, 0.80
        ))


class ContextQualityAdjustmentTests(unittest.TestCase):
    def test_short_with_bullish_fvg_transition_and_weak_volume_is_capped(self):
        score, reasons, conflicts = scanner.apply_context_quality_adjustments(
            94, "SHORT", "transition", "bullish",
            {"relative_volume": 0.87, "obv_trend": "bearish", "cmf": -0.32},
            sr_1h={"breakout": "شکست جعلی حمایت"}
        )
        self.assertEqual(score, 74)
        self.assertGreaterEqual(conflicts, 3)
        self.assertTrue(any("FVG مخالف" in reason for reason in reasons))
        self.assertTrue(any("Transition" in reason for reason in reasons))
        self.assertTrue(any("حجم نسبی" in reason for reason in reasons))

    def test_long_with_bearish_fvg_and_opposing_volume_is_treated_symmetrically(self):
        score, reasons, conflicts = scanner.apply_context_quality_adjustments(
            95, "LONG", "transition", "bearish",
            {"relative_volume": 0.70, "obv_trend": "bearish", "cmf": -0.20},
            sr_4h={"breakout": "شکست جعلی مقاومت"}
        )
        self.assertLessEqual(score, 74)
        self.assertGreater(score, 0)
        self.assertGreaterEqual(conflicts, 3)

    def test_aligned_context_is_not_penalized(self):
        score, reasons, conflicts = scanner.apply_context_quality_adjustments(
            80, "SHORT", "trending", "bearish",
            {"relative_volume": 1.10, "obv_trend": "bearish", "cmf": -0.20}
        )
        self.assertEqual(score, 80)
        self.assertEqual(conflicts, 0)
        self.assertEqual(reasons, [])

    def test_two_conflicts_receive_moderate_cap_not_rejection(self):
        score, reasons, conflicts = scanner.apply_context_quality_adjustments(
            96, "SHORT", "transition", "bullish",
            {"relative_volume": 1.10, "obv_trend": "bearish", "cmf": -0.20}
        )
        self.assertEqual(score, 82)
        self.assertEqual(conflicts, 2)


if __name__ == "__main__":
    unittest.main()


class HistoricalCalibrationTests(unittest.TestCase):
    def test_calibration_waits_for_minimum_sample(self):
        records = [
            {"side": "LONG", "quality_score": 72, "raw_quality_score": 72, "estimated_r": 1.0}
            for _ in range(19)
        ]
        score, adjustment, count, calibrated = scanner.historical_score_adjustment(72, "LONG", records)
        self.assertEqual(score, 72)
        self.assertEqual(adjustment, 0.0)
        self.assertEqual(count, 19)
        self.assertFalse(calibrated)

    def test_calibration_uses_same_side_and_raw_score_bucket(self):
        records = [
            {"side": "LONG", "quality_score": 80, "raw_quality_score": 72, "estimated_r": 1.0}
            for _ in range(20)
        ]
        records += [
            {"side": "SHORT", "raw_quality_score": 72, "estimated_r": -1.0}
            for _ in range(30)
        ]
        score, adjustment, count, calibrated = scanner.historical_score_adjustment(72, "LONG", records)
        self.assertTrue(calibrated)
        self.assertEqual(count, 20)
        self.assertGreater(score, 72)
        self.assertGreater(adjustment, 0)

    def test_poor_historical_bucket_reduces_score(self):
        records = [
            {"side": "SHORT", "raw_quality_score": 65, "estimated_r": -1.0}
            for _ in range(25)
        ]
        score, adjustment, count, calibrated = scanner.historical_score_adjustment(68, "SHORT", records)
        self.assertTrue(calibrated)
        self.assertEqual(count, 25)
        self.assertLess(score, 68)
        self.assertLess(adjustment, 0)


class DirectionalPerformanceAnalyticsTests(unittest.TestCase):
    def test_long_and_short_results_are_reported_separately(self):
        records = [
            {"side": "LONG", "estimated_r": 1.5, "closed_at": "2026-12-01T10:00:00+00:00"},
            {"side": "LONG", "estimated_r": -1.0, "closed_at": "2026-12-01T11:00:00+00:00"},
            {"side": "SHORT", "estimated_r": -1.2, "closed_at": "2026-12-01T12:00:00+00:00"},
            {"side": "SHORT", "estimated_r": 0.8, "closed_at": "2026-12-01T13:00:00+00:00"},
        ]
        report = scanner.build_performance_analytics(records)
        self.assertEqual(report["by_side"]["LONG"]["scored_records"], 2)
        self.assertEqual(report["by_side"]["SHORT"]["scored_records"], 2)
        self.assertEqual(report["by_side"]["LONG"]["net_r"], 0.5)
        self.assertEqual(report["by_side"]["SHORT"]["net_r"], -0.4)
        self.assertEqual(report["overall"]["scored_records"], 4)

    def test_unscored_ambiguous_and_expired_records_are_not_counted_as_losses(self):
        records = [
            {"side": "SHORT", "result": "AMBIGUOUS_SL_TP_SAME_CANDLE", "estimated_r": None},
            {"side": "SHORT", "result": "EXPIRED", "estimated_r": None},
            {"side": "SHORT", "result": "SL", "estimated_r": -1.03},
        ]
        stats = scanner.build_performance_analytics(records)["by_side"]["SHORT"]
        self.assertEqual(stats["closed_records"], 3)
        self.assertEqual(stats["scored_records"], 1)
        self.assertEqual(stats["unscored_records"], 2)
        self.assertEqual(stats["losses"], 1)
        self.assertEqual(stats["win_rate_pct"], 0.0)

    def test_win_rate_has_wilson_interval_and_payoff_statistics(self):
        records = [
            {"side": "LONG", "estimated_r": 2.0, "closed_at": "2026-12-01T10:00:00+00:00"},
            {"side": "LONG", "estimated_r": 1.0, "closed_at": "2026-12-01T11:00:00+00:00"},
            {"side": "LONG", "estimated_r": -1.0, "closed_at": "2026-12-01T12:00:00+00:00"},
        ]
        stats = scanner.build_performance_analytics(records)["by_side"]["LONG"]
        self.assertEqual(stats["win_rate_pct"], 66.67)
        self.assertEqual(stats["win_rate_95ci_pct"], [20.77, 93.85])
        self.assertEqual(stats["average_win_r"], 1.5)
        self.assertEqual(stats["average_loss_r"], -1.0)
        self.assertEqual(stats["payoff_ratio"], 1.5)

    def test_wilson_interval_handles_empty_and_invalid_samples(self):
        self.assertIsNone(scanner.wilson_confidence_interval(0, 0))
        self.assertIsNone(scanner.wilson_confidence_interval(2, 1))
        interval = scanner.wilson_confidence_interval(5, 10)
        self.assertIsNotNone(interval)
        self.assertLess(interval[0], 0.5)
        self.assertGreater(interval[1], 0.5)

    def test_drawdown_and_profit_factor_are_calculated_from_ordered_results(self):
        records = [
            {"side": "LONG", "estimated_r": 2.0, "closed_at": "2026-12-01T10:00:00+00:00"},
            {"side": "LONG", "estimated_r": -1.0, "closed_at": "2026-12-01T11:00:00+00:00"},
            {"side": "LONG", "estimated_r": -0.5, "closed_at": "2026-12-01T12:00:00+00:00"},
        ]
        stats = scanner.build_performance_analytics(records)["by_side"]["LONG"]
        self.assertEqual(stats["profit_factor"], 1.3333)
        self.assertEqual(stats["max_drawdown_r"], 1.5)


class BtcCountertrendGateTests(unittest.TestCase):
    def setUp(self):
        self.sr = {
            "breakout": "بدون شکست معتبر",
            "retest": "بدون بازآزمایی",
            "long_points": 0,
            "short_points": 0,
        }

    def test_short_against_bullish_btc_requires_confirmation(self):
        allowed, reason = scanner.btc_countertrend_gate(
            "SHORT", "صعودی", "سقف و کف پایین‌تر", False, False,
            "نزولی (LH/LL)", "نزولی (LH/LL)", self.sr
        )
        self.assertFalse(allowed)
        self.assertIn("BTC صعودی", reason)

    def test_short_against_bullish_btc_allowed_after_confirmed_support_retest(self):
        self.sr.update({
            "breakout": "شکست حمایت با تثبیت کندلی",
            "retest": "پولبک موفق",
            "short_points": 12,
        })
        allowed, reason = scanner.btc_countertrend_gate(
            "SHORT", "صعودی", "سقف و کف پایین‌تر", False, False,
            "ترکیبی/درحال‌تغییر", "صعودی (HH/HL)", self.sr
        )
        self.assertTrue(allowed)
        self.assertIsNone(reason)

    def test_long_against_bearish_btc_still_requires_mirrored_confirmation(self):
        allowed, reason = scanner.btc_countertrend_gate(
            "LONG", "نزولی", "سقف و کف بالاتر", False, False,
            "صعودی (HH/HL)", "صعودی (HH/HL)", self.sr
        )
        self.assertFalse(allowed)
        self.assertIn("BTC نزولی", reason)

    def test_long_can_follow_confirmed_altcoin_4h_and_15m_trend_against_btc(self):
        allowed, reason = scanner.btc_countertrend_gate(
            "LONG", "نزولی", "سقف و کف بالاتر", False, False,
            "صعودی (HH/HL)", "ترکیبی/درحال‌تغییر", self.sr,
            dow_4h="صعودی (HH/HL)"
        )
        self.assertTrue(allowed)
        self.assertIn("روند صعودی مستقل", reason)

    def test_long_is_not_unlocked_when_altcoin_15m_structure_opposes(self):
        allowed, reason = scanner.btc_countertrend_gate(
            "LONG", "نزولی", "سقف و کف پایین‌تر", False, False,
            "صعودی (HH/HL)", "ترکیبی/درحال‌تغییر", self.sr,
            dow_4h="صعودی (HH/HL)"
        )
        self.assertFalse(allowed)
        self.assertIn("BTC نزولی", reason)

    def test_with_btc_trend_no_extra_countertrend_gate_is_applied(self):
        allowed, reason = scanner.btc_countertrend_gate(
            "SHORT", "نزولی", "سقف و کف پایین‌تر", False, False,
            "نزولی (LH/LL)", "نزولی (LH/LL)", self.sr
        )
        self.assertTrue(allowed)
        self.assertIsNone(reason)

    def test_long_against_bearish_btc_allowed_with_aligned_reclaim(self):
        allowed, reason = scanner.btc_countertrend_gate(
            "LONG", "نزولی", "سقف و کف بالاتر", True, False,
            "صعودی (HH/HL)", "صعودی (HH/HL)", self.sr
        )
        self.assertTrue(allowed)
        self.assertIsNone(reason)

    def test_long_against_bearish_btc_retest_passes_when_1h_is_mixed(self):
        self.sr.update({
            "breakout": "شکست مقاومت با تثبیت کندلی",
            "retest": "پولبک موفق",
            "long_points": 12,
        })
        allowed, reason = scanner.btc_countertrend_gate(
            "LONG", "نزولی", "سقف و کف بالاتر", False, False,
            "صعودی (HH/HL)", "ترکیبی/درحال‌تغییر", self.sr
        )
        self.assertTrue(allowed)
        self.assertIsNone(reason)

    def test_long_against_bearish_btc_still_rejected_when_alt_4h_is_bearish_and_1h_mixed(self):
        self.sr.update({
            "breakout": "شکست مقاومت با تثبیت کندلی",
            "retest": "پولبک موفق",
            "long_points": 12,
        })
        allowed, reason, cap = scanner.higher_timeframe_direction_gate(
            "LONG", "ترکیبی/درحال‌تغییر", "نزولی (LH/LL)",
            "نزولی", self.sr, structure="سقف و کف بالاتر",
            dow_15m="صعودی (HH/HL)"
        )
        self.assertFalse(allowed)
        self.assertIn("روند صعودی 1h", reason)
        self.assertEqual(cap, 0)


class HistoricalUniverseFilterTests(unittest.TestCase):
    def test_noncrypto_and_removed_symbols_do_not_enter_crypto_calibration(self):
        records = [
            {"symbol": "BTC_USDT", "side": "SHORT", "estimated_r": 1.0},
            {"symbol": "MRVL_USDT", "side": "SHORT", "estimated_r": -1.0},
            {"symbol": "DELISTED_USDT", "side": "LONG", "estimated_r": -1.0},
        ]
        filtered = scanner.filter_closed_records_to_universe(
            records, {"BTC_USDT", "ETH_USDT"}
        )
        self.assertEqual([item["symbol"] for item in filtered], ["BTC_USDT"])

    def test_universe_filter_is_case_insensitive(self):
        records = [{"symbol": "btc_usdt", "side": "LONG", "estimated_r": 1.0}]
        filtered = scanner.filter_closed_records_to_universe(records, {"BTC_USDT"})
        self.assertEqual(len(filtered), 1)


class HigherTimeframeDirectionGateTests(unittest.TestCase):
    def setUp(self):
        self.confirmed_short_retest = {
            "breakout": "شکست حمایت با تثبیت کندلی",
            "retest": "پولبک موفق به حمایت شکسته‌شده",
            "short_points": 12,
            "long_points": 0,
        }

    def test_short_against_bullish_4h_is_rejected_without_1h_confirmation(self):
        allowed, reason, cap = scanner.higher_timeframe_direction_gate(
            "SHORT", "ترکیبی/درحال‌تغییر", "صعودی (HH/HL)",
            "نزولی", {"breakout": "شکست حمایت", "retest": "بدون بازآزمایی", "short_points": 8}
        )
        self.assertFalse(allowed)
        self.assertIn("خلاف جهت داو 4h", reason)
        self.assertEqual(cap, 0)

    def test_counter_4h_short_needs_all_three_confirmations(self):
        allowed, reason, cap = scanner.higher_timeframe_direction_gate(
            "SHORT", "نزولی (LH/LL)", "صعودی (HH/HL)",
            "نزولی", self.confirmed_short_retest
        )
        self.assertTrue(allowed)
        self.assertEqual(cap, 69)

    def test_mixed_1h_and_4h_caps_score_at_69(self):
        allowed, reason, cap = scanner.higher_timeframe_direction_gate(
            "SHORT", "ترکیبی/درحال‌تغییر", "ترکیبی/درحال‌تغییر",
            "نزولی", self.confirmed_short_retest
        )
        self.assertTrue(allowed)
        self.assertEqual(cap, 69)

    def test_aligned_1h_and_4h_have_no_extra_cap(self):
        allowed, reason, cap = scanner.higher_timeframe_direction_gate(
            "SHORT", "نزولی (LH/LL)", "نزولی (LH/LL)",
            "نزولی", self.confirmed_short_retest
        )
        self.assertTrue(allowed)
        self.assertEqual(cap, 100)

    def test_long_against_bearish_4h_can_pass_with_confirmed_reclaim(self):
        allowed, reason, cap = scanner.higher_timeframe_direction_gate(
            "LONG", "صعودی (HH/HL)", "نزولی (LH/LL)",
            "نزولی", {"breakout": "بدون شکست معتبر", "retest": "بدون بازآزمایی",
                      "long_points": 0, "short_points": 0},
            long_reclaim=True, structure="سقف و کف بالاتر",
            dow_15m="صعودی (HH/HL)"
        )
        self.assertTrue(allowed)
        self.assertEqual(cap, 69)
        self.assertIn("reclaim معتبر", reason)



class ShadowValidationTests(unittest.TestCase):
    def make_signal(self):
        return {
            "symbol": "BTC_USDT", "side": "SHORT",
            "entry": 100.0, "stop": 105.0, "tp1": 95.0, "tp2": 90.0,
            "candle_time": 1_800_000_000,
            "created_at": "2026-12-10T00:00:00+00:00",
            "quality_score": 82, "raw_quality_score": 82,
            "risk_budget": 0.3, "rsi": 38.0, "adx": 25.0,
            "atr_pct": 0.01, "btc_bias": "نزولی",
            "structure": "سقف و کف پایین‌تر",
            "dow_15m": "نزولی (LH/LL)",
            "dow_1h": "نزولی (LH/LL)",
            "dow_4h": "ترکیبی/درحال‌تغییر",
            "entry_drift_atr": 0.2, "tp1_r": 1.0, "tp2_r": 2.0,
            "stop_basis": "test", "target_basis": "test", "reasons": [],
        }

    def test_shadow_candidate_is_recorded_once_per_signal_candle(self):
        performance = {"shadow_pending": [], "shadow_closed": []}
        signal = self.make_signal()
        self.assertTrue(scanner.record_shadow_candidate(performance, signal))
        self.assertFalse(scanner.record_shadow_candidate(performance, signal))
        self.assertEqual(len(performance["shadow_pending"]), 1)
        self.assertEqual(performance.get("pending", []), [])

    @patch.object(scanner, "send_telegram")
    def test_shadow_outcomes_never_create_telegram_notifications(self, send):
        performance = {"notification_outbox": []}
        item = {"symbol": "BTC_USDT", "side": "SHORT", "candle_time": 123,
                "tracking_type": "shadow"}
        scanner.enqueue_outcome_alert(performance, item, "TP1", "shadow")
        self.assertEqual(performance["notification_outbox"], [])
        send.assert_not_called()

    def test_shadow_candidate_does_not_block_live_signal_same_symbol(self):
        performance = {"pending": [], "closed": [], "shadow_pending": [], "shadow_closed": []}
        scanner.record_shadow_candidate(performance, self.make_signal())
        self.assertIsNone(scanner.signal_block_reason(performance, "BTC_USDT"))



class MinuteOutcomeTrackingTests(unittest.TestCase):
    def make_item(self):
        created = scanner.datetime.now(scanner.timezone.utc) - timedelta(minutes=4)
        return {
            "symbol": "TEST_USDT", "side": "LONG",
            "entry": 100.0, "stop": 95.0, "tp1": 105.0, "tp2": 110.0,
            "candle_time": 123456, "created_at": created.isoformat(),
            "tp1_hit": False,
        }

    @patch.object(scanner, "get_candles_in_range")
    def test_tp1_is_detected_from_one_minute_candle_without_waiting_for_15m(self, get_minutes):
        item = self.make_item()
        now_ms = int(scanner.time.time() * 1000)
        minute_open = ((now_ms - 180_000) // 60_000) * 60_000
        get_minutes.return_value = [{
            "time": minute_open, "open": 100.0, "high": 106.0,
            "low": 99.0, "close": 105.5, "volume": 10.0,
        }]
        performance = {"pending": [item], "closed": []}

        scanner.update_signal_outcomes(performance)

        self.assertEqual(len(performance["pending"]), 1)
        self.assertTrue(item["tp1_hit"])
        self.assertEqual(len(performance["notification_outbox"]), 1)
        self.assertIn(":TP1", performance["notification_outbox"][0]["id"])
        self.assertEqual(
            performance["notification_outbox"][0]["event_candle_closed_at"],
            scanner.datetime.fromtimestamp((minute_open + 60_000) / 1000,
                                           tz=scanner.timezone.utc).isoformat(),
        )

    @patch.object(scanner, "get_candles_in_range")
    def test_tp1_then_tp2_are_detected_in_minute_order(self, get_minutes):
        item = self.make_item()
        now_ms = int(scanner.time.time() * 1000)
        first = ((now_ms - 180_000) // 60_000) * 60_000
        get_minutes.return_value = [
            {"time": first, "open": 100.0, "high": 106.0,
             "low": 99.0, "close": 105.5, "volume": 10.0},
            {"time": first + 60_000, "open": 105.5, "high": 111.0,
             "low": 105.0, "close": 110.5, "volume": 10.0},
        ]
        performance = {"pending": [item], "closed": []}

        scanner.update_signal_outcomes(performance)

        self.assertEqual(performance["pending"], [])
        self.assertEqual(performance["closed"][0]["result"], "TP2")
        self.assertEqual(
            [alert["id"].rsplit(":", 1)[-1] for alert in performance["notification_outbox"]],
            ["TP1", "TP2"],
        )

    @patch.object(scanner, "get_candles_in_range")
    def test_stop_and_tp_in_same_minute_are_marked_ambiguous(self, get_minutes):
        item = self.make_item()
        now_ms = int(scanner.time.time() * 1000)
        minute_open = ((now_ms - 180_000) // 60_000) * 60_000
        get_minutes.return_value = [{
            "time": minute_open, "open": 100.0, "high": 106.0,
            "low": 94.0, "close": 101.0, "volume": 10.0,
        }]
        performance = {"pending": [item], "closed": []}

        scanner.update_signal_outcomes(performance)

        self.assertEqual(performance["pending"], [])
        self.assertEqual(performance["closed"][0]["result"],
                         "AMBIGUOUS_SL_TP_SAME_1M_CANDLE")
        self.assertEqual(performance["notification_outbox"][0]["id"].rsplit(":", 1)[-1],
                         "AMBIGUOUS")



class ShadowOutcomeClassificationTests(unittest.TestCase):
    @patch.object(scanner, "get_candles_in_range")
    def test_shadow_outcome_is_moved_to_shadow_history_not_live_history(self, get_minutes):
        now = scanner.datetime.now(scanner.timezone.utc)
        created = now - timedelta(minutes=40)
        candle_time = (int(now.timestamp() * 1000) // 60_000 - 20) * 60_000
        get_minutes.return_value = [{
            "time": candle_time, "open": 100.0, "high": 106.0,
            "low": 98.0, "close": 104.0, "volume": 1.0,
        }]
        shadow = {
            "symbol": "BTC_USDT", "side": "SHORT",
            "entry": 100.0, "stop": 105.0, "tp1": 95.0, "tp2": 90.0,
            "candle_time": candle_time,
            "created_at": created.isoformat(),
            "tp1_hit": False, "tracking_type": "shadow",
            "execution_status": "not_executed",
        }
        performance = {
            "pending": [], "closed": [],
            "shadow_pending": [shadow], "shadow_closed": [],
            "notification_outbox": [],
        }

        scanner.track_shadow_outcomes(performance)

        self.assertEqual(performance["shadow_pending"], [])
        self.assertEqual(len(performance["shadow_closed"]), 1)
        self.assertEqual(performance["shadow_closed"][0]["result"], "SL")
        self.assertEqual(performance["shadow_closed"][0]["tracking_type"], "shadow")
        self.assertEqual(performance["shadow_closed"][0]["execution_status"], "not_executed")
        self.assertEqual(performance["closed"], [])
        self.assertEqual(performance["pending"], [])
        self.assertEqual(performance["notification_outbox"], [])


class ShadowHistoryIsolationTests(unittest.TestCase):
    def test_shadow_results_are_not_part_of_live_calibration_input(self):
        live_closed = [{"symbol": "BTC_USDT", "side": "LONG", "estimated_r": 1.0}]
        shadow_closed = [{"symbol": "BTC_USDT", "side": "SHORT", "estimated_r": -1.0}]
        live_stats = scanner.build_performance_analytics(live_closed)
        shadow_stats = scanner.build_performance_analytics(shadow_closed)
        self.assertEqual(live_stats["overall"]["net_r"], 1.0)
        self.assertEqual(shadow_stats["overall"]["net_r"], -1.0)
        self.assertEqual(live_stats["by_side"]["SHORT"]["scored_records"], 0)


class ShadowAutoPromotionTests(unittest.TestCase):
    def test_direction_is_not_released_before_minimum_forward_sample(self):
        records = [
            {"side": "SHORT", "estimated_r": 0.5, "closed_at": f"2026-12-01T00:{i:02d}:00+00:00"}
            for i in range(49)
        ]
        ready, reason = scanner.shadow_side_release_decision(
            {"shadow_closed": records}, "SHORT"
        )
        self.assertFalse(ready)
        self.assertIn("49/50", reason)

    def test_direction_is_released_only_after_positive_shadow_expectancy(self):
        records = []
        for i in range(15):
            records.append({
                "side": "SHORT", "estimated_r": -0.2,
                "closed_at": f"2026-12-01T00:{i:02d}:00+00:00"
            })
        for i in range(15, 50):
            records.append({
                "side": "SHORT", "estimated_r": 0.5,
                "closed_at": f"2026-12-01T00:{i:02d}:00+00:00"
            })
        ready, reason = scanner.shadow_side_release_decision(
            {"shadow_closed": records}, "SHORT"
        )
        self.assertTrue(ready)
        self.assertIn("آزادسازی خودکار", reason)

    def test_bad_shadow_expectancy_keeps_direction_quarantined(self):
        records = [
            {"side": "SHORT", "estimated_r": -0.5,
             "closed_at": f"2026-12-01T00:{i:02d}:00+00:00"}
            for i in range(50)
        ]
        ready, _ = scanner.shadow_side_release_decision(
            {"shadow_closed": records}, "SHORT"
        )
        self.assertFalse(ready)


class AdvancedContextPersistenceTests(unittest.TestCase):
    def test_shadow_records_keep_advanced_analysis_for_later_validation(self):
        signal = {
            "symbol": "ETH_USDT", "side": "SHORT", "entry": 100.0,
            "stop": 105.0, "tp1": 95.0, "tp2": 90.0,
            "candle_time": 123456, "created_at": "2026-12-10T00:00:00+00:00",
            "advanced_context": {"regime": {"regime": "trending"},
                                 "liquidity_sweep": {"signal": "buy_side_liquidity_sweep"}},
        }
        performance = {"shadow_pending": [], "shadow_closed": []}
        self.assertTrue(scanner.record_shadow_candidate(performance, signal))
        self.assertEqual(
            performance["shadow_pending"][0]["advanced_context"]["regime"]["regime"],
            "trending",
        )

    def test_signal_message_exposes_advanced_analysis(self):
        signal = {
            "symbol": "ETH_USDT", "side": "LONG", "entry": 100.0, "stop": 95.0,
            "tp1": 110.0, "tp2": 120.0, "tp1_r": 2.0, "tp2_r": 4.0,
            "entry_drift_atr": 0.2, "stop_basis": "test", "target_basis": "test",
            "leverage": 10, "notional": 20.0, "margin": 2.0,
            "risk_budget": 0.3, "estimated_total_loss": 0.31,
            "safe_max_leverage_est": 15, "quality_score": 80,
            "structure": "higher highs", "adx": 25.0,
            "dow_15m": "up", "dow_1h": "up", "dow_4h": "up",
            "sr_15m": {"support": 90.0, "resistance": 110.0, "support_touches": 2,
                       "resistance_touches": 1, "breakout": "none",
                       "break_level": None, "retest": "none"},
            "sr_1h": {"breakout": "none", "break_level": None, "retest": "none"},
            "sr_4h": {"breakout": "none", "break_level": None, "retest": "none"},
            "vwap": 99.0, "depth_imbalance": None, "trade_imbalance": None,
            "funding_rate": None, "btc_bias": "bullish", "atr_pct": 0.01,
            "reasons": [], "rsi": 55.0,
            "advanced_context": {
                "regime": {"regime": "trending"},
                "patterns": {"patterns": ["engulfing_bullish"]},
                "liquidity_sweep": {"signal": "sell_side_liquidity_sweep"},
                "fvg": {"direction": "bullish"},
                "order_block_proxy": {"direction": "bullish"},
                "volume": {"relative_volume": 1.8, "obv_trend": "bullish", "cmf": 0.2},
            },
        }
        message = scanner.format_signal(signal)
        self.assertIn("رژیم بازار: trending", message)
        self.assertIn("engulfing_bullish", message)
        self.assertIn("sell_side_liquidity_sweep", message)
        self.assertIn("FVG: bullish", message)


class AnalysisRejectionDiagnosticsTests(unittest.TestCase):
    def setUp(self):
        scanner.ANALYSIS_REJECTIONS.clear()

    def test_rejection_counter_tracks_each_filter_reason(self):
        self.assertIsNone(scanner.record_analysis_rejection("no_directional_setup"))
        scanner.record_analysis_rejection("no_directional_setup")
        scanner.record_analysis_rejection("btc_countertrend_gate")
        self.assertEqual(scanner.ANALYSIS_REJECTIONS["no_directional_setup"], 2)
        self.assertEqual(scanner.ANALYSIS_REJECTIONS["btc_countertrend_gate"], 1)

    def test_summary_handles_empty_rejection_counts(self):
        scanner.log_analysis_rejection_summary()
        self.assertEqual(scanner.ANALYSIS_REJECTIONS, {})


class HigherTimeframeBreakConflictTests(unittest.TestCase):
    def test_long_is_rejected_when_1h_support_break_aligns_with_bearish_15m_and_btc(self):
        allowed, reason = scanner.higher_timeframe_break_conflict_gate(
            "LONG",
            "نزولی (LH/LL)",
            "ترکیبی/درحال‌تغییر",
            "نزولی",
            {"breakout": "شکست حمایت با تثبیت کندلی", "retest": "پولبک موفق"},
        )
        self.assertFalse(allowed)
        self.assertIn("1h", reason)

    def test_short_rule_is_mirrored_for_bullish_1h_resistance_break(self):
        allowed, reason = scanner.higher_timeframe_break_conflict_gate(
            "SHORT",
            "صعودی (HH/HL)",
            "ترکیبی/درحال‌تغییر",
            "صعودی",
            {"breakout": "شکست مقاومت با تثبیت کندلی", "retest": "پولبک موفق"},
        )
        self.assertFalse(allowed)
        self.assertIn("1h", reason)

    def test_single_opposing_1h_break_does_not_hard_block_setup(self):
        allowed, reason = scanner.higher_timeframe_break_conflict_gate(
            "LONG",
            "صعودی (HH/HL)",
            "ترکیبی/درحال‌تغییر",
            "صعودی",
            {"breakout": "شکست حمایت با تثبیت کندلی", "retest": "پولبک موفق"},
        )
        self.assertTrue(allowed)
        self.assertIsNone(reason)

    def test_unconfirmed_1h_break_does_not_trigger_hard_veto(self):
        allowed, reason = scanner.higher_timeframe_break_conflict_gate(
            "LONG",
            "نزولی (LH/LL)",
            "ترکیبی/درحال‌تغییر",
            "نزولی",
            {"breakout": "شکست حمایت با تثبیت کندلی", "retest": "بدون بازآزمایی"},
        )
        self.assertTrue(allowed)
        self.assertIsNone(reason)


class SignalQualityFloorTests(unittest.TestCase):
    def test_score_38_is_not_sendable(self):
        self.assertFalse(scanner.quality_score_is_sendable(38, minimum=45))

    def test_score_at_floor_is_sendable(self):
        self.assertTrue(scanner.quality_score_is_sendable(45, minimum=45))

    def test_quality_floor_can_be_configured(self):
        self.assertTrue(scanner.quality_score_is_sendable(50, minimum=50))
        self.assertFalse(scanner.quality_score_is_sendable(49, minimum=50))


class BreakoutFollowThroughTests(unittest.TestCase):
    def setUp(self):
        self.base_candles = [
            {"time": i, "open": 100.0, "high": 100.5, "low": 99.5,
             "close": 100.0, "volume": 100.0}
            for i in range(40)
        ]
        # A confirmed prior swing resistance at 101.0.
        self.base_candles[30].update({"high": 101.0, "close": 100.2})

    def test_first_closed_candle_above_resistance_is_pending_not_confirmed(self):
        rows = [dict(c) for c in self.base_candles]
        rows[-1].update({"open": 100.8, "high": 102.0, "low": 100.7,
                         "close": 101.8, "volume": 300.0})
        result = scanner.support_resistance_analysis(rows, 101.8, 1.0)
        self.assertIn("در انتظار کندل تأیید", result["breakout"])

    def test_two_consecutive_closes_above_resistance_confirm_follow_through(self):
        rows = [dict(c) for c in self.base_candles]
        rows[-2].update({"open": 100.8, "high": 102.0, "low": 100.7,
                         "close": 101.8, "volume": 300.0})
        rows[-1].update({"open": 101.5, "high": 102.2, "low": 101.4,
                         "close": 102.0, "volume": 180.0})
        result = scanner.support_resistance_analysis(rows, 102.0, 1.0)
        self.assertIn("تثبیت دوکندلی", result["breakout"])

    def test_first_closed_candle_below_support_is_pending_not_confirmed(self):
        rows = [dict(c) for c in self.base_candles]
        rows[30].update({"low": 99.0, "close": 99.8})
        rows[-1].update({"open": 99.2, "high": 99.3, "low": 98.0,
                         "close": 98.2, "volume": 300.0})
        result = scanner.support_resistance_analysis(rows, 98.2, 1.0)
        self.assertIn("در انتظار کندل تأیید", result["breakout"])


class UnconfirmedBreakoutQualityCapTests(unittest.TestCase):
    def setUp(self):
        self.sr_15m = {
            "breakout": "شکست اولیه مقاومت؛ در انتظار کندل تأیید",
            "retest": "بدون بازآزمایی",
        }
        self.sr_1h = {
            "breakout": "شکست مقاومت با تثبیت دوکندلی",
            "retest": "بدون بازآزمایی",
        }
        self.sr_4h = {
            "breakout": "شکست مقاومت با تثبیت دوکندلی",
            "retest": "بدون بازآزمایی",
        }

    def cap(self, **overrides):
        args = {
            "side": "LONG",
            "sr_15m": self.sr_15m,
            "sr_1h": self.sr_1h,
            "sr_4h": self.sr_4h,
            "dow_1h": "صعودی (HH/HL)",
            "dow_4h": "صعودی (HH/HL)",
            "relative_volume": 1.5,
            "obv_trend": "bullish",
            "cmf": 0.12,
        }
        args.update(overrides)
        return scanner.unconfirmed_breakout_quality_cap(**args)

    def test_strong_dual_higher_timeframe_confirmation_raises_ceiling_to_74(self):
        self.assertEqual(self.cap(), 74)

    def test_weak_volume_and_opposing_obv_keep_ceiling_at_64(self):
        self.assertEqual(self.cap(relative_volume=0.81, obv_trend="bearish"), 64)

    def test_opposing_one_hour_dow_keeps_ceiling_at_64(self):
        self.assertEqual(self.cap(dow_1h="نزولی (LH/LL)"), 64)

    def test_both_higher_timeframe_breaks_must_be_confirmed(self):
        weak_1h = dict(self.sr_1h, breakout="بدون شکست معتبر")
        self.assertEqual(self.cap(sr_1h=weak_1h), 64)

    def test_confirmed_15m_retest_removes_this_specific_ceiling(self):
        confirmed_15m = dict(
            self.sr_15m,
            breakout="شکست مقاومت با تثبیت کندلی",
            retest="پولبک موفق به مقاومت شکسته‌شده",
        )
        self.assertEqual(self.cap(sr_15m=confirmed_15m), 100)

    def test_short_logic_is_mirrored(self):
        sr_15m = {
            "breakout": "شکست اولیه حمایت؛ در انتظار کندل تأیید",
            "retest": "بدون بازآزمایی",
        }
        sr_1h = {
            "breakout": "شکست حمایت با تثبیت دوکندلی",
            "retest": "بدون بازآزمایی",
        }
        sr_4h = {
            "breakout": "شکست حمایت با تثبیت دوکندلی",
            "retest": "بدون بازآزمایی",
        }
        self.assertEqual(
            scanner.unconfirmed_breakout_quality_cap(
                "SHORT", sr_15m, sr_1h, sr_4h,
                "نزولی (LH/LL)", "نزولی (LH/LL)",
                1.5, "bearish", -0.12
            ),
            74,
        )



class RangingBreakoutQualityCapTests(unittest.TestCase):
    def setUp(self):
        self.sr_15m_short = {
            "breakout": "شکست اولیه حمایت؛ در انتظار کندل تأیید",
            "retest": "بدون بازآزمایی",
        }
        self.sr_1h_short = {
            "breakout": "شکست اولیه حمایت؛ در انتظار کندل تأیید",
            "retest": "بدون بازآزمایی",
        }
        self.sr_1h_confirmed_short = {
            "breakout": "شکست حمایت با تثبیت دوکندلی",
            "retest": "بدون بازآزمایی",
        }

    def test_saga_like_short_in_range_with_low_adx_is_capped_not_rejected(self):
        cap, reason = scanner.ranging_breakout_quality_cap(
            "SHORT", "ranging", 16.9, self.sr_15m_short,
            self.sr_1h_short, True
        )
        self.assertEqual(cap, 68)
        self.assertIn("1h تأیید نشده", reason)

    def test_opposing_vwap_reduces_the_ceiling_further(self):
        cap, reason = scanner.ranging_breakout_quality_cap(
            "SHORT", "ranging", 16.9, self.sr_15m_short,
            self.sr_1h_short, False
        )
        self.assertEqual(cap, 62)
        self.assertIn("مخالف VWAP", reason)

    def test_confirmed_one_hour_break_removes_range_provisional_cap(self):
        cap, reason = scanner.ranging_breakout_quality_cap(
            "SHORT", "ranging", 16.9, self.sr_15m_short,
            self.sr_1h_confirmed_short, True
        )
        self.assertEqual(cap, 100)
        self.assertIsNone(reason)

    def test_trending_regime_is_not_penalized_by_this_cap(self):
        cap, reason = scanner.ranging_breakout_quality_cap(
            "SHORT", "trending", 16.9, self.sr_15m_short,
            self.sr_1h_short, True
        )
        self.assertEqual(cap, 100)
        self.assertIsNone(reason)

    def test_long_logic_is_symmetric(self):
        sr_15m = {
            "breakout": "شکست اولیه مقاومت؛ در انتظار کندل تأیید",
            "retest": "بدون بازآزمایی",
        }
        sr_1h = {
            "breakout": "شکست اولیه مقاومت؛ در انتظار کندل تأیید",
            "retest": "بدون بازآزمایی",
        }
        cap, _ = scanner.ranging_breakout_quality_cap(
            "LONG", "ranging", 17.5, sr_15m, sr_1h, True
        )
        self.assertEqual(cap, 68)



class HigherTimeframeRetestConfluenceBonusTests(unittest.TestCase):
    def setUp(self):
        self.sr_1h_long = {
            "breakout": "شکست مقاومت با تثبیت کندلی",
            "retest": "پولبک موفق به مقاومت شکسته‌شده",
        }
        self.sr_1h_short = {
            "breakout": "شکست حمایت با تثبیت کندلی",
            "retest": "پولبک موفق به حمایت شکسته‌شده",
        }

    def test_long_gets_small_bonus_when_1h_retest_4h_dow_and_vwap_align(self):
        self.assertEqual(
            scanner.higher_timeframe_retest_confluence_bonus(
                "LONG", self.sr_1h_long, "صعودی (HH/HL)", True
            ),
            4,
        )

    def test_short_logic_is_symmetric(self):
        self.assertEqual(
            scanner.higher_timeframe_retest_confluence_bonus(
                "SHORT", self.sr_1h_short, "نزولی (LH/LL)", True
            ),
            4,
        )

    def test_no_bonus_without_successful_retest(self):
        pending = dict(self.sr_1h_long, retest="بدون بازآزمایی")
        self.assertEqual(
            scanner.higher_timeframe_retest_confluence_bonus(
                "LONG", pending, "صعودی (HH/HL)", True
            ),
            0,
        )

    def test_no_bonus_when_four_hour_dow_opposes(self):
        self.assertEqual(
            scanner.higher_timeframe_retest_confluence_bonus(
                "LONG", self.sr_1h_long, "نزولی (LH/LL)", True
            ),
            0,
        )

    def test_no_bonus_when_vwap_opposes(self):
        self.assertEqual(
            scanner.higher_timeframe_retest_confluence_bonus(
                "LONG", self.sr_1h_long, "صعودی (HH/HL)", False
            ),
            0,
        )



class LowEntryQualityConfirmationGateTests(unittest.TestCase):
    def setUp(self):
        self.sr_1h_long = {
            "breakout": "شکست مقاومت با تثبیت کندلی",
            "retest": "پولبک موفق به مقاومت شکسته‌شده",
        }
        self.sr_1h_short = {
            "breakout": "شکست حمایت با تثبیت دوکندلی",
            "retest": "بدون بازآزمایی",
        }

    def test_very_weak_entry_is_blocked_without_higher_timeframe_confirmation(self):
        ok, reason = scanner.low_entry_quality_confirmation_gate(
            "LONG", 41, {"breakout": "بدون شکست معتبر", "retest": "بدون بازآزمایی"},
            "صعودی (HH/HL)", True
        )
        self.assertFalse(ok)
        self.assertIn("شکست/پولبک تأییدشده 1h", reason)

    def test_very_weak_entry_passes_with_1h_retest_4h_dow_and_vwap(self):
        ok, reason = scanner.low_entry_quality_confirmation_gate(
            "LONG", 41, self.sr_1h_long, "صعودی (HH/HL)", True
        )
        self.assertTrue(ok)
        self.assertIn("تأیید مستقل", reason)

    def test_opposing_vwap_blocks_very_weak_entry(self):
        ok, _ = scanner.low_entry_quality_confirmation_gate(
            "LONG", 40, self.sr_1h_long, "صعودی (HH/HL)", False
        )
        self.assertFalse(ok)

    def test_opposing_four_hour_dow_blocks_very_weak_entry(self):
        ok, _ = scanner.low_entry_quality_confirmation_gate(
            "SHORT", 40, self.sr_1h_short, "صعودی (HH/HL)", True
        )
        self.assertFalse(ok)

    def test_medium_entry_quality_remains_eligible_without_extra_gate(self):
        ok, reason = scanner.low_entry_quality_confirmation_gate(
            "LONG", 52, {"breakout": "بدون شکست معتبر"}, "نزولی (LH/LL)", False
        )
        self.assertTrue(ok)
        self.assertIsNone(reason)

    def test_high_entry_quality_remains_eligible(self):
        ok, reason = scanner.low_entry_quality_confirmation_gate(
            "SHORT", 71, {}, "صعودی (HH/HL)", False
        )
        self.assertTrue(ok)
        self.assertIsNone(reason)

    def test_short_gate_is_symmetric(self):
        ok, _ = scanner.low_entry_quality_confirmation_gate(
            "SHORT", 42, self.sr_1h_short, "نزولی (LH/LL)", True
        )
        self.assertTrue(ok)




class LongContinuationConfirmationTests(unittest.TestCase):
    def setUp(self):
        self.current = {"open": 100.0, "high": 103.0, "low": 99.8, "close": 102.5}
        self.previous = {"open": 101.0, "high": 102.0, "low": 99.7, "close": 100.8}

    def test_confirmed_two_candle_pullback_with_higher_timeframe_support_passes(self):
        self.assertTrue(scanner.long_continuation_confirmation(
            self.current, self.previous, 100.0, 2.0, 56.0, 0.84,
            "صعودی (HH/HL)", "ترکیبی/درحال‌تغییر"
        ))

    def test_rejects_without_higher_timeframe_support(self):
        self.assertFalse(scanner.long_continuation_confirmation(
            self.current, self.previous, 100.0, 2.0, 56.0, 0.84,
            "ترکیبی/درحال‌تغییر", "نزولی (LH/LL)"
        ))

    def test_rejects_weak_recovery_close(self):
        self.assertFalse(scanner.long_continuation_confirmation(
            self.current, self.previous, 100.0, 2.0, 56.0, 0.50,
            "صعودی (HH/HL)", "صعودی (HH/HL)"
        ))

    def test_rejects_rsi_outside_continuation_band(self):
        self.assertFalse(scanner.long_continuation_confirmation(
            self.current, self.previous, 100.0, 2.0, 72.0, 0.84,
            "صعودی (HH/HL)", "صعودی (HH/HL)"
        ))


class EntryIntegrityRegressionTests(unittest.TestCase):
    def test_entry_score_cap_limits_trend_inflation(self):
        self.assertEqual(scanner.entry_quality_score_cap(30), 64)
        self.assertEqual(scanner.entry_quality_score_cap(50), 72)
        self.assertEqual(scanner.entry_quality_score_cap(65), 80)
        self.assertEqual(scanner.entry_quality_score_cap(66), 100)

    def test_live_long_signal_is_rejected_after_stop_or_excessive_drift(self):
        signal = {"side": "LONG", "entry": 100.0, "stop": 95.0,
                  "atr_15m": 2.0, "atr_pct": 0.02}
        self.assertFalse(scanner.validate_signal_live_price(signal, 95.0)[0])
        allowed, reason = scanner.validate_signal_live_price(signal, 102.0)
        self.assertFalse(allowed)
        self.assertIn("ATR", reason)
        self.assertTrue(scanner.validate_signal_live_price(signal, 101.0)[0])

    def test_live_short_signal_is_rejected_after_stop_or_excessive_drift(self):
        signal = {"side": "SHORT", "entry": 100.0, "stop": 105.0,
                  "atr_15m": 2.0, "atr_pct": 0.02}
        self.assertFalse(scanner.validate_signal_live_price(signal, 105.0)[0])
        allowed, reason = scanner.validate_signal_live_price(signal, 98.0)
        self.assertFalse(allowed)
        self.assertIn("ATR", reason)
        self.assertTrue(scanner.validate_signal_live_price(signal, 99.0)[0])

    def test_invalid_live_price_is_rejected(self):
        signal = {"side": "LONG", "entry": 100.0, "stop": 95.0, "atr_15m": 2.0}
        self.assertFalse(scanner.validate_signal_live_price(signal, 0)[0])


class SupportResistanceExecutionGateTests(unittest.TestCase):
    def setUp(self):
        self.atrs = {"15m": 1.0, "1h": 2.0, "4h": 5.0}

    def test_long_is_blocked_directly_below_resistance(self):
        sr = {"15m": {"resistance": 100.1, "resistance_touches": 3},
              "1h": {}, "4h": {}}
        allowed, reason, penalty, obstacle = scanner.support_resistance_entry_gate(
            "LONG", 100.0, self.atrs, sr
        )
        self.assertFalse(allowed)
        self.assertIn("مقاومت", reason)
        self.assertEqual(penalty, 0)
        self.assertEqual(obstacle["timeframe"], "15m")

    def test_short_is_blocked_directly_above_support(self):
        sr = {"15m": {"support": 99.9, "support_touches": 3},
              "1h": {}, "4h": {}}
        allowed, reason, _, obstacle = scanner.support_resistance_entry_gate(
            "SHORT", 100.0, self.atrs, sr
        )
        self.assertFalse(allowed)
        self.assertIn("حمایت", reason)
        self.assertEqual(obstacle["timeframe"], "15m")

    def test_long_rejects_recent_fake_resistance_breakout(self):
        sr = {"15m": {"breakout": "شکست جعلی مقاومت (سایه و برگشت)"},
              "1h": {}, "4h": {}}
        allowed, reason, _, _ = scanner.support_resistance_entry_gate(
            "LONG", 100.0, self.atrs, sr
        )
        self.assertFalse(allowed)
        self.assertIn("شکست جعلی", reason)

    def test_short_rejects_recent_fake_support_breakdown(self):
        sr = {"15m": {"breakout": "شکست جعلی حمایت (سایه و برگشت)"},
              "1h": {}, "4h": {}}
        allowed, reason, _, _ = scanner.support_resistance_entry_gate(
            "SHORT", 100.0, self.atrs, sr
        )
        self.assertFalse(allowed)
        self.assertIn("شکست جعلی", reason)

    def test_four_hour_fakeout_is_soft_penalty_not_hard_veto(self):
        sr = {"15m": {}, "1h": {},
              "4h": {"breakout": "شکست جعلی مقاومت (سایه و برگشت)"}}
        allowed, reason, penalty, _ = scanner.support_resistance_entry_gate(
            "LONG", 100.0, self.atrs, sr
        )
        self.assertTrue(allowed)
        self.assertEqual(penalty, 8)
        self.assertIn("4h", reason)

    def test_nearby_strong_higher_timeframe_obstacle_gets_soft_penalty(self):
        sr = {"15m": {},
              "1h": {"resistance": 100.8, "resistance_touches": 3},
              "4h": {}}
        allowed, reason, penalty, obstacle = scanner.support_resistance_entry_gate(
            "LONG", 100.0, self.atrs, sr
        )
        self.assertTrue(allowed)
        self.assertGreater(penalty, 0)
        self.assertIn("مانع", reason)
        self.assertEqual(obstacle["timeframe"], "1h")

    def test_distant_or_already_crossed_levels_do_not_block(self):
        sr = {"15m": {"resistance": 99.0, "resistance_touches": 5},
              "1h": {"resistance": 103.0, "resistance_touches": 1},
              "4h": {}}
        allowed, reason, penalty, _ = scanner.support_resistance_entry_gate(
            "LONG", 100.0, self.atrs, sr
        )
        self.assertTrue(allowed)
        self.assertIsNone(reason)
        self.assertEqual(penalty, 0)

    def test_touch_counter_counts_separated_visits_not_consecutive_candles(self):
        candles = [
            {"low": 99.8, "high": 100.2},
            {"low": 99.9, "high": 100.1},
            {"low": 99.7, "high": 100.3},
            {"low": 101.0, "high": 102.0},
            {"low": 101.0, "high": 102.0},
            {"low": 99.8, "high": 100.2},
        ]
        self.assertEqual(
            scanner.count_independent_level_touches(candles, 100.0, 0.25), 2
        )


class SetupQualityAndExpiryTests(unittest.TestCase):
    def test_weighted_reward_risk_is_net_of_estimated_costs(self):
        value = scanner.weighted_reward_risk(1.5, 2.5, 100.0, 5.0, cost_rate=0.001)
        self.assertAlmostEqual(value, 1.98)

    def test_weighted_reward_risk_rejects_invalid_risk(self):
        self.assertIsNone(scanner.weighted_reward_risk(1.0, 2.0, 100.0, 0.0))

    def test_quality_grades_require_both_score_and_reward_risk(self):
        self.assertEqual(scanner.quality_grade(90, 1.6), ("A", "عالی"))
        self.assertEqual(scanner.quality_grade(75, 1.2), ("B", "خوب"))
        self.assertEqual(scanner.quality_grade(90, 0.9), ("C", "احتیاط"))

    def test_next_four_hour_close_is_next_boundary(self):
        interval = 4 * 60 * 60 * 1000
        self.assertEqual(scanner.next_four_hour_close_ms(5 * interval + 123), 6 * interval)
        self.assertEqual(scanner.next_four_hour_close_ms(5 * interval), 6 * interval)

    def test_expired_pending_setup_no_longer_blocks_fresh_entry(self):
        now = scanner.datetime(2026, 1, 1, 8, 0, tzinfo=scanner.timezone.utc)
        performance = {"pending": [{"symbol": "BTC_USDT", "analysis_valid_until_ms": int(now.timestamp() * 1000) - 1}], "closed": []}
        self.assertIsNone(scanner.signal_block_reason(performance, "BTC_USDT", now=now))

    def test_unexpired_pending_setup_still_blocks(self):
        now = scanner.datetime(2026, 1, 1, 8, 0, tzinfo=scanner.timezone.utc)
        performance = {"pending": [{"symbol": "BTC_USDT", "analysis_valid_until_ms": int(now.timestamp() * 1000) + 1}], "closed": []}
        self.assertIn("هنوز", scanner.signal_block_reason(performance, "BTC_USDT", now=now))
