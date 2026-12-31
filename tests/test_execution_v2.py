import unittest
import tempfile
from pathlib import Path

from execution_v2 import (
    ExecutionConfig,
    OrderIntent,
    PaperExecutionRouter,
    size_order,
    InstrumentRules,
    PaperOrderLifecycle,
    PaperOrderStatus,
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

    def test_limit_order_fills_then_hits_target(self):
        life = PaperOrderLifecycle()
        order = life.create_limit(self.intent, take_profit=104.0, expires_at=200)
        life.process_bar("sig-001", timestamp=100, low=101.0, high=103.0)
        self.assertEqual(order.status, PaperOrderStatus.PENDING)
        life.process_bar("sig-001", timestamp=110, low=99.5, high=101.0)
        self.assertEqual(order.status, PaperOrderStatus.OPEN)
        life.process_bar("sig-001", timestamp=120, low=102.0, high=104.2)
        self.assertEqual(order.status, PaperOrderStatus.CLOSED_TP)
        self.assertAlmostEqual(order.realized_r, 2.0)

    def test_stop_wins_when_stop_and_target_hit_same_bar(self):
        life = PaperOrderLifecycle()
        order = life.create_limit(self.intent, take_profit=104.0, expires_at=200)
        life.process_bar("sig-001", 110, 97.5, 104.5)
        self.assertEqual(order.status, PaperOrderStatus.CLOSED_SL)
        self.assertEqual(order.realized_r, -1.0)

    def test_unfilled_limit_expires(self):
        life = PaperOrderLifecycle()
        order = life.create_limit(self.intent, take_profit=104.0, expires_at=110)
        life.process_bar("sig-001", 110, 101.0, 103.0)
        self.assertEqual(order.status, PaperOrderStatus.EXPIRED)

    def test_pending_order_can_be_cancelled(self):
        life = PaperOrderLifecycle()
        order = life.create_limit(self.intent, take_profit=104.0, expires_at=200)
        life.cancel("sig-001")
        self.assertEqual(order.status, PaperOrderStatus.CANCELLED)

    def test_short_lifecycle_uses_mirrored_prices(self):
        short = OrderIntent("sig-short", "ETH_USDT", "SHORT", 100.0, 102.0, 100.0)
        life = PaperOrderLifecycle()
        order = life.create_limit(short, take_profit=96.0, expires_at=200)
        life.process_bar("sig-short", 100, 99.0, 100.5)
        self.assertEqual(order.status, PaperOrderStatus.OPEN)
        life.process_bar("sig-short", 110, 95.5, 99.0)
        self.assertEqual(order.status, PaperOrderStatus.CLOSED_TP)
        self.assertAlmostEqual(order.realized_r, 2.0)



    def test_paper_order_state_survives_restart_and_is_idempotent(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "paper-orders.json"
            first = PaperOrderLifecycle(state_path=path)
            created = first.create_limit(self.intent, 104.0, 200)
            first.process_bar("sig-001", 110, 99.5, 101.0)
            self.assertEqual(created.status, PaperOrderStatus.OPEN)
            recovered = PaperOrderLifecycle(state_path=path)
            restored = recovered.orders["sig-001"]
            self.assertEqual(restored.status, PaperOrderStatus.OPEN)
            self.assertEqual(restored.filled_at, 110)
            self.assertEqual(recovered.router.order_count, 1)
            duplicate = recovered.create_limit(self.intent, 104.0, 200)
            self.assertEqual(duplicate.status, PaperOrderStatus.OPEN)
            self.assertEqual(recovered.router.order_count, 1)
            recovered.process_bar("sig-001", 120, 102.0, 104.2)
            restarted_again = PaperOrderLifecycle(state_path=path)
            self.assertEqual(restarted_again.orders["sig-001"].status, PaperOrderStatus.CLOSED_TP)
            self.assertAlmostEqual(restarted_again.orders["sig-001"].realized_r, 2.0)

    def test_duplicate_signal_with_different_parameters_is_rejected(self):
        life = PaperOrderLifecycle()
        life.create_limit(self.intent, 104.0, 200)
        changed = OrderIntent("sig-001", "BTC_USDT", "LONG", 101.0, 98.0, 100.0)
        with self.assertRaisesRegex(ValueError, "mismatched"):
            life.create_limit(changed, 105.0, 201)

    def test_corrupt_persisted_state_fails_closed(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "paper-orders.json"
            path.write_text("{not valid json", encoding="utf-8")
            with self.assertRaisesRegex(RuntimeError, "refusing empty-state startup"):
                PaperOrderLifecycle(state_path=path)

    def test_cancel_state_is_persisted(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "paper-orders.json"
            life = PaperOrderLifecycle(state_path=path)
            life.create_limit(self.intent, 104.0, 200)
            life.cancel("sig-001")
            recovered = PaperOrderLifecycle(state_path=path)
            self.assertEqual(recovered.orders["sig-001"].status, PaperOrderStatus.CANCELLED)


if __name__ == "__main__":
    unittest.main()
