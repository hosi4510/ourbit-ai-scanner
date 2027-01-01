import unittest
from unittest.mock import Mock

from research_v2_data import OurbitPublicClient, normalize_candle


class DataAdapterTests(unittest.TestCase):
    def test_min1_interval_is_configured(self):
        from research_v2_data import INTERVALS
        self.assertEqual(INTERVALS["Min1"], 60_000)
    def test_normalizes_list_candle(self):
        row = [1700000000000, "10", "12", "9", "11", "50"]
        candle = normalize_candle(row)
        self.assertEqual(candle["open"], 10.0)
        self.assertEqual(candle["volume"], 50.0)

    def test_rejects_invalid_ohlc_geometry(self):
        with self.assertRaises(ValueError):
            normalize_candle([1700000000000, 10, 8, 9, 11, 3])

    def test_rejects_non_finite_values(self):
        with self.assertRaises(ValueError):
            normalize_candle([1700000000000, 10, float("nan"), 9, 11, 3])

    def test_candles_drop_open_bar_and_sort(self):
        client = OurbitPublicClient(session=Mock())
        base = 1700000000000
        closed = [
            [base + i * 900000, 10, 12, 9, 11, 5]
            for i in reversed(range(30))
        ]
        now = base + 30 * 900000 + 300000
        open_bar = [base + 30 * 900000, 11, 13, 10, 12, 6]
        client.get = Mock(return_value=closed + [open_bar])
        candles = client.candles("ABC_USDT", "Min15", count=20, now_ms=now)
        self.assertEqual(len(candles), 20)
        times = [c["time"] for c in candles]
        self.assertEqual(times, sorted(times))
        self.assertNotIn(open_bar[0], times)

    def test_symbols_filters_non_usdt_contracts(self):
        client = OurbitPublicClient(session=Mock())
        client.get = Mock(side_effect=[
            [{"symbol": "BTC_USDT", "quoteCoin": "USDT", "settleCoin": "USDT", "state": 0},
             {"symbol": "ABC_USD", "quoteCoin": "USD", "settleCoin": "USD", "state": 0}],
            [{"symbol": "BTC_USDT", "last": "50000", "amount": "1000"},
             {"symbol": "ABC_USD", "last": "3", "amount": "9999"}],
        ])
        self.assertEqual(client.symbols(limit=10), ["BTC_USDT"])

    def test_symbol_audit_explains_universe_filtering(self):
        client = OurbitPublicClient(session=Mock())
        client.get = Mock(side_effect=[
            [
                {"symbol": "BTC_USDT", "quoteCoin": "USDT", "settleCoin": "USDT", "state": 0},
                {"symbol": "XAU_USDT", "quoteCoin": "USD", "settleCoin": "USDT", "state": 0},
                {"symbol": "OLD_USDT", "quoteCoin": "USDT", "settleCoin": "USDT", "state": 1},
                {"symbol": "HIDE_USDT", "quoteCoin": "USDT", "settleCoin": "USDT", "state": 0, "isHidden": True},
            ],
            [{"symbol": "BTC_USDT", "last": "50000", "amount": "1000"}],
        ])
        selected, audit = client.symbol_audit(limit=10)
        self.assertEqual(selected, ["BTC_USDT"])
        self.assertEqual(audit["contract_rows_received"], 4)
        self.assertEqual(audit["eligible_contracts"], 1)
        self.assertEqual(audit["excluded_not_usdt_margined"], 1)
        self.assertEqual(audit["excluded_inactive"], 1)
        self.assertEqual(audit["excluded_hidden"], 1)
        self.assertEqual(audit["selected_symbols"], 1)


if __name__ == "__main__":
    unittest.main()
