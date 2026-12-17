"""Source-traceable Trade City Pro curriculum map for OURBIT scanner.

The public channel roadmap exposes playlist structure and lesson titles, but not
full transcripts. This module maps the nine-part strategy series' stated topics
to existing scanner capabilities. It deliberately does not invent the teacher's
specific rules or alter live signal scores until transcripts are reviewed.
"""

CURRICULUM = {
    "technical_analysis_0_30": {"expected_lessons": 19, "status": "titles_not_individually_verified"},
    "technical_analysis_30_60": {"expected_lessons": 43, "status": "titles_not_individually_verified"},
    "technical_analysis_60_100": {"expected_lessons": 35, "status": "titles_not_individually_verified"},
}

# The channel's public roadmap names this nine-part sequence. The mappings below
# are engineering coverage links, not claims that the videos teach these exact
# formulas. Source transcript review is required to validate each implementation.
STRATEGY_SERIES = [
    {"part": 1, "topic": "strategy_definition", "status": "topic_mapped", "scanner_targets": ["analyze", "quality_score_is_sendable"]},
    {"part": 2, "topic": "dow_theory", "status": "topic_mapped", "scanner_targets": ["dow_theory_trend", "dow_score", "higher_timeframe_direction_gate"]},
    {"part": 3, "topic": "support_resistance", "status": "topic_mapped", "scanner_targets": ["support_resistance_analysis", "structure_aware_targets"]},
    {"part": 4, "topic": "candlestick_analysis", "status": "topic_mapped", "scanner_targets": ["candle_pattern_analysis", "long_reclaim_confirmation"]},
    {"part": 5, "topic": "volume", "status": "topic_mapped", "scanner_targets": ["volume_profile_analysis", "volume_ok"]},
    {"part": 6, "topic": "momentum_indicators", "status": "topic_mapped", "scanner_targets": ["rsi", "adx", "rolling_vwap"]},
    {"part": 7, "topic": "market_structure", "status": "topic_mapped", "scanner_targets": ["market_structure", "liquidity_sweep_analysis", "fair_value_gap_analysis"]},
    {"part": 8, "topic": "trade_management", "status": "topic_mapped", "scanner_targets": ["structure_aware_stop", "structure_aware_targets", "signal_outcome_tracking"]},
    {"part": 9, "topic": "pre_trade_routine", "status": "topic_mapped", "scanner_targets": ["btc_market_bias", "higher_timeframe_direction_gate", "entry_drift_validation"]},
]

SPECIALIST_TOPICS = (
    "strategy_design", "risk_and_money_management", "dow_theory",
    "support_resistance", "volume", "chart_patterns", "trading_psychology",
)

# No transcript-verified curriculum rules are active yet. Existing scanner rules
# remain the baseline; this prevents unsupported assumptions from changing alerts.
ACTIVE_RULES = ()
SHADOW_RULES = ()


def curriculum_summary():
    return {
        "expected_core_lessons": sum(x["expected_lessons"] for x in CURRICULUM.values()),
        "core_playlists": len(CURRICULUM),
        "strategy_series_lessons": len(STRATEGY_SERIES),
        "mapped_strategy_topics": sum(x["status"] == "topic_mapped" for x in STRATEGY_SERIES),
        "active_rules": len(ACTIVE_RULES),
        "shadow_rules": len(SHADOW_RULES),
    }
