import unittest
from unittest.mock import patch

import scanner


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
        enqueue.assert_called_once()


if __name__ == "__main__":
    unittest.main()
