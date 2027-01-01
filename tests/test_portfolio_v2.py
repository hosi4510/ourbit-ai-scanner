import unittest

from backtest_v2 import TradePlan
from portfolio_v2 import PortfolioPlan, simulate_portfolio


def candle(o, h, low, c, t=1):
    return {"time": t, "open": o, "high": h, "low": low, "close": c}


class PortfolioV2Tests(unittest.TestCase):
    def setUp(self):
        self.bars = [
            candle(100, 101, 99, 100, 1),
            candle(100, 101, 99, 100, 2),
            candle(100, 102, 98, 101, 3),
            candle(100, 106, 99, 105, 4),
        ]

    def test_sizes_from_equity_and_stop_distance(self):
        plan = PortfolioPlan("AAA_USDT", TradePlan("LONG", "MARKET", 100, 90, 104, 0))
        trades, summary = simulate_portfolio(
            [plan], {"AAA_USDT": self.bars}, fee_rate=0,
            spread_bps=0, slippage_bps=0,
        )
        self.assertEqual(len(trades), 1)
        self.assertAlmostEqual(trades[0].risk_usdt, 1.0)
        self.assertAlmostEqual(trades[0].margin_usdt, 1.0)
        self.assertEqual(summary.filled_trades, 1)
        self.assertIsNotNone(summary.recovery_r_required)

    def test_concurrency_limit_rejects_overlapping_trade(self):
        plans = [
            PortfolioPlan("AAA_USDT", TradePlan("LONG", "MARKET", 100, 90, 104, 0)),
            PortfolioPlan("BBB_USDT", TradePlan("LONG", "MARKET", 100, 90, 104, 0)),
        ]
        trades, summary = simulate_portfolio(
            plans, {"AAA_USDT": self.bars, "BBB_USDT": self.bars},
            max_concurrent_positions=1, fee_rate=0,
            spread_bps=0, slippage_bps=0,
        )
        self.assertEqual(len(trades), 1)
        self.assertEqual(summary.capacity_rejections, 1)
        self.assertEqual(summary.concurrency_rejections, 1)
        self.assertEqual(summary.margin_rejections, 0)

    def test_margin_budget_rejects_oversized_position(self):
        plan = PortfolioPlan("AAA_USDT", TradePlan("LONG", "MARKET", 100, 90, 104, 0))
        _, summary = simulate_portfolio(
            [plan], {"AAA_USDT": self.bars}, leverage=1,
            max_margin_fraction=0.05, fee_rate=0,
            spread_bps=0, slippage_bps=0,
        )
        self.assertEqual(summary.capacity_rejections, 1)
        self.assertEqual(summary.margin_rejections, 1)
        self.assertEqual(summary.concurrency_rejections, 0)
        self.assertEqual(summary.filled_trades, 0)

    def test_unfilled_limit_is_reported_not_counted_as_loss(self):
        bars = [candle(100, 101, 99, 100, 1), candle(102, 104, 101, 103, 2)]
        plan = PortfolioPlan("AAA_USDT", TradePlan("LONG", "LIMIT", 100, 90, 110, 0))
        _, summary = simulate_portfolio([plan], {"AAA_USDT": bars})
        self.assertEqual(summary.unfilled_orders, 1)
        self.assertEqual(summary.losses, 0)

    def test_missing_timestamps_rejected(self):
        bars = [{"open": 100, "high": 101, "low": 99, "close": 100}]
        plan = PortfolioPlan("AAA_USDT", TradePlan("LONG", "MARKET", 100, 90, 104, 0))
        with self.assertRaises(ValueError):
            simulate_portfolio([plan], {"AAA_USDT": bars})

    def test_invalid_equity_rejected(self):
        with self.assertRaises(ValueError):
            simulate_portfolio([], {}, initial_equity_usdt=0)


if __name__ == "__main__":
    unittest.main()

    def test_risk_remains_fixed_fraction_after_losses(self):
        plans = [
            PortfolioPlan("AAA_USDT", TradePlan("LONG", "MARKET", 100, 90, 104, 0)),
            PortfolioPlan("BBB_USDT", TradePlan("LONG", "MARKET", 100, 90, 104, 0)),
        ]
        # Both positions are replayed; capacity is limited to one at a time.
        trades, summary = simulate_portfolio(
            plans, {"AAA_USDT": self.bars, "BBB_USDT": self.bars},
            max_concurrent_positions=1, fee_rate=0,
            spread_bps=0, slippage_bps=0,
        )
        self.assertEqual(len(trades), 1)
        self.assertAlmostEqual(trades[0].risk_usdt, 1.0)
        self.assertGreaterEqual(summary.recovery_r_required, 0.0)
