"""Walk-forward replay of fresh OURBIT V2 snapshots.

Signals are only admitted when the detector's displacement candle is the latest
completed candle in the prefix. Trade execution is delegated to the conservative
single-trade and portfolio simulators. No legacy records or live trading.
"""
from __future__ import annotations

import argparse
import json
from dataclasses import asdict
from pathlib import Path
from typing import Any, Mapping, Sequence

from backtest_v2 import TradePlan
from capital_v2 import bootstrap_equity_paths
from portfolio_v2 import PortfolioPlan, PortfolioSummary, simulate_portfolio
from strategy_v2_price_action import StrategyConfig, detect_setup


def build_plans(
    snapshot: Mapping[str, Any],
    *,
    config: StrategyConfig = StrategyConfig(),
    target_r: float = 2.0,
    stop_buffer_fraction: float = 0.0005,
) -> tuple[list[PortfolioPlan], dict[str, Sequence[Mapping[str, float]]]]:
    if target_r <= 0 or stop_buffer_fraction < 0:
        raise ValueError("target_r must be positive and stop buffer non-negative")
    plans: list[PortfolioPlan] = []
    series_map: dict[str, Sequence[Mapping[str, float]]] = {}
    symbols = snapshot.get("symbols", {})
    if not isinstance(symbols, dict):
        raise ValueError("Snapshot symbols must be an object")

    for symbol, intervals in symbols.items():
        if not isinstance(intervals, dict):
            continue
        for interval in ("Min1", "Min15", "Min60"):
            candles = intervals.get(interval)
            if not isinstance(candles, list):
                continue
            key = f"{symbol}:{interval}"
            series_map[key] = candles
            for last in range(len(candles)):
                setup = detect_setup(candles[:last + 1], config)
                if setup is None or setup.displacement_index != last:
                    continue
                entry = float(candles[last]["close"])
                buffer = max(entry * stop_buffer_fraction, 1e-12)
                if setup.side == "LONG":
                    stop = setup.sweep_extreme - buffer
                    if stop <= 0 or stop >= entry:
                        continue
                    target = entry + target_r * (entry - stop)
                else:
                    stop = setup.sweep_extreme + buffer
                    if stop <= entry:
                        continue
                    target = entry - target_r * (stop - entry)
                    if target <= 0:
                        continue
                plans.append(PortfolioPlan(
                    key,
                    TradePlan(setup.side, "MARKET", entry, stop, target, last),
                ))
    return plans, series_map


def evaluate_snapshot(
    snapshot: Mapping[str, Any],
    *,
    initial_equity_usdt: float = 100.0,
    risk_fraction: float = 0.01,
    leverage: float = 10.0,
    max_margin_fraction: float = 0.20,
    target_r: float = 2.0,
    fee_rate: float = 0.0006,
    spread_bps: float = 2.0,
    slippage_bps: float = 2.0,
) -> dict[str, Any]:
    plans, series_map = build_plans(snapshot, target_r=target_r)
    def run_case(fee: float, spread: float, slippage: float) -> dict[str, Any]:
        case_trades, case_summary = simulate_portfolio(
            plans, series_map,
            initial_equity_usdt=initial_equity_usdt,
            risk_fraction=risk_fraction,
            leverage=leverage,
            max_margin_fraction=max_margin_fraction,
            fee_rate=fee,
            spread_bps=spread,
            slippage_bps=slippage,
        )
        def summarize(selected: list[Any]) -> dict[str, Any]:
            pnls = [trade.pnl_usdt for trade in selected]
            wins = sum(value > 0 for value in pnls)
            return {
                "filled": len(selected),
                "wins": wins,
                "losses": sum(value < 0 for value in pnls),
                "win_rate": wins / len(selected) if selected else 0.0,
                "total_pnl_usdt": sum(pnls),
                "average_net_r": (
                    sum(float(t.result.net_r or 0.0) for t in selected) / len(selected)
                    if selected else None
                ),
            }

        by_side = {
            side: summarize([trade for trade in case_trades if trade.result.side == side])
            for side in ("LONG", "SHORT")
        }
        by_timeframe = {
            timeframe: summarize([
                trade for trade in case_trades if trade.symbol.endswith(f":{timeframe}")
            ])
            for timeframe in ("Min1", "Min15", "Min60")
        }
        return {
            "summary": asdict(case_summary),
            "by_side": by_side,
            "by_timeframe": by_timeframe,
            "accepted_trades": case_trades,
        }

    baseline = run_case(fee_rate, spread_bps, slippage_bps)
    stressed = run_case(fee_rate * 2, spread_bps * 2, slippage_bps * 2)
    trades = baseline["accepted_trades"]
    summary = PortfolioSummary(**baseline["summary"])
    net_r_sample = [float(trade.result.net_r or 0.0) for trade in trades]
    bootstrap = (
        asdict(bootstrap_equity_paths(
            net_r_sample,
            initial_equity_usdt=initial_equity_usdt,
            risk_fraction=risk_fraction,
            trials=2000,
            trades_per_trial=max(1, len(net_r_sample)),
            seed=20270101,
        ))
        if net_r_sample else None
    )
    long_plans = sum(p.plan.side == "LONG" for p in plans)
    short_plans = sum(p.plan.side == "SHORT" for p in plans)
    return {
        "schema": "ourbit-v2-replay-report-1",
        "snapshot_schema": snapshot.get("schema"),
        "snapshot_collected_at_ms": snapshot.get("collected_at_ms"),
        "symbols_in_snapshot": len(snapshot.get("symbols", {})),
        "series_evaluated": len(series_map),
        "strategy": {
            "name": "liquidity-sweep-reclaim-displacement-structure-shift",
            "moving_averages": False,
            "target_r": target_r,
            "stop_buffer_fraction": 0.0005,
        },
        "execution_assumptions": {
            "fee_rate_per_side": fee_rate,
            "spread_bps": spread_bps,
            "slippage_bps": slippage_bps,
            "same_candle_stop_target": "stop_first",
            "limit_orders": "not_used_in_this_first_market_entry_replay",
        },
        "portfolio_assumptions": {
            "initial_equity_usdt": initial_equity_usdt,
            "risk_fraction": risk_fraction,
            "leverage": leverage,
            "max_margin_fraction": max_margin_fraction,
            "max_concurrent_positions": None,
        },
        "signal_plans": {
            "total": len(plans),
            "long": long_plans,
            "short": short_plans,
        },
        "portfolio_summary": asdict(summary),
        "bootstrap_sensitivity": {
            "method": "iid_resampling_of_accepted_trade_net_r",
            "summary": bootstrap,
            "warning": "Sensitivity analysis only. Resampling assumes exchangeable independent outcomes and cannot establish future profitability; accepted trades are a small, capacity-selected sample.",
        },
        "side_performance": baseline["by_side"],
        "timeframe_performance": baseline["by_timeframe"],
        "cost_stress": {
            "baseline": {
                "fee_rate_per_side": fee_rate,
                "spread_bps": spread_bps,
                "slippage_bps": slippage_bps,
                "summary": baseline["summary"],
            },
            "double_costs": {
                "fee_rate_per_side": fee_rate * 2,
                "spread_bps": spread_bps * 2,
                "slippage_bps": slippage_bps * 2,
                "summary": stressed["summary"],
                "by_side": stressed["by_side"],
                "by_timeframe": stressed["by_timeframe"],
            },
        },
        "trades": [
            {
                "series": trade.symbol,
                "side": trade.result.side,
                "status": trade.result.status,
                "entry_price": trade.result.entry_price,
                "exit_price": trade.result.exit_price,
                "risk_usdt": trade.risk_usdt,
                "margin_usdt": trade.margin_usdt,
                "pnl_usdt": trade.pnl_usdt,
                "net_r": trade.result.net_r,
                "entry_index": trade.result.entry_index,
                "exit_index": trade.result.exit_index,
            }
            for trade in trades
        ],
        "data_errors": snapshot.get("errors", {}),
        "caveats": [
            "This is a small initial sample, not evidence of profitability.",
            "The current snapshot contains only the symbols and history collected by the workflow.",
            "Funding, queue position, partial fills and maker/taker fee differences are not modeled.",
            "The detector and fixed 2R exit are research hypotheses, not production signal rules.",
            "Double-cost stress is a sensitivity scenario, not a forecast of actual execution costs.",
            "Bootstrap ranges resample accepted trade net-R outcomes independently; serial dependence, regime shifts and selection bias are not captured.",
            "Side performance includes accepted portfolio trades only; capacity-rejected plans are not counted as wins or losses.",
        ],
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Replay OURBIT V2 on a fresh OHLCV snapshot")
    parser.add_argument("--input", default="v2_market_snapshot.json")
    parser.add_argument("--output", default="v2_replay_report.json")
    args = parser.parse_args()
    snapshot = json.loads(Path(args.input).read_text(encoding="utf-8"))
    report = evaluate_snapshot(snapshot)
    Path(args.output).write_text(json.dumps(report, indent=2), encoding="utf-8")
    summary = report["portfolio_summary"]
    print(
        f"symbols={report['symbols_in_snapshot']} plans={report['signal_plans']['total']} "
        f"filled={summary['filled_trades']} pnl_usdt={summary['total_pnl_usdt']:.4f}"
    )


if __name__ == "__main__":
    main()
