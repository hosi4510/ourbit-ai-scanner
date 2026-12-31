import unittest

from execution_v2 import (
    ExecutionConfig,
    OrderIntent,
    PaperExecutionRouter,
    size_order,
    InstrumentRules,
)


class ExecutionV2Tests(unittest.TestCase):
    def setUp(self):
        self.intent = OrderIntent(
            signal_id="sig-001",
            symbol="BTC_USDT",
            side="LONG",
            entry=100.0,
            stop=98.0,
            equity=100.0,
        )

    def test_default_config_is_fail_closed(self):
        self.assertFalse(ExecutionConfig().live_trading_enabled)
        router = PaperExecutionRouter()
        self.assertEqual(router.order_count, 0)

    def test_live_mode_is_rejected_until_adapter_exists(self):
        with self.assertRaisesRegex(RuntimeError, "Live execution is not implemented"):
            PaperExecutionRouter(ExecutionConfig(live_trading_enabled=True))

    def test_position_size_respects_risk_budget(self):
        sized = size_order(self.intent, ExecutionConfig())
        self.assertAlmostEqual(sized.planned_loss, 1.0)
        self.assertLessEqual(sized.margin, 20.0)
        self.assertGreater(sized.quantity, 0)

    def test_margin_cap_reduces_position_when_stop_is_tight(self):
        tight = OrderIntent("sig-tight", "BTC_USDT", "LONG", 100.0, 99.99, 100.0)
        sized = size_order(tight, ExecutionConfig())
        self.assertAlmostEqual(sized.margin, 20.0)
        self.assertLess(sized.planned_loss, 1.0)

    def test_duplicate_signal_is_idempotent(self):
        router = PaperExecutionRouter()
        first = router.submit(self.intent)
        second = router.submit(self.intent)
        self.assertEqual(first, second)
        self.assertEqual(router.order_count, 1)

    def test_invalid_directional_stop_is_rejected(self):
        invalid = OrderIntent("sig-bad", "BTC_USDT", "LONG", 100.0, 101.0, 100.0)
        with self.assertRaises(ValueError):
            size_order(invalid, ExecutionConfig())

    def test_non_usdt_symbol_is_rejected(self):
        invalid = OrderIntent("sig-bad", "BTC_USD", "LONG", 100.0, 98.0, 100.0)
        with self.assertRaises(ValueError):
            size_order(invalid, ExecutionConfig())

    def test_quantity_is_rounded_down_to_exchange_step(self):
        rules = InstrumentRules(quantity_step=0.001, minimum_quantity=0.001)
        sized = size_order(self.intent, ExecutionConfig(), rules)
        self.assertAlmostEqual(sized.quantity, 0.5)
        self.assertLessEqual(sized.planned_loss, 1.0)

    def test_below_minimum_quantity_is_rejected(self):
        tiny = OrderIntent("sig-tiny", "BTC_USDT", "LONG", 100.0, 99.0, 0.01)
        rules = InstrumentRules(quantity_step=0.001, minimum_quantity=0.01)
        with self.assertRaisesRegex(ValueError, "minimum quantity"):
            size_order(tiny, ExecutionConfig(), rules)

    def test_minimum_notional_is_enforced(self):
        rules = InstrumentRules(quantity_step=0.001, minimum_quantity=0.001, minimum_notional=1000)
        with self.assertRaisesRegex(ValueError, "minimum notional"):
            size_order(self.intent, ExecutionConfig(), rules)


if __name__ == "__main__":
    unittest.main()
