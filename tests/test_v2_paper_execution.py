import tempfile
import unittest
from pathlib import Path

from execution_v2 import (
    ExecutionConfig,
    InstrumentRules,
    OrderIntent,
    PaperExecutionRouter,
    PaperOrderLifecycle,
    PaperOrderStatus,
    size_order,
)


class V2PaperExecutionTests(unittest.TestCase):
    def setUp(self):
        self.intent = OrderIntent(
            signal_id="BTC_USDT|Min15|1700000000000|LONG",
            symbol="BTC_USDT",
            side="LONG",
            entry=100.0,
            stop=99.0,
            equity=100.0,
        )

    def test_default_config_sizes_with_one_percent_risk(self):
        sized = size_order(self.intent, ExecutionConfig())
        self.assertAlmostEqual(sized.planned_loss, 1.0)
        self.assertLessEqual(sized.margin, 20.0)
        self.assertAlmostEqual(sized.quantity, 1.0)

    def test_contract_step_rounds_quantity_down(self):
        sized = size_order(
            self.intent,
            ExecutionConfig(),
            InstrumentRules(quantity_step=0.3, minimum_quantity=0.3),
        )
        self.assertAlmostEqual(sized.quantity, 0.9)
        self.assertLessEqual(sized.planned_loss, 1.0)

    def test_live_mode_is_rejected_until_real_adapter_exists(self):
        with self.assertRaisesRegex(RuntimeError, "not implemented"):
            PaperExecutionRouter(ExecutionConfig(live_trading_enabled=True))

    def test_duplicate_signal_is_idempotent(self):
        router = PaperExecutionRouter()
        first = router.submit(self.intent)
        second = router.submit(self.intent)
        self.assertEqual(first, second)
        self.assertEqual(router.order_count, 1)

    def test_duplicate_signal_with_changed_intent_is_rejected(self):
        router = PaperExecutionRouter()
        router.submit(self.intent)
        changed = OrderIntent(**{**self.intent.__dict__, "entry": 101.0})
        with self.assertRaisesRegex(ValueError, "mismatched"):
            router.submit(changed)

    def test_stop_wins_when_stop_and_target_hit_in_same_bar(self):
        lifecycle = PaperOrderLifecycle()
        order = lifecycle.create_limit(self.intent, take_profit=102.0, expires_at=200)
        result = lifecycle.process_bar(order.intent.signal_id, 150, low=98.5, high=102.5)
        self.assertEqual(result.status, PaperOrderStatus.CLOSED_SL)
        self.assertEqual(result.realized_r, -1.0)

    def test_limit_expires_without_fill(self):
        lifecycle = PaperOrderLifecycle()
        order = lifecycle.create_limit(self.intent, take_profit=102.0, expires_at=200)
        result = lifecycle.process_bar(order.intent.signal_id, 200, low=100.5, high=101.5)
        self.assertEqual(result.status, PaperOrderStatus.EXPIRED)

    def test_paper_state_recovers_open_order(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "orders.json"
            first = PaperOrderLifecycle(state_path=path)
            created = first.create_limit(self.intent, take_profit=102.0, expires_at=200)
            recovered = PaperOrderLifecycle(state_path=path)
            self.assertEqual(recovered.orders[self.intent.signal_id].intent, self.intent)
            self.assertEqual(recovered.orders[self.intent.signal_id].sized, created.sized)


if __name__ == "__main__":
    unittest.main()
