import unittest

from research_v2_replay import build_plans, evaluate_snapshot
from strategy_v2_price_action import StrategyConfig


def base():
    return [
        {"time": i + 1, "open": 100.0, "high": 101.0, "low": 99.0, "close": 100.0}
        for i in range(10)
    ]


class ResearchReplayTests(unittest.TestCase):
    def test_builds_long_plan_only_on_displacement_close(self):
        candles = base()
        candles[8] = {"time": 9, "open": 100.0, "high": 101.0, "low": 98.0, "close": 100.0}
        candles[9] = {"time": 10, "open": 100.0, "high": 103.0, "low": 99.5, "close": 102.5}
        snapshot = {"schema": "test", "symbols": {"AAA_USDT": {"Min15": candles}}}
        plans, series = build_plans(
            snapshot,
            config=StrategyConfig(range_lookback=5, structure_lookback=3, max_sweep_age=2),
        )
        self.assertEqual(len(plans), 1)
        self.assertEqual(plans[0].plan.side, "LONG")
        self.assertEqual(plans[0].plan.submitted_index, 9)
        self.assertIn("AAA_USDT:Min15", series)

    def test_builds_short_plan(self):
        candles = base()
        candles[8] = {"time": 9, "open": 100.0, "high": 102.0, "low": 99.0, "close": 100.0}
        candles[9] = {"time": 10, "open": 100.0, "high": 100.5, "low": 97.0, "close": 97.5}
        snapshot = {"schema": "test", "symbols": {"BBB_USDT": {"Min60": candles}}}
        plans, _ = build_plans(
            snapshot,
            config=StrategyConfig(range_lookback=5, structure_lookback=3, max_sweep_age=2),
        )
        self.assertEqual(len(plans), 1)
        self.assertEqual(plans[0].plan.side, "SHORT")

    def test_empty_snapshot_returns_zero_plans(self):
        report = evaluate_snapshot({"schema": "test", "symbols": {}})
        self.assertEqual(report["signal_plans"]["total"], 0)
        self.assertEqual(report["portfolio_summary"]["filled_trades"], 0)
        self.assertIn("LONG", report["side_performance"])
        self.assertIn("SHORT", report["side_performance"])
        self.assertIn("double_costs", report["cost_stress"])
        self.assertIn("Min15", report["timeframe_performance"])
        self.assertIn("Min60", report["timeframe_performance"])
        self.assertEqual(report["cost_stress"]["double_costs"]["summary"]["filled_trades"], 0)


if __name__ == "__main__":
    unittest.main()


class ReplayBootstrapReportTests(unittest.TestCase):
    def test_evaluate_snapshot_reports_bootstrap_sensitivity(self):
        from research_v2_replay import evaluate_snapshot
        report = evaluate_snapshot({"schema": "test", "symbols": {}})
        self.assertEqual(
            report["bootstrap_sensitivity"]["method"],
            "iid_resampling_of_accepted_trade_net_r",
        )
        self.assertIsNone(report["bootstrap_sensitivity"]["summary"])
        self.assertIn("cannot establish future profitability",
                      report["bootstrap_sensitivity"]["warning"])
