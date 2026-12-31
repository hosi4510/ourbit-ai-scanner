import unittest

from backtest_v2 import TradePlan, simulate_trade


def candle(o, h, low, c):
    return {"open": o, "high": h, "low": low, "close": c}


class BacktestV2Tests(unittest.TestCase):
    def test_market_entry_starts_after_submission_and_hits_target(self):
        bars = [candle(100, 101, 99, 100), candle(100, 106, 99, 105)]
        plan = TradePlan("LONG", "MARKET", 100, 95, 104, 0)
        result = simulate_trade(plan, bars, fee_rate=0, spread_bps=0, slippage_bps=0)
        self.assertEqual(result.status, "TARGET")
        self.assertEqual(result.entry_index, 1)
        self.assertAlmostEqual(result.gross_r, 0.8)

    def test_limit_order_can_remain_unfilled(self):
        bars = [candle(100, 101, 99, 100), candle(102, 104, 101, 103)]
        plan = TradePlan("LONG", "LIMIT", 100, 95, 110, 0)
        result = simulate_trade(plan, bars, fee_rate=0)
        self.assertEqual(result.status, "UNFILLED")
        self.assertIsNone(result.entry_price)

    def test_ambiguous_stop_and_target_resolves_to_stop(self):
        bars = [candle(100, 101, 99, 100), candle(100, 106, 94, 100)]
        plan = TradePlan("LONG", "MARKET", 100, 95, 105, 0)
        result = simulate_trade(plan, bars, fee_rate=0, spread_bps=0, slippage_bps=0)
        self.assertEqual(result.status, "STOP")
        self.assertAlmostEqual(result.gross_r, -1.0)

    def test_costs_reduce_net_r(self):
        bars = [candle(100, 101, 99, 100), candle(100, 106, 99, 105)]
        plan = TradePlan("LONG", "MARKET", 100, 95, 104, 0)
        result = simulate_trade(plan, bars, fee_rate=0.001, spread_bps=4, slippage_bps=3)
        self.assertLess(result.net_r, result.gross_r)

    def test_short_target(self):
        bars = [candle(100, 101, 99, 100), candle(100, 101, 94, 95)]
        plan = TradePlan("SHORT", "MARKET", 100, 105, 95, 0)
        result = simulate_trade(plan, bars, fee_rate=0, spread_bps=0, slippage_bps=0)
        self.assertEqual(result.status, "TARGET")
        self.assertEqual(result.side, "SHORT")

    def test_rejects_invalid_plan(self):
        bars = [candle(100, 101, 99, 100)]
        with self.assertRaises(ValueError):
            simulate_trade(TradePlan("LONG", "LIMIT", 100, 105, 95, 0), bars)


if __name__ == "__main__":
    unittest.main()
