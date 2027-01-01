"""Build alert-only V2 signal candidates from completed OURBIT candles.

No Telegram/network calls and no exchange execution live here. The output is a
validated, serializable candidate suitable for later paper-forward integration.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Mapping, Sequence

from strategy_v2_price_action import StrategyConfig, detect_setup


@dataclass(frozen=True)
class SignalCandidate:
    symbol: str
    timeframe: str
    side: str
    entry_type: str
    entry: float
    stop: float
    target_1: float
    target_2: float
    risk_per_unit: float
    gross_rr_1: float
    gross_rr_2: float
    score: int
    sweep_level: float
    sweep_extreme: float
    structure_level: float
    displacement_index: int
    fvg_low: float | None
    fvg_high: float | None
    status: str = "PAPER_CANDIDATE"


def build_candidate(
    symbol: str,
    timeframe: str,
    candles: Sequence[Mapping[str, float]],
    *,
    config: StrategyConfig = StrategyConfig(),
    target_1_r: float = 1.5,
    target_2_r: float = 2.5,
    stop_buffer_fraction: float = 0.0005,
    max_confirmation_age: int = 2,
) -> SignalCandidate | None:
    """Build a fresh candidate if confirmation is recent and structure still holds.

    A setup confirmed one or two completed candles ago is not discarded solely
    because the displacement candle is no longer the newest candle. The latest
    close must still hold beyond the displacement structure level.
    """
    if not symbol.endswith("_USDT") or timeframe not in ("Min1", "Min15", "Min60"):
        return None
    if target_1_r <= 0 or target_2_r <= target_1_r or stop_buffer_fraction < 0:
        raise ValueError("Invalid target or stop-buffer configuration")
    if max_confirmation_age < 0:
        raise ValueError("max_confirmation_age must be non-negative")
    setup = detect_setup(candles, config)
    if setup is None:
        return None
    confirmation_age = len(candles) - 1 - setup.displacement_index
    if confirmation_age > max_confirmation_age:
        return None

    entry = float(candles[-1]["close"])
    # Do not publish a stale setup after price has closed back through the
    # structure level that the displacement was meant to break.
    if setup.side == "LONG" and entry <= setup.structure_level:
        return None
    if setup.side == "SHORT" and entry >= setup.structure_level:
        return None

    buffer = max(entry * stop_buffer_fraction, 1e-12)
    if setup.side == "LONG":
        stop = setup.sweep_extreme - buffer
        if stop <= 0 or stop >= entry:
            return None
        risk = entry - stop
        target_1 = entry + target_1_r * risk
        target_2 = entry + target_2_r * risk
    else:
        stop = setup.sweep_extreme + buffer
        if stop <= entry:
            return None
        risk = stop - entry
        target_1 = entry - target_1_r * risk
        target_2 = entry - target_2_r * risk
        if target_1 <= 0 or target_2 <= 0:
            return None

    return SignalCandidate(
        symbol=symbol,
        timeframe=timeframe,
        side=setup.side,
        entry_type="MARKET_PAPER_REFERENCE",
        entry=entry,
        stop=stop,
        target_1=target_1,
        target_2=target_2,
        risk_per_unit=risk,
        gross_rr_1=target_1_r,
        gross_rr_2=target_2_r,
        score=setup.score,
        sweep_level=setup.sweep_level,
        sweep_extreme=setup.sweep_extreme,
        structure_level=setup.structure_level,
        displacement_index=setup.displacement_index,
        fvg_low=setup.fvg_low,
        fvg_high=setup.fvg_high,
    )


def format_telegram_preview(candidate: SignalCandidate) -> str:
    """Format a clearly marked preview. This function does not send a message."""
    side = "LONG" if candidate.side == "LONG" else "SHORT"
    return "\\n".join((
        "OURBIT V2 | " + candidate.symbol + " | #" + side,
        "وضعیت: آزمایشی، فقط هشدار کاغذی",
        "تایم‌فریم: " + {"Min1": "M01", "Min15": "M15", "Min60": "H1"}.get(candidate.timeframe, candidate.timeframe),
        "ورود مرجع: " + format(candidate.entry, ".10g"),
        "حد ضرر: " + format(candidate.stop, ".10g"),
        "هدف ۱: " + format(candidate.target_1, ".10g") + " | R:R ناخالص " + format(candidate.gross_rr_1, ".2f"),
        "هدف ۲: " + format(candidate.target_2, ".10g") + " | R:R ناخالص " + format(candidate.gross_rr_2, ".2f"),
        "امتیاز شواهد: " + str(candidate.score) + "/100",
        "یادآوری: هزینه، اسپرد و لغزش در این نمایش از نسبت ناخالص کسر نشده‌اند.",
        "معامله خودکار: غیرفعال",
    ))


def candidate_to_dict(candidate: SignalCandidate) -> dict[str, object]:
    return asdict(candidate)
