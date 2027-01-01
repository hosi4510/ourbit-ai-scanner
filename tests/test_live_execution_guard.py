import unittest
from decimal import Decimal as D

from live_execution_guard import (
    LIVE_CONFIRMATION,
    LiveExecutionBlocked,
    LiveRiskConfig,
    build_order_plan,
    require_live_execution_enabled,
    submit_live_order,
)


class LiveExecutionGuardTests(unittest.TestCase):
    def setUp(self):
        self.cfg = LiveRiskConfig(
            account_equity_usdt=D("30"),
            risk_percent=D("1.0"),
            min_leverage=D("10"),
            max_margin_fraction=D("0.20"),
        )

    def test_30_usdt_baseline_risk_budget(self):
        plan = build_order_plan(
            {"symbol": "BTC_USDT", "side": "LONG", "entry": "100", "stop": "98"},
            config=self.cfg,
            leverage=10,
        )
        self.assertEqual(plan.planned_loss_usdt, D("0.30"))
        self.assertEqual(plan.notional_usdt, D("15"))
        self.assertEqual(plan.margin_usdt, D("1.5"))

    def test_margin_cap_reduces_size_without_exceeding_risk(self):
        plan = build_order_plan(
            {"symbol": "BTC_USDT", "side": "SHORT", "entry": "100", "stop": "110"},
            config=self.cfg,
            leverage=10,
        )
        self.assertEqual(plan.margin_usdt, D("6.00"))
        self.assertLessEqual(plan.planned_loss_usdt, D("0.30"))

    def test_invalid_direction_stop_is_rejected(self):
        with self.assertRaises(ValueError):
            build_order_plan(
                {"symbol": "BTC_USDT", "side": "LONG", "entry": "100", "stop": "101"},
                config=self.cfg,
            )

    def test_non_usdt_contract_is_rejected(self):
        with self.assertRaises(ValueError):
            build_order_plan(
                {"symbol": "BTC_USD", "side": "LONG", "entry": "100", "stop": "98"},
                config=self.cfg,
            )

    def test_too_small_safe_size_is_rejected(self):
        with self.assertRaises(LiveExecutionBlocked):
            build_order_plan(
                {"symbol": "BTC_USDT", "side": "LONG", "entry": "100", "stop": "99.99"},
                config=self.cfg,
                min_notional_usdt=100,
            )

    def test_live_gate_defaults_closed(self):
        with self.assertRaises(LiveExecutionBlocked):
            require_live_execution_enabled(self.cfg)

    def test_even_explicit_opt_in_cannot_bypass_missing_futures_adapter(self):
        cfg = LiveRiskConfig(
            account_equity_usdt=D("30"),
            risk_percent=D("1"),
            min_leverage=D("10"),
            max_margin_fraction=D("0.20"),
            enabled=True,
            confirmation=LIVE_CONFIRMATION,
        )
        with self.assertRaisesRegex(LiveExecutionBlocked, "adapter"):
            require_live_execution_enabled(cfg)

    def test_order_submission_is_unavailable(self):
        with self.assertRaises(LiveExecutionBlocked):
            submit_live_order({"symbol": "BTC_USDT"})


if __name__ == "__main__":
    unittest.main()
