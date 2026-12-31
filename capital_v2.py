"""Non-martingale capital guardrails for OURBIT V2 research.

The module quantifies recovery requirements without increasing risk after losses.
It does not promise that a single winning trade can recover an arbitrary loss
streak. Position risk remains a fixed fraction of current equity.
"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class CapitalSnapshot:
    equity_usdt: float
    peak_equity_usdt: float
    drawdown_usdt: float
    drawdown_pct: float
    next_risk_usdt: float
    recovery_r_required: float | None


@dataclass
class CapitalGuard:
    initial_equity_usdt: float = 100.0
    risk_fraction: float = 0.01
    max_risk_fraction: float = 0.01

    def __post_init__(self) -> None:
        if self.initial_equity_usdt <= 0:
            raise ValueError("initial equity must be positive")
        if not 0 < self.risk_fraction <= 1:
            raise ValueError("risk_fraction must be in (0, 1]")
        if not 0 < self.max_risk_fraction <= 1:
            raise ValueError("max_risk_fraction must be in (0, 1]")
        if self.risk_fraction > self.max_risk_fraction:
            raise ValueError("base risk cannot exceed the hard risk cap")
        self.equity_usdt = float(self.initial_equity_usdt)
        self.peak_equity_usdt = float(self.initial_equity_usdt)

    @property
    def drawdown_usdt(self) -> float:
        return max(0.0, self.peak_equity_usdt - self.equity_usdt)

    @property
    def next_risk_usdt(self) -> float:
        # No martingale: losses never increase the next trade's risk fraction.
        fraction = min(self.risk_fraction, self.max_risk_fraction)
        return self.equity_usdt * fraction

    @property
    def recovery_r_required(self) -> float | None:
        risk = self.next_risk_usdt
        if self.drawdown_usdt <= 0:
            return 0.0
        if risk <= 0:
            return None
        return self.drawdown_usdt / risk

    def record_pnl(self, pnl_usdt: float) -> CapitalSnapshot:
        if not isinstance(pnl_usdt, (int, float)) or pnl_usdt != pnl_usdt:
            raise ValueError("pnl must be a finite number")
        if pnl_usdt in (float("inf"), float("-inf")):
            raise ValueError("pnl must be a finite number")
        self.equity_usdt += float(pnl_usdt)
        if self.equity_usdt <= 0:
            self.equity_usdt = 0.0
        self.peak_equity_usdt = max(self.peak_equity_usdt, self.equity_usdt)
        return self.snapshot()

    def snapshot(self) -> CapitalSnapshot:
        dd = self.drawdown_usdt
        pct = dd / self.peak_equity_usdt * 100.0 if self.peak_equity_usdt else 0.0
        risk = self.next_risk_usdt
        required = (dd / risk) if risk > 0 else (None if dd > 0 else 0.0)
        return CapitalSnapshot(
            equity_usdt=self.equity_usdt,
            peak_equity_usdt=self.peak_equity_usdt,
            drawdown_usdt=dd,
            drawdown_pct=pct,
            next_risk_usdt=risk,
            recovery_r_required=required,
        )


def required_net_r_to_recover(losses_usdt: float, risk_usdt: float) -> float:
    """Net R a future winner must earn to recover the specified cash loss."""
    if losses_usdt < 0 or risk_usdt <= 0:
        raise ValueError("losses must be non-negative and risk must be positive")
    return losses_usdt / risk_usdt
