import unittest
from unittest.mock import Mock

from research_v2_data import OurbitPublicClient, normalize_candle


class DataAdapterTests(unittest.TestCase):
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
        client.get = Mock(return_value=[
            [1700000900000, 10, 12, 9, 11, 5],
            [1700000000000, 10, 11, 9, 10, 4],
            [1700001800000, 11, 13, 10, 12, 6],
        ])
        # 15m step; now places the third candle in the future/open interval.
        candles = client.candles("ABC_USDT", "Min15", count=20, now_ms=1700002000000)
        self.assertEqual([c["time"] for c in candles], [1700000000000, 1700000900000])

    def test_symbols_filters_non_usdt_contracts(self):
        client = OurbitPublicClient(session=Mock())
        client.get = Mock(side_effect=[
            [{"symbol": "BTC_USDT", "quoteCoin": "USDT", "settleCoin": "USDT", "state": 0},
             {"symbol": "ABC_USD", "quoteCoin": "USD", "settleCoin": "USD", "state": 0}],
            [{"symbol": "BTC_USDT", "last": "50000", "amount": "1000"},
             {"symbol": "ABC_USD", "last": "3", "amount": "9999"}],
        ])
        self.assertEqual(client.symbols(limit=10), ["BTC_USDT"])


if __name__ == "__main__":
    unittest.main()
