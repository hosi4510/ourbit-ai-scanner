import json
import tempfile
import unittest
from pathlib import Path

from v2_paper_forward import load_state, save_state, signal_age_ms, signal_key


class V2PaperForwardTests(unittest.TestCase):
    def test_signal_key_is_stable_and_time_scoped(self):
        self.assertEqual(
            signal_key("BTC_USDT", "Min15", 123456, "LONG"),
            "BTC_USDT|Min15|123456|LONG",
        )
        self.assertNotEqual(
            signal_key("BTC_USDT", "Min15", 123456, "LONG"),
            signal_key("BTC_USDT", "Min15", 123457, "LONG"),
        )

    def test_signal_age_uses_candle_close_time(self):
        # A Min15 candle opened at 12:00 and closed at 12:15.
        self.assertEqual(signal_age_ms(12 * 60 * 60_000, "Min15", 12 * 60 * 60_000 + 15 * 60_000 + 90_000), 90_000)

    def test_signal_age_never_negative_for_current_or_future_close(self):
        self.assertEqual(signal_age_ms(1_000_000, "Min60", 1_000_000), 0)

    def test_state_round_trip_adds_monitoring_collections(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "paper_state_v2.json"
            state = {"schema": "ourbit-v2-paper-state-1", "sent": ["BTC_USDT|Min15|1|LONG"]}
            save_state(state, path)
            loaded = load_state(path)
            self.assertEqual(loaded["sent"], state["sent"])
            self.assertEqual(loaded["active"], [])
            self.assertEqual(loaded["events"], [])

    def test_malformed_state_fails_closed(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "paper_state_v2.json"
            path.write_text(json.dumps({"schema": "wrong", "sent": []}), encoding="utf-8")
            with self.assertRaises(ValueError):
                load_state(path)


if __name__ == "__main__":
    unittest.main()
