"""Fail-closed live-trading risk planner for OURBIT V2.

This module only validates and sizes a proposed futures order. It deliberately
contains no exchange transport or order-submission implementation. Live order
placement remains blocked until OURBIT publishes/verifies the required private
USDT-M futures endpoints and a separately reviewed adapter is added.
"""
from __future__ import annotations

import os
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from typing import Mapping


D = Decimal
LIVE_CONFIRMATION = "ENABLE_LIVE_ORDERS"


class LiveExecutionBlocked(RuntimeError):
    """Raised whenever a live order cannot be proven safe and supported."""


@dataclass(frozen=True)
class LiveRiskConfig:
    account_equity_usdt: Decimal = D("30")
    risk_percent: Decimal = D("1.0")
    min_leverage: Decimal = D("10")
    max_margin_fraction: Decimal = D("0.20")
    enabled: bool = False
    confirmation: str = ""

    @classmethod
    def from_env(cls, env: Mapping[str, str] | None = None) -> "LiveRiskConfig":
        values = os.environ if env is None else env
        try:
            equity = D(values.get("LIVE_ACCOUNT_EQUITY_USDT", "30"))
            risk = D(values.get("LIVE_RISK_PERCENT", "1.0"))
            leverage = D(values.get("LIVE_MIN_LEVERAGE", "10"))
            margin_fraction = D(values.get("LIVE_MAX_MARGIN_FRACTION", "0.20"))
        except (InvalidOperation, TypeError) as exc:
            raise ValueError("Invalid LIVE risk configuration") from exc
        return cls(
            account_equity_usdt=equity,
            risk_percent=risk,
            min_leverage=leverage,
            max_margin_fraction=margin_fraction,
            enabled=values.get("LIVE_TRADING_ENABLED", "false").lower() == "true",
            confirmation=values.get("LIVE_TRADING_CONFIRMATION", ""),
        )

    def validate(self) -> None:
        if self.account_equity_usdt <= 0:
            raise ValueError("Account equity must be positive")
        if not (D("0") < self.risk_percent <= D("1")):
            raise ValueError("Risk percent must be > 0 and <= 1")
        if self.min_leverage < 1:
            raise ValueError("Minimum leverage must be >= 1")
        if not (D("0") < self.max_margin_fraction <= D("1")):
            raise ValueError("Maximum margin fraction must be in (0, 1]")


@dataclass(frozen=True)
class OrderPlan:
    symbol: str
    side: str
    entry: Decimal
    stop: Decimal
    quantity: Decimal
    notional_usdt: Decimal
    margin_usdt: Decimal
    planned_loss_usdt: Decimal
    leverage: Decimal
    account_equity_usdt: Decimal


def build_order_plan(
    signal: Mapping[str, object],
    *,
    config: LiveRiskConfig | None = None,
    leverage: Decimal | str | int = D("10"),
    min_notional_usdt: Decimal | str | int = D("0"),
) -> OrderPlan:
    """Calculate a position size from stop distance and a 30 USDT default base.

    Margin is not the same as risk. The planned loss is capped by the smaller
    of the configured risk budget and the per-position margin ceiling.
    """
    cfg = config or LiveRiskConfig.from_env({})
    cfg.validate()
    try:
        symbol = str(signal["symbol"])
        side = str(signal["side"]).upper()
        entry = D(str(signal["entry"]))
        stop = D(str(signal["stop"]))
        lev = D(str(leverage))
        min_notional = D(str(min_notional_usdt))
    except (KeyError, InvalidOperation, TypeError) as exc:
        raise ValueError("Signal is missing valid symbol/side/entry/stop values") from exc

    if not symbol.endswith("_USDT"):
        raise ValueError("Only USDT-M perpetual symbols are supported")
    if side not in {"LONG", "SHORT"}:
        raise ValueError("Side must be LONG or SHORT")
    if entry <= 0 or stop <= 0 or lev < cfg.min_leverage or min_notional < 0:
        raise ValueError("Invalid entry, stop, leverage, or minimum notional")
    if (side == "LONG" and stop >= entry) or (side == "SHORT" and stop <= entry):
        raise ValueError("Stop must be below entry for LONG and above entry for SHORT")

    stop_fraction = abs(entry - stop) / entry
    if stop_fraction <= 0:
        raise ValueError("Stop distance must be positive")

    risk_budget = cfg.account_equity_usdt * cfg.risk_percent / D("100")
    margin_cap = cfg.account_equity_usdt * cfg.max_margin_fraction
    risk_limited_notional = risk_budget / stop_fraction
    margin_limited_notional = margin_cap * lev
    notional = min(risk_limited_notional, margin_limited_notional)
    margin = notional / lev
    quantity = notional / entry
    planned_loss = notional * stop_fraction

    if notional < min_notional:
        raise LiveExecutionBlocked(
            f"Minimum order notional {min_notional} USDT exceeds safe size {notional} USDT"
        )

    return OrderPlan(
        symbol=symbol,
        side=side,
        entry=entry,
        stop=stop,
        quantity=quantity,
        notional_usdt=notional,
        margin_usdt=margin,
        planned_loss_usdt=planned_loss,
        leverage=lev,
        account_equity_usdt=cfg.account_equity_usdt,
    )


def require_live_execution_enabled(config: LiveRiskConfig | None = None) -> None:
    """Fail closed unless both explicit opt-ins are present."""
    cfg = config or LiveRiskConfig.from_env()
    if not cfg.enabled or cfg.confirmation != LIVE_CONFIRMATION:
        raise LiveExecutionBlocked(
            "Live execution is disabled. Both LIVE_TRADING_ENABLED=true and "
            "LIVE_TRADING_CONFIRMATION=ENABLE_LIVE_ORDERS are required."
        )
    raise LiveExecutionBlocked(
        "No verified OURBIT USDT-M futures private-order adapter is installed; "
        "no live order can be submitted."
    )


def submit_live_order(*_args: object, **_kwargs: object) -> None:
    """Intentionally unavailable until the futures API adapter is verified."""
    raise LiveExecutionBlocked(
        "Live order submission is not implemented. PAPER alerts remain unaffected."
    )
