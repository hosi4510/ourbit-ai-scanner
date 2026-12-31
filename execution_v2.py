"""Fail-closed execution boundary for OURBIT V2 research.

No exchange order-placement implementation is present. Sizing is paper-only.
"""
from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal, ROUND_DOWN
from typing import Dict
import json
import os
from pathlib import Path


@dataclass(frozen=True)
class ExecutionConfig:
    live_trading_enabled: bool = False
    risk_fraction: float = 0.01
    max_margin_fraction: float = 0.20
    leverage: float = 10.0

    def validate(self) -> None:
        if not 0 < self.risk_fraction <= 0.02:
            raise ValueError("risk_fraction must be in (0, 0.02]")
        if not 0 < self.max_margin_fraction <= 1:
            raise ValueError("max_margin_fraction must be in (0, 1]")
        if not 1 <= self.leverage <= 100:
            raise ValueError("leverage must be in [1, 100]")


@dataclass(frozen=True)
class OrderIntent:
    signal_id: str
    symbol: str
    side: str
    entry: float
    stop: float
    equity: float

    def validate(self) -> None:
        if not self.signal_id.strip():
            raise ValueError("signal_id is required for idempotency")
        if not self.symbol.endswith("_USDT"):
            raise ValueError("only USDT-M symbols are supported")
        if self.side not in {"LONG", "SHORT"}:
            raise ValueError("side must be LONG or SHORT")
        if min(self.entry, self.stop, self.equity) <= 0:
            raise ValueError("entry, stop and equity must be positive")
        if (self.side == "LONG" and self.stop >= self.entry) or (
            self.side == "SHORT" and self.stop <= self.entry
        ):
            raise ValueError("stop must be on the loss side of entry")


@dataclass(frozen=True)
class InstrumentRules:
    """Exchange metadata snapshot; values must come from verified contract metadata."""
    quantity_step: float
    minimum_quantity: float
    minimum_notional: float = 0.0

    def validate(self) -> None:
        if self.quantity_step <= 0 or self.minimum_quantity < 0 or self.minimum_notional < 0:
            raise ValueError("instrument quantity and notional rules are invalid")


@dataclass(frozen=True)
class SizedOrder:
    quantity: float
    notional: float
    margin: float
    planned_loss: float


def size_order(
    intent: OrderIntent,
    config: ExecutionConfig,
    instrument: InstrumentRules | None = None,
) -> SizedOrder:
    """Size by stop-loss risk, cap margin, then round down to contract quantity step."""
    intent.validate()
    config.validate()
    risk_budget = intent.equity * config.risk_fraction
    stop_distance = abs(intent.entry - intent.stop)
    quantity_by_risk = risk_budget / stop_distance
    max_margin = intent.equity * config.max_margin_fraction
    max_notional = max_margin * config.leverage
    raw_quantity = min(quantity_by_risk, max_notional / intent.entry)

    if instrument is not None:
        instrument.validate()
        step = Decimal(str(instrument.quantity_step))
        raw = Decimal(str(raw_quantity))
        quantity = (raw / step).to_integral_value(rounding=ROUND_DOWN) * step
        quantity = float(quantity)
        if quantity < instrument.minimum_quantity:
            raise ValueError("risk-sized quantity is below exchange minimum quantity")
    else:
        quantity = raw_quantity

    notional = quantity * intent.entry
    if instrument is not None and notional < instrument.minimum_notional:
        raise ValueError("risk-sized notional is below exchange minimum notional")
    margin = notional / config.leverage
    planned_loss = quantity * stop_distance
    if planned_loss > risk_budget + max(1e-10, risk_budget * 1e-10):
        raise ValueError("rounded quantity exceeds the configured risk budget")
    return SizedOrder(quantity, notional, margin, planned_loss)


class PaperExecutionRouter:
    """Idempotent paper-only router. It can never submit a live exchange order."""

    def __init__(self, config: ExecutionConfig | None = None):
        self.config = config or ExecutionConfig()
        self.config.validate()
        if self.config.live_trading_enabled:
            raise RuntimeError(
                "Live execution is not implemented; refusing to start with live_trading_enabled=True"
            )
        self._orders: Dict[str, SizedOrder] = {}
        self._intents: Dict[str, OrderIntent] = {}

    def submit(self, intent: OrderIntent, instrument: InstrumentRules | None = None) -> SizedOrder:
        if intent.signal_id in self._orders:
            if self._intents[intent.signal_id] != intent:
                raise ValueError("duplicate signal_id has mismatched intent")
            return self._orders[intent.signal_id]
        sized = size_order(intent, self.config, instrument)
        self._orders[intent.signal_id] = sized
        self._intents[intent.signal_id] = intent
        return sized

    @property
    def order_count(self) -> int:
        return len(self._orders)


from enum import Enum


class PaperOrderStatus(str, Enum):
    PENDING = "PENDING"
    OPEN = "OPEN"
    CANCELLED = "CANCELLED"
    CLOSED_TP = "CLOSED_TP"
    CLOSED_SL = "CLOSED_SL"
    EXPIRED = "EXPIRED"


@dataclass
class PaperOrder:
    intent: OrderIntent
    sized: SizedOrder
    take_profit: float
    expires_at: int
    status: PaperOrderStatus = PaperOrderStatus.PENDING
    filled_at: int | None = None
    closed_at: int | None = None
    exit_price: float | None = None
    realized_r: float | None = None


class PaperOrderLifecycle:
    """Deterministic OHLC paper lifecycle; never routes orders to an exchange.

    Conservative bar policy: if stop and target are both touched in one bar,
    stop wins. A pending limit fill is not considered until its expiry timestamp.
    """

    def __init__(self, router: PaperExecutionRouter | None = None, state_path: str | Path | None = None):
        self.router = router or PaperExecutionRouter()
        self.state_path = Path(state_path) if state_path is not None else None
        self.orders: Dict[str, PaperOrder] = {}
        if self.state_path is not None and self.state_path.exists():
            self._load_state()

    @staticmethod
    def _order_to_dict(order: PaperOrder) -> dict:
        return {
            "intent": {"signal_id": order.intent.signal_id, "symbol": order.intent.symbol, "side": order.intent.side, "entry": order.intent.entry, "stop": order.intent.stop, "equity": order.intent.equity},
            "sized": {"quantity": order.sized.quantity, "notional": order.sized.notional, "margin": order.sized.margin, "planned_loss": order.sized.planned_loss},
            "take_profit": order.take_profit, "expires_at": order.expires_at, "status": order.status.value,
            "filled_at": order.filled_at, "closed_at": order.closed_at, "exit_price": order.exit_price, "realized_r": order.realized_r,
        }

    def _persist(self) -> None:
        if self.state_path is None:
            return
        self.state_path.parent.mkdir(parents=True, exist_ok=True)
        payload = {"schema": "ourbit-paper-orders-v1", "orders": [self._order_to_dict(o) for o in self.orders.values()]}
        temporary = self.state_path.with_name(self.state_path.name + ".tmp")
        try:
            with temporary.open("w", encoding="utf-8") as handle:
                json.dump(payload, handle, sort_keys=True, separators=(",", ":"), allow_nan=False)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temporary, self.state_path)
        finally:
            if temporary.exists():
                temporary.unlink()

    def _load_state(self) -> None:
        try:
            payload = json.loads(self.state_path.read_text(encoding="utf-8"))
            if payload.get("schema") != "ourbit-paper-orders-v1":
                raise ValueError("unsupported paper state schema")
            loaded: Dict[str, PaperOrder] = {}
            for item in payload["orders"]:
                intent = OrderIntent(**item["intent"])
                intent.validate()
                sized = SizedOrder(**item["sized"])
                if min(sized.quantity, sized.notional, sized.margin, sized.planned_loss) < 0:
                    raise ValueError("negative persisted sizing value")
                order = PaperOrder(intent, sized, float(item["take_profit"]), int(item["expires_at"]), PaperOrderStatus(item["status"]), item.get("filled_at"), item.get("closed_at"), item.get("exit_price"), item.get("realized_r"))
                if order.expires_at <= 0 or order.take_profit <= 0:
                    raise ValueError("invalid persisted order prices or expiry")
                if intent.signal_id in loaded:
                    raise ValueError("duplicate signal_id in persisted paper state")
                if (intent.side == "LONG" and order.take_profit <= intent.entry) or (intent.side == "SHORT" and order.take_profit >= intent.entry):
                    raise ValueError("persisted target is on the wrong side")
                loaded[intent.signal_id] = order
            self.orders = loaded
            for signal_id, order in loaded.items():
                self.router._orders[signal_id] = order.sized
                self.router._intents[signal_id] = order.intent
        except Exception as exc:
            raise RuntimeError(f"Cannot recover paper order state from {self.state_path}; refusing empty-state startup") from exc

    def create_limit(
        self,
        intent: OrderIntent,
        take_profit: float,
        expires_at: int,
        instrument: InstrumentRules | None = None,
    ) -> PaperOrder:
        intent.validate()
        if expires_at <= 0:
            raise ValueError("expires_at must be a positive timestamp")
        if take_profit <= 0:
            raise ValueError("take_profit must be positive")
        if (intent.side == "LONG" and take_profit <= intent.entry) or (
            intent.side == "SHORT" and take_profit >= intent.entry
        ):
            raise ValueError("take_profit must be on the profit side of entry")
        if intent.signal_id in self.orders:
            existing = self.orders[intent.signal_id]
            if existing.intent != intent or existing.take_profit != take_profit or existing.expires_at != expires_at:
                raise ValueError("duplicate signal_id has mismatched order parameters")
            return existing
        sized = self.router.submit(intent, instrument)
        order = PaperOrder(intent, sized, take_profit, expires_at)
        self.orders[intent.signal_id] = order
        self._persist()
        return order

    def process_bar(self, signal_id: str, timestamp: int, low: float, high: float) -> PaperOrder:
        if signal_id not in self.orders:
            raise KeyError("unknown paper order")
        if timestamp <= 0 or low <= 0 or high < low:
            raise ValueError("invalid bar timestamp or price range")
        order = self.orders[signal_id]
        if order.status in {
            PaperOrderStatus.CANCELLED, PaperOrderStatus.EXPIRED,
            PaperOrderStatus.CLOSED_TP, PaperOrderStatus.CLOSED_SL,
        }:
            return order

        intent = order.intent
        if order.status == PaperOrderStatus.PENDING:
            if timestamp > order.expires_at:
                order.status = PaperOrderStatus.EXPIRED
                self._persist()
                return order
            touched = low <= intent.entry <= high
            if not touched:
                if timestamp == order.expires_at:
                    order.status = PaperOrderStatus.EXPIRED
                    self._persist()
                return order
            order.status = PaperOrderStatus.OPEN
            order.filled_at = timestamp

        stop_hit = low <= intent.stop if intent.side == "LONG" else high >= intent.stop
        target_hit = high >= order.take_profit if intent.side == "LONG" else low <= order.take_profit
        if stop_hit:
            order.status = PaperOrderStatus.CLOSED_SL
            order.exit_price = intent.stop
            order.closed_at = timestamp
            order.realized_r = -1.0
        elif target_hit:
            order.status = PaperOrderStatus.CLOSED_TP
            order.exit_price = order.take_profit
            order.closed_at = timestamp
            risk = abs(intent.entry - intent.stop)
            reward = abs(order.take_profit - intent.entry)
            order.realized_r = reward / risk
        self._persist()
        return order

    def cancel(self, signal_id: str) -> PaperOrder:
        if signal_id not in self.orders:
            raise KeyError("unknown paper order")
        order = self.orders[signal_id]
        if order.status == PaperOrderStatus.PENDING:
            order.status = PaperOrderStatus.CANCELLED
            self._persist()
        return order
