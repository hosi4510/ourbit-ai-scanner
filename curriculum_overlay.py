"""Title-derived, explicitly provisional trading framework overlay.

This is a shadow audit layer, not a reproduction of any instructor's exact
strategy. It converts broad public lesson topics into explainable checks using
the scanner's already-computed evidence. It does not change eligibility,
quality score, entry, stop, targets, or alert delivery.
"""

def evaluate_curriculum_overlay(side, structure, dow_15m, dow_1h, dow_4h,
                                sr_15m, sr_1h, rsi_value, adx_value,
                                vwap_value, entry, volume_ok, candle_trigger,
                                stop, tp1, tp2, risk_budget, estimated_total_loss,
                                btc_bias):
    side = str(side).upper()
    aligned = "صعودی" if side == "LONG" else "نزولی"
    level_word = "مقاومت" if side == "LONG" else "حمایت"
    structure_aligned = (
        (side == "LONG" and structure == "سقف و کف بالاتر") or
        (side == "SHORT" and structure == "سقف و کف پایین‌تر")
    )
    structure_opposed = (
        (side == "LONG" and structure == "سقف و کف پایین‌تر") or
        (side == "SHORT" and structure == "سقف و کف بالاتر")
    )
    breakout = str((sr_15m or {}).get("breakout", ""))
    retest = str((sr_15m or {}).get("retest", ""))
    sr_confirmation = level_word in breakout and "پولبک موفق" in retest
    dow_alignment = sum(str(x).startswith(aligned) for x in (dow_15m, dow_1h, dow_4h))
    vwap_aligned = entry > vwap_value if side == "LONG" else entry < vwap_value
    rsi_ok = (40 <= rsi_value <= 72) if side == "LONG" else (28 <= rsi_value <= 60)
    adx_ok = adx_value >= 15
    stop_valid = stop < entry if side == "LONG" else stop > entry
    targets_valid = (
        tp1 > entry and tp2 >= tp1 if side == "LONG"
        else tp1 < entry and tp2 <= tp1
    )
    risk_valid = (
        risk_budget > 0 and estimated_total_loss > 0
        and estimated_total_loss <= risk_budget * 1.05
    )
    btc_aligned = str(btc_bias).startswith(aligned)

    checks = {
        "dow_market_direction": structure_aligned or dow_alignment >= 2,
        "support_resistance_break_retest": sr_confirmation,
        "candlestick_trigger": bool(candle_trigger),
        "volume_confirmation": bool(volume_ok),
        "momentum_confirmation": bool(rsi_ok and adx_ok),
        "vwap_location": bool(vwap_aligned),
        "market_structure": bool(structure_aligned and not structure_opposed),
        "trade_management": bool(stop_valid and targets_valid),
        "risk_management": bool(risk_valid),
        "btc_context": bool(btc_aligned),
    }
    passed = sum(checks.values())
    warnings = []
    if structure_opposed:
        warnings.append("ساختار سوئینگ خلاف جهت معامله است")
    if not sr_confirmation:
        warnings.append("شکست و پولبک سطح 15m هم‌جهت تأیید نشده")
    if not btc_aligned:
        warnings.append("جهت BTC هم‌سو نیست")
    if not risk_valid:
        warnings.append("زیان برآوردی با بودجه ریسک سازگار نیست")
    return {
        "mode": "shadow_only",
        "passed_checks": passed,
        "total_checks": len(checks),
        "checks": checks,
        "warnings": warnings,
        "score_impact": 0,
        "instructor_exact_rules_claimed": False,
    }
