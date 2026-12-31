"""Capital- and concurrency-aware portfolio replay for OURBIT V2.

Research only. Consumes the single-trade replay engine and never places orders.
All plans are evaluated against their own symbol candle series, then admitted
chronologically under risk, margin, and concurrency constraints.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Mapping, Sequence

from backtest_v2 import TradePlan, TradeResult, simulate_trade


@dataclass(frozen=True)
class PortfolioPlan:
    symbol: str
    plan: TradePlan


@dataclass(frozen=True)
class PortfolioTrade:
    symbol: str
    result: TradeResult
    risk_usdt: float
    margin_usdt: float
    pnl_usdt: float


@dataclass(frozen=True)
class PortfolioSummary:
    initial_equity_usdt: float
    final_equity_usdt: float
    total_plans: int
    filled_trades: int
    unfilled_orders: int
    capacity_rejections: int
    wins: int
    losses: int
    win_rate: float
    total_pnl_usdt: float
    return_pct: float
    max_drawdown_usdt: float
    max_drawdown_pct: float
    peak_margin_usdt: float


def simulate_portfolio(
    plans: Sequence[PortfolioPlan],
    candles_by_symbol: Mapping[str, Sequence[Mapping[str, float]]],
    *,
    initial_equity_usdt: float = 100.0,
    risk_fraction: float = 0.01,
    leverage: float = 10.0,
    max_margin_fraction: float = 0.20,
    max_concurrent_positions: int | None = None,
    fee_rate: float = 0.0006,
    spread_bps: float = 2.0,
    slippage_bps: float = 2.0,
    max_bars: int = 96,
) -> tuple[list[PortfolioTrade], PortfolioSummary]:
    """Replay trades with fixed fractional risk and a shared margin budget.

    A position reserves estimated initial margin until its exit candle. When
    multiple positions exit on the same candle, all are realized before new
    entries on that candle. Capacity-rejected plans are not silently counted as
    losses. Results are ordered by entry time then original plan order.
    """
    if initial_equity_usdt <= 0 or not 0 < risk_fraction <= 1:
        raise ValueError("Equity must be positive and risk_fraction in (0, 1]")
    if leverage <= 0 or not 0 < max_margin_fraction <= 1:
        raise ValueError("Leverage must be positive and margin fraction in (0, 1]")
    if max_concurrent_positions is not None and max_concurrent_positions < 1:
        raise ValueError("max_concurrent_positions must be positive or None")

    candidates: list[tuple[int, int, int, PortfolioPlan, TradeResult, float]] = []
    unfilled = 0
    for ordinal, item in enumerate(plans):
        if not item.symbol or item.symbol not in candles_by_symbol:
            raise ValueError(f"Missing candle series for symbol: {item.symbol}")
        result = simulate_trade(
            item.plan, candles_by_symbol[item.symbol], fee_rate=fee_rate,
            spread_bps=spread_bps, slippage_bps=slippage_bps, max_bars=max_bars,
        )
        if result.status == "UNFILLED":
            unfilled += 1
            continue
        assert result.entry_index is not None and result.exit_index is not None
        actual_entry = float(result.entry_price)\n        stop_fraction = abs(actual_entry - item.plan.stop) / actual_entry
        if stop_fraction <= 0:
            raise ValueError("Stop distance must be positive")
        entry_time = int(series[result.entry_index]["time"])\n        exit_time = int(series[result.exit_index]["time"])\n        if exit_time < entry_time:\n            raise ValueError("Exit timestamp precedes entry timestamp")\n        candidates.append((entry_time, ordinal, exit_time, item, result, stop_fraction))

    candidates.sort(key=lambda x: (x[0], x[1]))
    equity = initial_equity_usdt
    peak_equity = equity
    max_dd = 0.0
    active: list[PortfolioTrade] = []
    accepted: list[PortfolioTrade] = []
    capacity_rejections = 0
    peak_margin = 0.0
    realized: dict[int, list[PortfolioTrade]] = {}

    for _, item, result, stop_fraction in candidates:
        entry_i = int(result.entry_index)
        # Release positions that have exited before this entry candle.
        still_active = []
        for position in active:
            if int(position.result.exit_index) <= entry_i:
                realized.setdefault(int(position.result.exit_index), []).append(position)
            else:
                still_active.append(position)
        active = still_active
        # Realize all exits up to this entry index in chronological order.
        for exit_i in sorted(k for k in realized if k <= entry_i):
            for position in realized.pop(exit_i):
                equity += position.pnl_usdt
                peak_equity = max(peak_equity, equity)
                max_dd = max(max_dd, peak_equity - equity)

        risk_cash = equity * risk_fraction
        notional = risk_cash / stop_fraction
        margin = notional / leverage
        margin_used = sum(p.margin_usdt for p, _ in active)
        margin_limit = equity * max_margin_fraction
        if ((max_concurrent_positions is not None and len(active) >= max_concurrent_positions)
                or margin_used + margin > margin_limit):
            capacity_rejections += 1
            continue

        pnl = float(result.net_r or 0.0) * risk_cash
        trade = PortfolioTrade(item.symbol, result, risk_cash, margin, pnl)
        accepted.append(trade)
        active.append((trade, exit_time))
        peak_margin = max(peak_margin, margin_used + margin)

    # Close remaining positions at their modeled exit indices.
    for position in sorted(active, key=lambda p: int(p.result.exit_index)):
        equity += position.pnl_usdt
        peak_equity = max(peak_equity, equity)
        max_dd = max(max_dd, peak_equity - equity)

    wins = sum(p.pnl_usdt > 0 for p in accepted)
    losses = sum(p.pnl_usdt < 0 for p in accepted)
    final_equity = equity
    summary = PortfolioSummary(
        initial_equity_usdt=initial_equity_usdt,
        final_equity_usdt=final_equity,
        total_plans=len(plans),
        filled_trades=len(accepted),
        unfilled_orders=unfilled,
        capacity_rejections=capacity_rejections,
        wins=wins,
        losses=losses,
        win_rate=wins / len(accepted) if accepted else 0.0,
        total_pnl_usdt=final_equity - initial_equity_usdt,
        return_pct=(final_equity / initial_equity_usdt - 1.0) * 100.0,
        max_drawdown_usdt=max_dd,
        max_drawdown_pct=(max_dd / peak_equity * 100.0) if peak_equity else 0.0,
        peak_margin_usdt=peak_margin,
    )
    return accepted, summary
