import unittest
from unittest.mock import patch

import scanner


class OurbitResponseEnvelopeTests(unittest.TestCase):
    def test_unwrap_nested_result_list(self):
        payload = {"success": True, "data": {"resultList": [{"funding_rate": "0.0007"}]}}
        self.assertEqual(scanner.unwrap(payload), [{"funding_rate": "0.0007"}])

    def test_as_rows_supports_result_list_and_ignores_null_rows(self):
        payload = {"data": {"resultList": [None, {"funding_rate": "0.001"}]}}
        self.assertEqual(scanner.as_rows(payload), [{"funding_rate": "0.001"}])

    def test_optional_market_data_reads_funding_from_result_list(self):
        responses = [
            {},
            [],
            {"data": {"resultList": [{"funding_rate": "0.0008"}]}},
        ]
        with patch.object(scanner, "api_get", side_effect=responses):
            result = scanner.optional_market_data("APE_USDT")
        self.assertAlmostEqual(result["funding_rate"], 0.0008)


class LongCountertrendContinuationTests(unittest.TestCase):
    def test_long_continuation_can_confirm_15m_dow_turn_with_bullish_1h(self):
        self.assertTrue(scanner.long_countertrend_reclaim_confirmation(
            False, False, True,
            "صعودی (HH/HL)", "ترکیبی/درحال‌تغییر",
            "سقف و کف بالاتر", 57.0
        ))

    def test_long_pullback_can_confirm_when_only_4h_is_bullish(self):
        self.assertTrue(scanner.long_countertrend_reclaim_confirmation(
            False, True, False,
            "ترکیبی/درحال‌تغییر", "صعودی (HH/HL)",
            "ساختار ترکیبی", 61.0
        ))

    def test_bearish_15m_structure_still_blocks_long_override(self):
        self.assertFalse(scanner.long_countertrend_reclaim_confirmation(
            True, True, True,
            "صعودی (HH/HL)", "صعودی (HH/HL)",
            "سقف و کف پایین‌تر", 55.0
        ))

    def test_overbought_rsi_still_blocks_long_override(self):
        self.assertFalse(scanner.long_countertrend_reclaim_confirmation(
            True, False, False,
            "صعودی (HH/HL)", "صعودی (HH/HL)",
            "ساختار ترکیبی", 69.0
        ))

    def test_higher_timeframe_bearish_or_neutral_blocks_long_override(self):
        self.assertFalse(scanner.long_countertrend_reclaim_confirmation(
            False, False, True,
            "نزولی (LH/LL)", "ترکیبی/درحال‌تغییر",
            "ساختار ترکیبی", 55.0
        ))

    def test_no_reclaim_or_continuation_trigger_blocks_override(self):
        self.assertFalse(scanner.long_countertrend_reclaim_confirmation(
            False, False, False,
            "صعودی (HH/HL)", "صعودی (HH/HL)",
            "ساختار ترکیبی", 55.0
        ))


if __name__ == "__main__":
    unittest.main()
