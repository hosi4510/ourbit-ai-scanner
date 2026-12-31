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

    def test_config_is_exposed(self):
        cfg = StrategyConfig(range_lookback=10, structure_lookback=4, max_sweep_age=2)
        self.assertEqual(cfg.range_lookback, 10)
        self.assertEqual(cfg.max_sweep_age, 2)


if __name__ == "__main__":
    unittest.main()
