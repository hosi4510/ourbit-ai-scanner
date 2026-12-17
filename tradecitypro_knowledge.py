"""Source-traceable registry for Trade City Pro curriculum integration.

This file intentionally contains no active scoring rules yet. Playlist titles are
not enough to infer precise trading rules. Populate lesson records only after
reviewing their transcript/notes; activate rules only after tests and validation.
"""

CURRICULUM = {
    "technical_analysis_0_30": {"expected_lessons": 19, "status": "inventory_pending"},
    "technical_analysis_30_60": {"expected_lessons": 43, "status": "inventory_pending"},
    "technical_analysis_60_100": {"expected_lessons": 35, "status": "inventory_pending"},
}

STRATEGY_SERIES = [
    {"part": 1, "topic": "strategy_definition", "status": "source_review_pending"},
    {"part": 2, "topic": "dow_theory", "status": "source_review_pending"},
    {"part": 3, "topic": "support_resistance", "status": "source_review_pending"},
    {"part": 4, "topic": "candlestick_analysis", "status": "source_review_pending"},
    {"part": 5, "topic": "volume", "status": "source_review_pending"},
    {"part": 6, "topic": "momentum_indicators", "status": "source_review_pending"},
    {"part": 7, "topic": "market_structure", "status": "source_review_pending"},
    {"part": 8, "topic": "trade_management", "status": "source_review_pending"},
    {"part": 9, "topic": "pre_trade_routine", "status": "source_review_pending"},
]

SPECIALIST_TOPICS = (
    "strategy_design",
    "risk_and_money_management",
    "dow_theory",
    "support_resistance",
    "volume",
    "chart_patterns",
    "trading_psychology",
)

# Curriculum-derived rules are disabled until individually reviewed and validated.
ACTIVE_RULES = ()
SHADOW_RULES = ()


def curriculum_summary():
    return {
        "expected_core_lessons": sum(x["expected_lessons"] for x in CURRICULUM.values()),
        "core_playlists": len(CURRICULUM),
        "strategy_series_lessons": len(STRATEGY_SERIES),
        "active_rules": len(ACTIVE_RULES),
        "shadow_rules": len(SHADOW_RULES),
    }
