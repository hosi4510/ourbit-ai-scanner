import unittest

from paper_audit_v2 import audit_state


class PaperAuditTests(unittest.TestCase):
    def test_integrity_and_partial_exit_model(self):
        state = {
            "sent": ["a", "b", "c", "d"],
            "active": [{"key": "d", "status": "OPEN", "tp1_hit": True}],
            "history": [
                {"key": "a", "status": "CLOSED_TP2", "tp1_hit": True},
                {"key": "b", "status": "CLOSED_SL", "tp1_hit": False},
                {"key": "c", "status": "CLOSED_SL", "tp1_hit": True},
            ],
            "events": [
                {"key": "a", "event": "TP1"}, {"key": "a", "event": "TP2"},
                {"key": "b", "event": "SL"}, {"key": "c", "event": "TP1"},
                {"key": "c", "event": "SL"}, {"key": "d", "event": "TP1"},
            ],
        }
        report = audit_state(state)
        self.assertEqual(report["sent_without_record"], [])
        model = report["partial_exit_model"]
        self.assertAlmostEqual(model["gross_total_r"], 2.0 - 1.0 + 0.75)
        self.assertEqual(model["modeled_closed_trades"], 3)

    def test_detects_missing_and_duplicate_records(self):
        state = {
            "sent": ["a", "b", "b"],
            "active": [{"key": "a"}, {"key": "a"}],
            "history": [],
            "events": [],
        }
        report = audit_state(state)
        self.assertEqual(report["duplicate_sent_keys"], 1)
        self.assertEqual(report["duplicate_record_keys"], ["a"])
        self.assertEqual(report["sent_without_record"], ["b"])

    def test_rejects_invalid_partial_fraction(self):
        with self.assertRaises(ValueError):
            audit_state({}, partial_fraction=1.0)


if __name__ == "__main__":
    unittest.main()
