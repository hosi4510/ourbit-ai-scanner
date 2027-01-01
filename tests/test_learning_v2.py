import unittest
from learning_v2 import build_learning_profile

class LearningV2Tests(unittest.TestCase):
    def test_small_samples_remain_observation_only(self):
        state={"history":[{"key":"a","side":"SHORT","timeframe":"Min15","outcome":"CLOSED_SL"}],"events":[],"active":[]}
        group=build_learning_profile(state)["groups"]["SHORT|Min15"]
        self.assertEqual(group["closed"],1)
        self.assertFalse(group["mature"])
        self.assertEqual(group["mode"],"OBSERVE_ONLY")

    def test_tp1_events_are_counted_for_closed_trades(self):
        state={"history":[{"key":"a","side":"SHORT","timeframe":"Min15","outcome":"CLOSED_SL"}],"events":[{"key":"a","event":"TP1"}],"active":[]}
        group=build_learning_profile(state)["groups"]["SHORT|Min15"]
        self.assertEqual(group["tp1"],1)
        self.assertEqual(group["tp1_rate"],1.0)

if __name__ == "__main__":
    unittest.main()
