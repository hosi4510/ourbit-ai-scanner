"""Conservative, no-lookahead single-trade replay for OURBIT V2 research.

The caller submits a plan after a completed candle. Execution starts strictly on
later candles. Ambiguous same-candle stop/target touches are resolved as STOP first.
No legacy state, live orders, Telegram, or automatic trading are accessed.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Literal, Mapping, Sequence

Side = Literal["LONG", "SHORT"]
OrderType = Literal["MARKET", "LIMIT"]


@dataclass(frozen=True)
class TradePlan:
    side: Side
    order_type: OrderType
    entry: float
    stop: float
    target: float
    submitted_index: int


@dataclass(frozen=True)
class TradeResult:
    status: Literal["TARGET", "STOP", "UNFILLED", "TIME_EXIT"]
    side: Side
    entry_price: float | None
    exit_price: float | None
    entry_index: int | None
    exit_index: int | None
    gross_r: float | None
    net_r: float | None
    fees: float
    bars_held: int


def _valid_candle(c: Mapping[str, float]) -> bool:
    try:
        o, h, low, close = (float(c[k]) for k in ("open", "high", "low", "close"))
        return (all(x > 0 and x < float("inf") for x in (o, h, low, close))
                and h >= max(o, low, close) and low <= min(o, h, close))
    except (KeyError, TypeError, ValueError):
        return False


def _slipped(price: float, side: Side, is_entry: bool, bps: float) -> float:
    # Positive bps always worsens the execution price for the trader.
    factor = bps / 10_000.0
    if side == "LONG":
        return price * (1 + factor if is_entry else 1 - factor)
    return price * (1 - factor if is_entry else 1 + factor)


def simulate_trade(
    plan: TradePlan,
    candles: Sequence[Mapping[str, float]],
    *,
    fee_rate: float = 0.0006,
    spread_bps: float = 2.0,
    slippage_bps: float = 2.0,
    max_bars: int = 96,
) -> TradeResult:
    """Replay one plan; candle at submitted_index is never eligible for a fill."""
    if plan.side not in ("LONG", "SHORT") or plan.order_type not in ("MARKET", "LIMIT"):
        raise ValueError("Unsupported side or order type")
    if not (0 <= plan.submitted_index < len(candles)):
        raise ValueError("submitted_index out of range")
    if any(not _valid_candle(c) for c in candles):
        raise ValueError("Invalid OHLCV candle")
    if fee_rate < 0 or spread_bps < 0 or slippage_bps < 0 or max_bars < 1:
        raise ValueError("Costs must be non-negative and max_bars positive")
    if min(plan.entry, plan.stop, plan.target) <= 0:
        raise ValueError("Prices must be positive")
    if plan.side == "LONG" and not (plan.stop < plan.entry < plan.target):
        raise ValueError("LONG requires stop < entry < target")
    if plan.side == "SHORT" and not (plan.target < plan.entry < plan.stop):
        raise ValueError("SHORT requires target < entry < stop")

    risk_per_unit = abs(plan.entry - plan.stop)
    entry_price = None
    entry_index = None
    start = plan.submitted_index + 1
    end = min(len(candles), start + max_bars)
    half_spread = spread_bps / 2.0

    for i in range(start, end):
        c = candles[i]
        if plan.order_type == "MARKET":
            raw = float(c["open"])
            entry_price = _slipped(raw, plan.side, True, half_spread + slippage_bps)
            entry_index = i
            break
        if float(c["low"]) <= plan.entry <= float(c["high"]):
            # Limit orders receive no favorable price improvement in this model.
            entry_price = plan.entry
            entry_index = i
            break

    if entry_price is None or entry_index is None:
        return TradeResult("UNFILLED", plan.side, None, None, None, None, None, None, 0.0, 0)

    exit_price = None
    exit_index = None
    status = "TIME_EXIT"
    # A LIMIT fill can occur at any point inside its candle. OHLC cannot prove
    # whether the target was touched before or after the fill, so begin exit
    # checks on the following candle. MARKET entries occur at the open.
    exit_start = entry_index if plan.order_type == "MARKET" else entry_index + 1
    for i in range(exit_start, end):
        c = candles[i]
        o, h, low, close = (float(c[k]) for k in ("open", "high", "low", "close"))
        if plan.side == "LONG":
            stop_hit = low <= plan.stop
            target_hit = h >= plan.target
        else:
            stop_hit = h >= plan.stop
            target_hit = low <= plan.target

        if stop_hit:
            raw_exit = min(o, plan.stop) if plan.side == "LONG" else max(o, plan.stop)
            exit_price = _slipped(raw_exit, plan.side, False, half_spread + slippage_bps)
            status, exit_index = "STOP", i
            break
        if target_hit:
            raw_exit = max(o, plan.target) if plan.side == "LONG" else min(o, plan.target)
            exit_price = _slipped(raw_exit, plan.side, False, half_spread + slippage_bps)
            status, exit_index = "TARGET", i
            break

    if exit_price is None:
        exit_index = end - 1
        raw_exit = float(candles[exit_index]["close"])
        exit_price = _slipped(raw_exit, plan.side, False, half_spread + slippage_bps)

    direction = 1.0 if plan.side == "LONG" else -1.0
    gross_pnl = direction * (exit_price - entry_price)
    fees = fee_rate * (entry_price + exit_price)
    gross_r = gross_pnl / risk_per_unit
    net_r = (gross_pnl - fees) / risk_per_unit
    return TradeResult(
        status, plan.side, entry_price, exit_price, entry_index, exit_index,
        gross_r, net_r, fees, exit_index - entry_index + 1,
    )


@dataclass(frozen=True)
class BacktestSummary:
    total_plans: int
    filled_trades: int
    unfilled_orders: int
    wins: int
    losses: int
    win_rate: float
    average_net_r: float
    total_net_r: float
    profit_factor: float | None
    max_drawdown_r: float
    long_average_net_r: float | None
    short_average_net_r: float | None


def evaluate_plans(
    plans: Sequence[TradePlan],
    candles: Sequence[Mapping[str, float]],
    *,
    fee_rate: float = 0.0006,
    spread_bps: float = 2.0,
    slippage_bps: float = 2.0,
    max_bars: int = 96,
) -> tuple[list[TradeResult], BacktestSummary]:
    """Evaluate plans independently in submission order and summarize net R.

    This is trade-level research, not a capital-constrained portfolio simulator:
    overlapping positions are not netted and position sizing is not modeled.
    """
    ordered = sorted(plans, key=lambda p: p.submitted_index)
    results = [
        simulate_trade(
            p, candles, fee_rate=fee_rate, spread_bps=spread_bps,
            slippage_bps=slippage_bps, max_bars=max_bars,
        )
        for p in ordered
    ]
    filled = [r for r in results if r.net_r is not None]
    unfilled = len(results) - len(filled)
    wins = sum(1 for r in filled if r.net_r is not None and r.net_r > 0)
    losses = sum(1 for r in filled if r.net_r is not None and r.net_r < 0)
    net_values = [float(r.net_r) for r in filled if r.net_r is not None]
    total = sum(net_values)
    avg = total / len(net_values) if net_values else 0.0
    positive = sum(x for x in net_values if x > 0)
    negative = -sum(x for x in net_values if x < 0)
    pf = positive / negative if negative > 0 else (None if positive == 0 else float("inf"))

    equity = peak = drawdown = 0.0
    for value in net_values:
        equity += value
        peak = max(peak, equity)
        drawdown = max(drawdown, peak - equity)

    def side_avg(side: Side) -> float | None:
        values = [float(r.net_r) for r in filled if r.side == side and r.net_r is not None]
        return sum(values) / len(values) if values else None

    summary = BacktestSummary(
        total_plans=len(ordered),
        filled_trades=len(filled),
        unfilled_orders=unfilled,
        wins=wins,
        losses=losses,
        win_rate=wins / len(filled) if filled else 0.0,
        average_net_r=avg,
        total_net_r=total,
        profit_factor=pf,
        max_drawdown_r=drawdown,
        long_average_net_r=side_avg("LONG"),
        short_average_net_r=side_avg("SHORT"),
    )
    return results, summary
