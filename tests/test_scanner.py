import unittest
from unittest.mock import patch

import scanner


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



class EntryQualityGateTests(unittest.TestCase):
    def setUp(self):
        self.no_break = {
            "breakout": "بدون شکست معتبر",
            "retest": "بدون بازآزمایی",
        }
        self.confirmed_break = {
            "breakout": "شکست حمایت با تثبیت کندلی",
            "retest": "پولبک موفق",
        }

    def reject(self, **overrides):
        args = {
            "side": "SHORT",
            "dow_15m": "نزولی (LH/LL)",
            "dow_1h": "نزولی (LH/LL)",
            "dow_4h": "نزولی (LH/LL)",
            "structure": "سقف و کف پایین‌تر",
            "current_adx": 24.0,
            "sr_15m": self.confirmed_break,
            "sr_1h": self.confirmed_break,
            "sr_4h": self.confirmed_break,
            "tp1_r": 1.40,
            "risk": 1.0,
            "entry": 100.0,
        }
        args.update(overrides)
        return scanner.signal_quality_rejection(**args)

    def test_bel_like_short_is_rejected(self):
        reason = self.reject(
            dow_15m="ترکیبی/درحال‌تغییر",
            dow_1h="نزولی (LH/LL)",
            dow_4h="صعودی (HH/HL)",
            structure="ترکیبی/رنج",
            current_adx=13.9,
            sr_15m=self.no_break,
            sr_1h=self.no_break,
            sr_4h=self.no_break,
            tp1_r=1.15,
        )
        self.assertIsNotNone(reason)
        self.assertTrue(
            "هدف اول" in reason or "خلاف روند داو 4h" in reason or "رنج" in reason
        )

    def test_low_adx_range_setup_without_confirmed_retest_is_rejected(self):
        reason = self.reject(current_adx=13.9, sr_15m=self.no_break)
        self.assertIn("رنج", reason)

    def test_countertrend_setup_needs_higher_timeframe_retest(self):
        reason = self.reject(
            dow_4h="صعودی (HH/HL)",
            sr_4h=self.no_break,
        )
        self.assertIn("روند داو 4h", reason)

    def test_mixed_4h_dow_without_confirmed_reversal_is_rejected(self):
        reason = self.reject(
            dow_4h="ترکیبی/درحال‌تغییر",
            sr_4h=self.no_break,
        )
        self.assertIsNotNone(reason)
        self.assertIn("روند داو 4h", reason)

    def test_unknown_4h_dow_without_confirmed_reversal_is_rejected(self):
        reason = self.reject(
            dow_4h="نامشخص",
            sr_4h=self.no_break,
        )
        self.assertIsNotNone(reason)
        self.assertIn("روند داو 4h", reason)

    def test_strong_fully_confirmed_countertrend_setup_can_pass(self):
        self.assertIsNone(self.reject(dow_4h="صعودی (HH/HL)"))

    def test_early_four_hour_transition_can_pass_with_1h_and_15m_structure_confirmation(self):
        reason = self.reject(
            dow_15m="ترکیبی/درحال‌تغییر",
            dow_1h="نزولی (LH/LL)",
            dow_4h="ترکیبی/درحال‌تغییر",
            structure="سقف و کف پایین‌تر",
            current_adx=20.8,
            sr_4h=self.confirmed_break,
            tp1_r=1.50,
        )
        self.assertIsNone(reason)

    def test_tp1_at_1_23r_is_not_blocked_by_default_floor(self):
        reason = self.reject(tp1_r=1.23)
        self.assertIsNone(reason)

    def test_tp1_below_minimum_r_is_rejected(self):
        reason = self.reject(tp1_r=1.15)
        self.assertIn("هدف اول", reason)

    def test_net_tp1_after_costs_must_remain_at_least_minimum(self):
        with patch.object(scanner, "EST_ROUND_TRIP_COST", 0.003):
            reason = self.reject(tp1_r=1.31, entry=100.0, risk=1.0)
        self.assertIn("بازده خالص", reason)

    def test_confirmed_trend_setup_with_good_reward_passes(self):
        self.assertIsNone(self.reject())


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


if __name__ == "__main__":
    unittest.main()
