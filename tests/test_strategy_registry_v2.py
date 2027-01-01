import unittest

from strategy_registry_v2 import (
    breakout_retest_vote,
    evaluate_strategy_registry,
    liquidity_sweep_vote,
)


def flat(n=24):
    return [
        {"open": 100.0, "high": 101.0, "low": 99.0, "close": 100.0}
        for _ in range(n)
    ]


class StrategyRegistryV2Tests(unittest.TestCase):
    def test_no_setup_returns_no_votes(self):
        self.assertEqual(evaluate_strategy_registry(flat()), [])

    def test_breakout_retest_detects_long(self):
        candles = flat()
        candles[-2] = {"open": 100.0, "high": 103.0, "low": 99.5, "close": 102.5}
        candles[-1] = {"open": 101.5, "high": 102.8, "low": 101.1, "close": 102.2}
        vote = breakout_retest_vote(candles)
        self.assertIsNotNone(vote)
        self.assertEqual(vote.strategy_id, "breakout_retest")
        self.assertEqual(vote.side, "LONG")
        self.assertGreaterEqual(vote.score, 65)
        self.assertLessEqual(vote.score, 80)
        self.assertAlmostEqual(vote.stop_reference, 101.0)

    def test_breakout_retest_detects_short(self):
        candles = flat()
        candles[-2] = {"open": 100.0, "high": 100.5, "low": 97.0, "close": 97.5}
        candles[-1] = {"open": 98.5, "high": 98.9, "low": 97.2, "close": 97.8}
        vote = breakout_retest_vote(candles)
        self.assertIsNotNone(vote)
        self.assertEqual(vote.side, "SHORT")
        self.assertAlmostEqual(vote.stop_reference, 99.0)

    def test_rejects_weak_breakout(self):
        candles = flat()
        candles[-2] = {"open": 100.0, "high": 103.0, "low": 99.0, "close": 101.2}
        candles[-1] = {"open": 101.0, "high": 102.0, "low": 100.8, "close": 101.5}
        self.assertIsNone(breakout_retest_vote(candles))

    def test_rejects_malformed_ohlc(self):
        candles = flat()
        candles[-1] = {"open": 100.0, "high": 98.0, "low": 99.0, "close": 100.0}
        self.assertIsNone(breakout_retest_vote(candles))
        self.assertIsNone(liquidity_sweep_vote(candles))

    def test_invalid_configuration_raises(self):
        with self.assertRaises(ValueError):
            breakout_retest_vote(flat(), lookback=2)

    def test_registry_keeps_strategy_votes_separate(self):
        candles = flat()
        candles[-2] = {"open": 100.0, "high": 103.0, "low": 99.5, "close": 102.5}
        candles[-1] = {"open": 101.5, "high": 102.8, "low": 101.1, "close": 102.2}
        votes = evaluate_strategy_registry(candles)
        self.assertEqual([vote.strategy_id for vote in votes], ["breakout_retest"])
        self.assertEqual(votes[0].side, "LONG")


if __name__ == "__main__":
    unittest.main()
