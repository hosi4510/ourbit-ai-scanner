"""Fail-closed execution boundary for OURBIT V2 research.

This module deliberately contains no exchange order-placement implementation.
It provides deterministic risk sizing and an idempotent paper execution ledger.
Live execution must be implemented against verified OURBIT API documentation
and separately reviewed before this boundary can be extended.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Dict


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
class SizedOrder:
    quantity: float
    notional: float
    margin: float
    planned_loss: float


def size_order(intent: OrderIntent, config: ExecutionConfig) -> SizedOrder:
    """Size by stop-loss risk, then cap notional by the margin budget."""
    intent.validate()
    config.validate()
    risk_budget = intent.equity * config.risk_fraction
    stop_distance = abs(intent.entry - intent.stop)
    quantity_by_risk = risk_budget / stop_distance
    max_margin = intent.equity * config.max_margin_fraction
    max_notional = max_margin * config.leverage
    quantity_by_margin = max_notional / intent.entry
    quantity = min(quantity_by_risk, quantity_by_margin)
    notional = quantity * intent.entry
    margin = notional / config.leverage
    planned_loss = quantity * stop_distance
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

    def submit(self, intent: OrderIntent) -> SizedOrder:
        if intent.signal_id in self._orders:
            return self._orders[intent.signal_id]
        sized = size_order(intent, self.config)
        self._orders[intent.signal_id] = sized
        return sized

    @property
    def order_count(self) -> int:
        return len(self._orders)
