import unittest

from price_action_strategy import evaluate_price_action


def c(o, h, low, close):
    return {"open": o, "high": h, "low": low, "close": close, "volume": 100}


class PriceActionStrategyTests(unittest.TestCase):
    def test_returns_none_without_confirmed_setup(self):
        rows = [c(10, 10.5, 9.5, 10) for _ in range(30)]
        self.assertIsNone(evaluate_price_action(rows, rows))

    def test_detects_confirmed_sell_side_sweep_for_long(self):
        rows = [c(10, 10.5, 9.5, 10) for _ in range(25)]
        rows[-2] = c(9.8, 10.0, 9.0, 9.7)  # sweep and reclaim prior low
        rows[-1] = c(9.7, 10.2, 9.6, 10.1)  # close above sweep candle high
        result = evaluate_price_action(rows, rows)
        self.assertIsNotNone(result)
        self.assertEqual(result["side"], "LONG")
        self.assertEqual(result["setup_type"], "LIQUIDITY_SWEEP_RECLAIM")

    def test_detects_confirmed_buy_side_sweep_for_short(self):
        rows = [c(10, 10.5, 9.5, 10) for _ in range(25)]
        rows[-2] = c(10.2, 11.0, 10.0, 10.3)
        rows[-1] = c(10.3, 10.4, 9.8, 9.9)
        result = evaluate_price_action(rows, rows)
        self.assertIsNotNone(result)
        self.assertEqual(result["side"], "SHORT")

    def test_rejects_long_against_clear_hourly_down_structure(self):
        m15 = [c(10, 10.5, 9.5, 10) for _ in range(25)]
        m15[-2] = c(9.8, 10.0, 9.0, 9.7)
        m15[-1] = c(9.7, 10.2, 9.6, 10.1)
        h1 = [c(30-i, 31-i, 29-i, 30-i) for i in range(25)]
        self.assertIsNone(evaluate_price_action(m15, h1))


if __name__ == "__main__":
    unittest.main()
