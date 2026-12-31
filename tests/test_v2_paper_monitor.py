import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from v2_paper_forward import save_state
from v2_paper_monitor import _crossed, monitor


class FakeClient:
    def __init__(self, candle):
        self.candle = candle

    def candles(self, symbol, interval, count=30):
        return [self.candle]


class V2PaperMonitorTests(unittest.TestCase):
    def trade(self):
        return {"key":"BTC_USDT|Min15|100|LONG","symbol":"BTC_USDT","timeframe":"Min15",
                "side":"LONG","entry":100.0,"stop":95.0,"target_1":107.5,"target_2":112.5,
                "entry_candle_time":100,"last_checked_candle_time":100,
                "tp1_hit":False,"tp2_hit":False,"status":"OPEN"}

    def state(self, path):
        save_state({"schema":"ourbit-v2-paper-state-1","sent":[],"active":[self.trade()],"events":[]},path)

    def test_long_cross_detection(self):
        self.assertEqual(_crossed("LONG",{"high":113,"low":99},95,107.5,112.5),(False,True,True))

    def test_short_cross_detection(self):
        self.assertEqual(_crossed("SHORT",{"high":101,"low":87},105,92.5,87.5),(False,True,True))

    def test_stop_has_priority_if_same_closed_candle_hits_stop_and_target(self):
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/"state.json"; self.state(path)
            candle={"time":200,"open":100,"high":109,"low":94,"close":101,"volume":1}
            with patch("v2_paper_monitor.send_telegram") as send:
                result=monitor(state_path=path,client=FakeClient(candle),token="x",chat_id="y")
            self.assertEqual(result["sl"],1); self.assertEqual(result["tp1"],0); send.assert_called_once()
            saved=json.loads(path.read_text()); self.assertEqual(saved["active"],[]); self.assertIn("SL",saved["events"][0])

    def test_tp1_and_tp2_alert_once_and_close(self):
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/"state.json"; self.state(path)
            candle={"time":200,"open":100,"high":113,"low":99,"close":112,"volume":1}
            with patch("v2_paper_monitor.send_telegram") as send:
                result=monitor(state_path=path,client=FakeClient(candle),token="x",chat_id="y")
            self.assertEqual(result["tp1"],1); self.assertEqual(result["tp2"],1); self.assertEqual(send.call_count,2)
            saved=json.loads(path.read_text()); self.assertEqual(saved["active"],[]); self.assertEqual(len(saved["events"]),2)

    def test_does_not_recheck_entry_or_same_candle(self):
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/"state.json"; self.state(path)
            candle={"time":100,"open":100,"high":113,"low":94,"close":101,"volume":1}
            with patch("v2_paper_monitor.send_telegram") as send:
                result=monitor(state_path=path,client=FakeClient(candle),token="x",chat_id="y")
            self.assertEqual(result["active_checked"],0); send.assert_not_called()

    def test_dry_run_does_not_send_or_mutate_tracking_state(self):
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/"state.json"; self.state(path)
            before=path.read_text()
            candle={"time":200,"open":100,"high":113,"low":99,"close":112,"volume":1}
            with patch("v2_paper_monitor.send_telegram") as send:
                result=monitor(state_path=path,client=FakeClient(candle),dry_run=True)
            self.assertEqual(result["tp1"],1); self.assertEqual(result["tp2"],1)
            send.assert_not_called()
            self.assertEqual(path.read_text(),before)


if __name__ == "__main__":
    unittest.main()
