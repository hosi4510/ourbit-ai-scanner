import unittest

from v2_paper_monitor import _recover_non_open_active, _reconcile_sent_keys


class MonitorRecoveryTests(unittest.TestCase):
    def test_terminal_active_record_is_archived_when_exit_evidence_exists(self):
        state = {
            "active": [{
                "key": "x", "status": "CLOSED_SL", "entry": 10,
                "entry_candle_time": 100, "last_checked_candle_time": 200,
                "outcome_candle_time": 200, "outcome_close": 9.5,
            }],
            "history": [],
        }
        recovered = _recover_non_open_active(state)
        self.assertEqual(recovered, 1)
        self.assertEqual(state["active"], [])
        self.assertEqual(len(state["history"]), 1)
        self.assertEqual(state["history"][0]["key"], "x")
        self.assertEqual(state["history"][0]["outcome"], "CLOSED_SL")
        self.assertEqual(state["history"][0]["outcome_close"], 9.5)

    def test_closed_record_without_exit_evidence_is_unresolved(self):
        state = {
            "active": [{
                "key": "missing-exit", "status": "CLOSED_SL", "entry": 10,
                "entry_candle_time": 100, "last_checked_candle_time": 200,
            }],
            "history": [],
        }
        _recover_non_open_active(state)
        self.assertEqual(state["active"], [])
        self.assertEqual(state["history"], [])
        self.assertEqual(state["unresolved"][0]["key"], "missing-exit")
        self.assertEqual(
            state["unresolved"][0]["status"],
            "UNRESOLVED_CLOSED_MISSING_EXIT_EVIDENCE",
        )
        self.assertNotIn("outcome_close", state["unresolved"][0])

    def test_unknown_terminal_record_is_preserved_as_unresolved(self):
        state = {
            "active": [{"key": "y", "status": "CANCELLED"}],
            "history": [],
        }
        _recover_non_open_active(state)
        self.assertEqual(state["active"], [])
        self.assertEqual(state["unresolved"][0]["key"], "y")
        self.assertEqual(state["unresolved"][0]["status"], "UNRESOLVED_CANCELLED")

    def test_sent_key_without_record_is_preserved_as_unresolved(self):
        key = "BTC_USDT|Min15|1798751700000|LONG"
        state = {"sent": [key], "active": [], "history": []}
        recovered = _reconcile_sent_keys(state)
        self.assertEqual(recovered, 1)
        self.assertEqual(state["unresolved"][0]["key"], key)
        self.assertEqual(state["unresolved"][0]["symbol"], "BTC_USDT")
        self.assertEqual(state["unresolved"][0]["status"], "UNRESOLVED_MISSING_RECORD")
        self.assertEqual(_reconcile_sent_keys(state), 0)

    def test_open_record_is_untouched(self):
        trade = {"key": "z", "status": "OPEN"}
        state = {"active": [trade], "history": []}
        self.assertEqual(_recover_non_open_active(state), 0)
        self.assertEqual(state["active"], [trade])


if __name__ == "__main__":
    unittest.main()
