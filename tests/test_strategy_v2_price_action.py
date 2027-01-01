import unittest

from strategy_v2_price_action import StrategyConfig, detect_setup


def base(n=22):
    return [
        {"open": 100.0, "high": 101.0, "low": 99.0, "close": 100.0}
        for _ in range(n)
    ]


class StrategyV2Tests(unittest.TestCase):
    def test_insufficient_data_returns_none(self):
        self.assertIsNone(detect_setup(base(5)))

    def test_invalid_ohlcv_returns_none(self):
        candles = base()
        candles[-1] = {"open": 1, "high": 0, "low": 2, "close": 1}
        self.assertIsNone(detect_setup(candles))

    def test_no_sweep_returns_none(self):
        self.assertIsNone(detect_setup(base()))

    def test_detects_long_sweep_reclaim_and_structure_shift(self):
        candles = base(10)
        candles[8] = {"open": 100.0, "high": 101.0, "low": 98.0, "close": 100.0}
        candles[9] = {"open": 100.0, "high": 103.0, "low": 99.5, "close": 102.5}
        cfg = StrategyConfig(range_lookback=5, structure_lookback=3, max_sweep_age=2)
        setup = detect_setup(candles, cfg)
        self.assertIsNotNone(setup)
        self.assertEqual(setup.side, "LONG")
        self.assertEqual(setup.sweep_index, 8)
        self.assertEqual(setup.displacement_index, 9)

    def test_detects_short_sweep_reclaim_and_structure_shift(self):
        candles = base(10)
        candles[8] = {"open": 100.0, "high": 102.0, "low": 99.0, "close": 100.0}
        candles[9] = {"open": 100.0, "high": 100.5, "low": 97.0, "close": 97.5}
        cfg = StrategyConfig(range_lookback=5, structure_lookback=3, max_sweep_age=2)
        setup = detect_setup(candles, cfg)
        self.assertIsNotNone(setup)
        self.assertEqual(setup.side, "SHORT")
        self.assertEqual(setup.sweep_index, 8)
        self.assertEqual(setup.displacement_index, 9)

    def test_default_config_accepts_confirmation_after_several_bars(self):
        candles = base(20)
        candles.append({"open": 100.0, "high": 101.0, "low": 98.8, "close": 99.2})
        candles.extend([
            {"open": 100.0, "high": 101.0, "low": 99.0, "close": 100.0}
            for _ in range(7)
        ])
        candles.append({"open": 100.0, "high": 103.0, "low": 99.8, "close": 102.5})
        setup = detect_setup(candles)
        self.assertIsNotNone(setup)
        self.assertEqual(setup.side, "LONG")
        self.assertEqual(setup.sweep_index, 20)
        self.assertEqual(setup.displacement_index, len(candles) - 1)

    def test_short_score_rewards_strong_bearish_displacement(self):
        candles = base(10)
        candles[8] = {"open": 100.0, "high": 102.0, "low": 99.0, "close": 100.0}
        candles[9] = {"open": 100.0, "high": 100.5, "low": 97.0, "close": 97.5}
        cfg = StrategyConfig(range_lookback=5, structure_lookback=3, max_sweep_age=2)
        setup = detect_setup(candles, cfg)
        self.assertIsNotNone(setup)
        self.assertEqual(setup.side, "SHORT")
        self.assertGreaterEqual(setup.score, 65)

    def test_short_score_does_not_reject_weaker_displacement(self):
        candles = base(10)
        candles[8] = {"open": 100.0, "high": 102.0, "low": 99.0, "close": 100.0}
        # Still closes below structure, but has a weak body relative to its range.
        candles[9] = {"open": 100.0, "high": 104.0, "low": 96.0, "close": 98.8}
        cfg = StrategyConfig(range_lookback=5, structure_lookback=3, max_sweep_age=2)
        setup = detect_setup(candles, cfg)
        self.assertIsNotNone(setup)
        self.assertEqual(setup.side, "SHORT")
        self.assertLess(setup.score, 65)

    def test_config_is_exposed(self):
        cfg = StrategyConfig(range_lookback=10, structure_lookback=4, max_sweep_age=2)
        self.assertEqual(cfg.range_lookback, 10)
        self.assertEqual(cfg.max_sweep_age, 2)


if __name__ == "__main__":
    unittest.main()
