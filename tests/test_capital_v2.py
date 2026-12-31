import unittest

from capital_v2 import (CapitalGuard, bootstrap_equity_paths, required_net_r_to_recover)


class CapitalV2Tests(unittest.TestCase):
    def test_fourteen_one_percent_losses_need_about_fifteen_r_to_recover(self):
        guard = CapitalGuard(initial_equity_usdt=100, risk_fraction=0.01)
        for _ in range(14):
            guard.record_pnl(-1.0)
        self.assertAlmostEqual(guard.equity_usdt, 86.0)
        self.assertAlmostEqual(guard.next_risk_usdt, 0.86)
        self.assertAlmostEqual(guard.recovery_r_required, 14.0 / 0.86)

    def test_loss_streak_does_not_increase_risk_fraction(self):
        guard = CapitalGuard(initial_equity_usdt=100, risk_fraction=0.01)
        guard.record_pnl(-1)
        guard.record_pnl(-1)
        self.assertAlmostEqual(guard.next_risk_usdt / guard.equity_usdt, 0.01)

    def test_recovery_r_is_zero_at_equity_peak(self):
        guard = CapitalGuard()
        self.assertEqual(guard.recovery_r_required, 0.0)

    def test_recovery_calculation(self):
        self.assertEqual(required_net_r_to_recover(14, 1), 14)
        with self.assertRaises(ValueError):
            required_net_r_to_recover(14, 0)

    def test_five_ten_fourteen_consecutive_one_percent_losses(self):
        expected = {5: 5.1535712813, 10: 10.5727355322, 14: 15.1084684728}
        for count, required_r in expected.items():
            guard = CapitalGuard(initial_equity_usdt=100, risk_fraction=0.01)
            for _ in range(count):
                guard.record_pnl(-guard.next_risk_usdt)
            self.assertAlmostEqual(guard.equity_usdt, 100 * (0.99 ** count))
            self.assertAlmostEqual(guard.recovery_r_required, required_r, places=8)

    def test_two_r_win_does_not_magically_erase_long_loss_streak(self):
        guard = CapitalGuard(initial_equity_usdt=100, risk_fraction=0.01)
        for _ in range(14):
            guard.record_pnl(-guard.next_risk_usdt)
        drawdown_before = guard.drawdown_usdt
        guard.record_pnl(2 * guard.next_risk_usdt)
        self.assertGreater(guard.drawdown_usdt, 0)
        self.assertLess(guard.drawdown_usdt, drawdown_before)

    def test_bootstrap_is_reproducible_and_reports_ranges(self):
        args = dict(net_r_results=[-1.0, 1.5, 2.0], trials=250,
                    trades_per_trial=40, seed=7)
        first = bootstrap_equity_paths(**args)
        second = bootstrap_equity_paths(**args)
        self.assertEqual(first, second)
        self.assertLessEqual(first.p05_final_equity_usdt,
                             first.median_final_equity_usdt)
        self.assertLessEqual(first.median_final_equity_usdt,
                             first.p95_final_equity_usdt)
        self.assertGreaterEqual(first.ruin_probability, 0.0)
        self.assertLessEqual(first.ruin_probability, 1.0)

    def test_bootstrap_rejects_empty_or_invalid_inputs(self):
        with self.assertRaises(ValueError):
            bootstrap_equity_paths([])
        with self.assertRaises(ValueError):
            bootstrap_equity_paths([-1, 2], trials=0)

    def test_zero_r_outcomes_preserve_equity(self):
        result = bootstrap_equity_paths([0.0], trials=10, trades_per_trial=20)
        self.assertEqual(result.median_final_equity_usdt, 100.0)
        self.assertEqual(result.median_max_drawdown_pct, 0.0)

    def test_rejects_base_risk_above_hard_cap(self):
        with self.assertRaises(ValueError):
            CapitalGuard(risk_fraction=0.02, max_risk_fraction=0.01)


if __name__ == "__main__":
    unittest.main()
