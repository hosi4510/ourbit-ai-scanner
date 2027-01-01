import unittest
from learning_v2 import build_learning_profile, learning_summary

class LearningV2Tests(unittest.TestCase):
    def test_small_samples_remain_observation_only(self):
        state={"history":[{"key":"a","side":"SHORT","timeframe":"Min15","outcome":"CLOSED_SL"}],"events":[],"active":[]}
        group=build_learning_profile(state)["groups"]["SHORT|Min15"]
        self.assertEqual(group["closed"],1)
        self.assertFalse(group["mature"])
        self.assertEqual(group["mode"],"OBSERVE_ONLY")

    def test_current_and_legacy_tp1_events_are_supported(self):
        legacy_key="a|Min15|123|LONG"
        state={"history":[
            {"key":legacy_key,"side":"LONG","timeframe":"Min15","outcome":"CLOSED_SL","tp1_hit":True},
            {"key":"b","side":"SHORT","timeframe":"Min15","outcome":"CLOSED_SL"},
        ],"events":[
            {"key":"b","event":"TP1"},
            legacy_key+"|TP1",
        ],"active":[]}
        groups=build_learning_profile(state)["groups"]
        self.assertEqual(groups["LONG|Min15"]["tp1"],1)
        self.assertEqual(groups["SHORT|Min15"]["tp1"],1)

    def test_open_tp1_is_separate_from_closed_outcomes(self):
        state={"history":[],"events":[],"active":[
            {"key":"x","side":"LONG","timeframe":"Min15","status":"OPEN","tp1_hit":True},
            {"key":"y","side":"SHORT","timeframe":"Min15","status":"OPEN","tp1_hit":False},
        ]}
        summary=learning_summary(state)
        self.assertEqual(summary["closed_trades"],0)
        self.assertEqual(summary["open_tp1_hit"],1)
        self.assertEqual(summary["groups"]["LONG|Min15"]["tp1"],0)
        self.assertEqual(summary["groups"]["LONG|Min15"]["open_tp1_hit"],1)

if __name__ == "__main__":
    unittest.main()
