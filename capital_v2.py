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


@dataclass(frozen=True)
class BootstrapSummary:
    trials: int
    trades_per_trial: int
    median_final_equity_usdt: float
    p05_final_equity_usdt: float
    p95_final_equity_usdt: float
    median_max_drawdown_pct: float
    p95_max_drawdown_pct: float
    ruin_probability: float


def _percentile(values: list[float], percentile: float) -> float:
    ordered = sorted(values)
    if not ordered:
        return 0.0
    position = (len(ordered) - 1) * percentile
    lower = int(position)
    upper = min(lower + 1, len(ordered) - 1)
    weight = position - lower
    return ordered[lower] * (1.0 - weight) + ordered[upper] * weight


def bootstrap_equity_paths(
    net_r_results: list[float] | tuple[float, ...],
    *,
    initial_equity_usdt: float = 100.0,
    risk_fraction: float = 0.01,
    trials: int = 2000,
    trades_per_trial: int | None = None,
    seed: int = 20261231,
    ruin_equity_usdt: float = 1.0,
) -> BootstrapSummary:
    """Bootstrap completed net-R outcomes with fixed-fraction compounding.

    This is a sensitivity tool, not a forecast. It assumes the supplied R
    outcomes are representative and independently resampleable. Regime changes,
    serial dependence, selection bias and future execution differences remain.
    """
    import random

    if not net_r_results or any(not isinstance(x, (int, float)) or x != x
                                or x in (float("inf"), float("-inf"))
                                for x in net_r_results):
        raise ValueError("finite net-R observations are required")
    if initial_equity_usdt <= 0 or not 0 < risk_fraction <= 1:
        raise ValueError("invalid equity or risk fraction")
    if trials < 1 or (trades_per_trial is not None and trades_per_trial < 1):
        raise ValueError("trials and trades_per_trial must be positive")
    if ruin_equity_usdt < 0:
        raise ValueError("ruin threshold cannot be negative")

    count = trades_per_trial or len(net_r_results)
    rng = random.Random(seed)
    finals: list[float] = []
    drawdowns: list[float] = []
    ruined = 0
    for _ in range(trials):
        equity = peak = initial_equity_usdt
        max_dd = 0.0
        for _ in range(count):
            r_value = rng.choice(net_r_results)
            equity = max(0.0, equity * (1.0 + risk_fraction * r_value))
            peak = max(peak, equity)
            if peak > 0:
                max_dd = max(max_dd, (peak - equity) / peak * 100.0)
            if equity <= ruin_equity_usdt:
                ruined += 1
                break
        finals.append(equity)
        drawdowns.append(max_dd)

    return BootstrapSummary(
        trials=trials,
        trades_per_trial=count,
        median_final_equity_usdt=_percentile(finals, 0.50),
        p05_final_equity_usdt=_percentile(finals, 0.05),
        p95_final_equity_usdt=_percentile(finals, 0.95),
        median_max_drawdown_pct=_percentile(drawdowns, 0.50),
        p95_max_drawdown_pct=_percentile(drawdowns, 0.95),
        ruin_probability=ruined / trials,
    )
