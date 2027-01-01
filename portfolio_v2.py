"""Capital- and concurrency-aware portfolio replay for OURBIT V2.

Research only. Consumes the single-trade replay engine and never places orders.
Cross-symbol concurrency is aligned by candle timestamps, not local row indexes.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Mapping, Sequence

from backtest_v2 import TradePlan, TradeResult, simulate_trade
from capital_v2 import CapitalGuard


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
    margin_rejections: int
    concurrency_rejections: int
    wins: int
    losses: int
    win_rate: float
    total_pnl_usdt: float
    return_pct: float
    max_drawdown_usdt: float
    max_drawdown_pct: float
    peak_margin_usdt: float
    recovery_r_required: float | None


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
    """Replay trades under fractional-risk, margin and concurrency limits.

    Candle timestamps must be present because each symbol can have missing bars;
    comparing local row indexes across symbols would produce false overlaps.
    Exits are released only when their candle timestamp is strictly earlier than a new entry timestamp; same-candle ordering is treated as overlapping.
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
        series = candles_by_symbol[item.symbol]
        if any("time" not in candle for candle in series):
            raise ValueError(f"Timestamped candles required for portfolio replay: {item.symbol}")
        result = simulate_trade(
            item.plan, series, fee_rate=fee_rate, spread_bps=spread_bps,
            slippage_bps=slippage_bps, max_bars=max_bars,
        )
        if result.status == "UNFILLED":
            unfilled += 1
            continue
        assert result.entry_index is not None and result.exit_index is not None
        assert result.entry_price is not None
        actual_entry = float(result.entry_price)
        stop_fraction = abs(actual_entry - item.plan.stop) / actual_entry
        if stop_fraction <= 0:
            raise ValueError("Stop distance must be positive")
        entry_time = int(series[result.entry_index]["time"])
        exit_time = int(series[result.exit_index]["time"])
        if exit_time < entry_time:
            raise ValueError("Exit timestamp precedes entry timestamp")
        candidates.append((entry_time, ordinal, exit_time, item, result, stop_fraction))

    candidates.sort(key=lambda x: (x[0], x[1]))
    capital = CapitalGuard(
        initial_equity_usdt=initial_equity_usdt,
        risk_fraction=risk_fraction,
        max_risk_fraction=risk_fraction,
    )
    equity = initial_equity_usdt
    peak_equity = equity
    max_dd = 0.0
    active: list[tuple[PortfolioTrade, int]] = []
    accepted: list[PortfolioTrade] = []
    capacity_rejections = 0
    margin_rejections = 0
    concurrency_rejections = 0
    peak_margin = 0.0
    realized: dict[int, list[PortfolioTrade]] = {}

    for entry_time, _, exit_time, item, result, stop_fraction in candidates:
        still_active: list[tuple[PortfolioTrade, int]] = []
        for position, position_exit_time in active:
            if position_exit_time < entry_time:
                realized.setdefault(position_exit_time, []).append(position)
            else:
                still_active.append((position, position_exit_time))
        active = still_active

        for exit_time_key in sorted(k for k in realized if k < entry_time):
            for position in realized.pop(exit_time_key):
                capital.record_pnl(position.pnl_usdt)
                equity = capital.equity_usdt
                peak_equity = max(peak_equity, equity)
                max_dd = max(max_dd, peak_equity - equity)

        risk_cash = capital.next_risk_usdt
        notional = risk_cash / stop_fraction
        margin = notional / leverage
        margin_used = sum(position.margin_usdt for position, _ in active)
        margin_limit = equity * max_margin_fraction
        concurrency_full = (
            max_concurrent_positions is not None
            and len(active) >= max_concurrent_positions
        )
        if concurrency_full:
            capacity_rejections += 1
            concurrency_rejections += 1
            continue
        if margin_used + margin > margin_limit:
            capacity_rejections += 1
            margin_rejections += 1
            continue

        actual_entry = float(result.entry_price)
        planned_risk_per_unit = abs(item.plan.entry - item.plan.stop)
        actual_risk_per_unit = abs(float(result.entry_price) - item.plan.stop)
        pnl = (float(result.net_r or 0.0) * planned_risk_per_unit
               * risk_cash / actual_risk_per_unit)
        trade = PortfolioTrade(item.symbol, result, risk_cash, margin, pnl)
        accepted.append(trade)
        active.append((trade, exit_time))
        peak_margin = max(peak_margin, margin_used + margin)

    for position, _ in sorted(active, key=lambda item: item[1]):
        capital.record_pnl(position.pnl_usdt)
        equity = capital.equity_usdt
        peak_equity = max(peak_equity, equity)
        max_dd = max(max_dd, peak_equity - equity)

    wins = sum(position.pnl_usdt > 0 for position in accepted)
    losses = sum(position.pnl_usdt < 0 for position in accepted)
    summary = PortfolioSummary(
        initial_equity_usdt=initial_equity_usdt,
        final_equity_usdt=equity,
        total_plans=len(plans),
        filled_trades=len(accepted),
        unfilled_orders=unfilled,
        capacity_rejections=capacity_rejections,
        margin_rejections=margin_rejections,
        concurrency_rejections=concurrency_rejections,
        wins=wins,
        losses=losses,
        win_rate=wins / len(accepted) if accepted else 0.0,
        total_pnl_usdt=equity - initial_equity_usdt,
        return_pct=(equity / initial_equity_usdt - 1.0) * 100.0,
        max_drawdown_usdt=max_dd,
        max_drawdown_pct=(max_dd / peak_equity * 100.0) if peak_equity else 0.0,
        peak_margin_usdt=peak_margin,
        recovery_r_required=capital.recovery_r_required,
    )
    return accepted, summary
