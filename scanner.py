import json
import logging
import math
import os
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import quote

import requests

from advanced_analysis import advanced_market_context
from price_action_strategy import evaluate_price_action
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

BASE_URL = os.getenv("OURBIT_BASE_URL", "https://futures.ourbit.com").rstrip("/")
TELEGRAM_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "")
TELEGRAM_CHAT_ID = os.getenv("TELEGRAM_CHAT_ID", "")
ENABLE_SIGNALS = os.getenv("ENABLE_SIGNALS", "false").lower() == "true"
TELEGRAM_TEST_ONLY = os.getenv("TELEGRAM_TEST_ONLY", "false").lower() == "true"
MAX_SYMBOLS = int(os.getenv("MAX_SYMBOLS_PER_RUN", "500"))
MAX_ENTRY_DRIFT_ATR = float(os.getenv("MAX_ENTRY_DRIFT_ATR", "0.75"))
MIN_RELATIVE_VOLUME = float(os.getenv("MIN_RELATIVE_VOLUME", "0.90"))
NO_SIGNAL_HEARTBEAT_HOURS = max(1.0, float(os.getenv("NO_SIGNAL_HEARTBEAT_HOURS", "24")))
SIGNAL_COOLDOWN_MINUTES = int(os.getenv("SIGNAL_COOLDOWN_MINUTES", "60"))
DISABLED_SIGNAL_SIDES = {
    side.strip().upper()
    for side in os.getenv("DISABLED_SIGNAL_SIDES", "").split(",")
    if side.strip()
}
MIN_TP1_R = float(os.getenv("MIN_TP1_R", "1.0"))
MIN_WEIGHTED_RR = float(os.getenv("MIN_WEIGHTED_RR", "0.70"))
# A modest floor prevents clearly weak setups from reaching Telegram without
# making the directional filters so strict that normal opportunities disappear.
MIN_SIGNAL_QUALITY = int(os.getenv("MIN_SIGNAL_QUALITY", "45"))
ACCOUNT_EQUITY = float(os.getenv("ACCOUNT_EQUITY_USDT", "100"))
RISK_PERCENT = float(os.getenv("RISK_PERCENT", "1.0"))
MIN_LEVERAGE = int(os.getenv("MIN_LEVERAGE", "10"))
MAX_MARGIN_FRACTION = float(os.getenv("MAX_MARGIN_FRACTION", "0.20"))
EST_ROUND_TRIP_COST = float(os.getenv("EST_ROUND_TRIP_COST", "0.0015"))
EST_MAINTENANCE_MARGIN = float(os.getenv("EST_MAINTENANCE_MARGIN", "0.005"))
LIQUIDATION_BUFFER_MULTIPLIER = float(os.getenv("LIQUIDATION_BUFFER_MULTIPLIER", "1.5"))
STATE_FILE = Path("state.json")
PERFORMANCE_FILE = Path("performance.json")
TIMEOUT = 20

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")

# Per-run diagnostics: counts why candidate setups are filtered before alerting.
ANALYSIS_REJECTIONS = {}
NO_SETUP_DIAGNOSTICS = {}
ANALYSIS_FUNNEL = {}


def record_analysis_funnel(side, **flags):
    """Count sequential setup components independently for each direction."""
    side = str(side).upper()
    bucket = ANALYSIS_FUNNEL.setdefault(side, {"scanned": 0})
    bucket["scanned"] += 1
    for name, passed in flags.items():
        bucket[name] = bucket.get(name, 0) + int(bool(passed))
    return None


def long_shadow_near_miss_reason(bullish_bias, close, ema20, rsi_value,
                                 long_trigger, relative_volume, not_overextended,
                                 min_relative_volume=None):
    """Identify LONG setups narrowly missing the RSI/volume edge; shadow only."""
    minimum = MIN_RELATIVE_VOLUME if min_relative_volume is None else float(min_relative_volume)
    if (not bullish_bias or number(close) <= number(ema20)
            or not (38 <= number(rsi_value) <= 75)
            or not long_trigger or not not_overextended):
        return None
    relative = number(relative_volume, 0.0)
    if relative < max(0.50, minimum * 0.80):
        return None
    relaxed = []
    if number(rsi_value) < 42:
        relaxed.append("RSI 38-42")
    if relative < minimum:
        relaxed.append(f"relative volume {relative:.2f}x below {minimum:.2f}x")
    return "; ".join(relaxed) if relaxed else None


def record_analysis_rejection(reason):
    key = str(reason)
    ANALYSIS_REJECTIONS[key] = ANALYSIS_REJECTIONS.get(key, 0) + 1
    return None


def record_no_setup_diagnostics(**flags):
    """Count independent LONG/SHORT setup components when neither side qualifies."""
    NO_SETUP_DIAGNOSTICS["total"] = NO_SETUP_DIAGNOSTICS.get("total", 0) + 1
    for name, passed in flags.items():
        if passed:
            key = str(name)
            NO_SETUP_DIAGNOSTICS[key] = NO_SETUP_DIAGNOSTICS.get(key, 0) + 1
    return None


def short_shadow_near_miss_reason(bearish_bias, close, ema20, rsi_value,
                                  short_trigger, relative_volume, not_overextended,
                                  min_relative_volume=None):
    """Identify SHORT setups that miss only the RSI/volume edge; shadow only."""
    minimum = MIN_RELATIVE_VOLUME if min_relative_volume is None else float(min_relative_volume)
    if (not bearish_bias or number(close) >= number(ema20)
            or not (25 <= number(rsi_value) <= 65)
            or not short_trigger or not not_overextended):
        return None
    relative = number(relative_volume, 0.0)
    if relative < max(0.50, minimum * 0.80):
        return None
    relaxed = []
    if number(rsi_value) > 58:
        relaxed.append("RSI 58-65")
    if relative < minimum:
        relaxed.append(f"relative volume {relative:.2f}x below {minimum:.2f}x")
    return "; ".join(relaxed) if relaxed else None


def log_analysis_rejection_summary(limit=12):
    if not ANALYSIS_REJECTIONS:
        logging.info("Analysis rejection summary: no explicit filter rejections recorded.")
    else:
        ranked = sorted(ANALYSIS_REJECTIONS.items(), key=lambda item: (-item[1], item[0]))
        summary = ", ".join(f"{reason}={count}" for reason, count in ranked[:limit])
        logging.info("Analysis rejection summary (top %d): %s; total=%d",
                     min(limit, len(ranked)), summary, sum(ANALYSIS_REJECTIONS.values()))
    if NO_SETUP_DIAGNOSTICS:
        ranked = sorted(NO_SETUP_DIAGNOSTICS.items(), key=lambda item: (-item[1], item[0]))
        details = ", ".join(f"{name}={count}" for name, count in ranked)
        logging.info("No-setup component diagnostics (independent flags, not a sequential funnel): %s", details)
    for side in ("LONG", "SHORT"):
        bucket = ANALYSIS_FUNNEL.get(side, {})
        if bucket:
            details = ", ".join(
                f"{name}={count}" for name, count in sorted(bucket.items())
            )
            logging.info("Directional setup funnel %s: %s", side, details)

session = requests.Session()
session.headers.update({"User-Agent": "ourbit-ai-scanner/0.1"})
retry_policy = Retry(
    total=3, connect=3, read=2, status=3,
    backoff_factor=0.5,
    status_forcelist=(429, 500, 502, 503, 504),
    allowed_methods=frozenset(("GET",)),
    respect_retry_after_header=True,
)
http_adapter = HTTPAdapter(max_retries=retry_policy)
session.mount("https://", http_adapter)
session.mount("http://", http_adapter)


def api_get(path, params=None):
    url = BASE_URL + path
    response = session.get(url, params=params, timeout=TIMEOUT)
    response.raise_for_status()
    payload = response.json()
    if isinstance(payload, dict) and payload.get("code") not in (None, 0, 200, "0", "200"):
        raise RuntimeError(f"OURBIT API error: {payload}")
    return payload


def unwrap(payload):
    """Unwrap OURBIT response envelopes, including resultList-style endpoints."""
    if isinstance(payload, dict):
        envelope_keys = (
            "data", "result", "list", "rows", "resultList", "result_list",
            "records", "history", "dataList", "items",
        )
        for key in envelope_keys:
            value = payload.get(key)
            if value is not None:
                # A nested object may itself be an envelope, e.g.
                # {"data": {"resultList": [...]}}. Do not recurse into row objects.
                if isinstance(value, dict) and any(
                    candidate in value for candidate in envelope_keys
                ):
                    return unwrap(value)
                return value
    return payload


def as_rows(payload):
    value = unwrap(payload)
    if isinstance(value, list):
        return [row for row in value if row is not None]
    if isinstance(value, dict):
        for key in ("list", "rows", "ticker", "items", "resultList",
                    "result_list", "records", "history", "dataList"):
            rows = value.get(key)
            if isinstance(rows, list):
                return [row for row in rows if row is not None]
        # OURBIT futures K-line endpoint can return parallel arrays.
        columns = ("time", "open", "high", "low", "close", "vol")
        if all(isinstance(value.get(key), list) for key in columns):
            size = min((len(value[key]) for key in columns), default=0)
            return [
                [value["time"][i], value["open"][i], value["high"][i],
                 value["low"][i], value["close"][i], value["vol"][i]]
                for i in range(size)
            ]
    raise ValueError(f"Unknown OURBIT response shape: {str(payload)[:500]}")


def number(value, default=0.0):
    try:
        result = float(value)
        return result if math.isfinite(result) else default
    except (TypeError, ValueError):
        return default


def get_any(row, keys, default=None):
    if isinstance(row, dict):
        for key in keys:
            if key in row and row[key] is not None:
                return row[key]
    return default


# OURBIT's contract/detail endpoint includes crypto, equities, ETFs, indices and commodities.
# Exclude categories that are not crypto while keeping crypto sector tags (DeFi, AI, meme, etc.).
NON_CRYPTO_CONCEPT_PREFIXES = (
    "ob_trade_zone_stock",
    "ob_trade_zone_etf",
    "ob_trade_zone_commodities",
    "ob_trade_zone_metals",
    "ob_trade_zone_energy",
    "ob_trade_zone_forex",
    "ob_trade_zone_industrials_energy",
    "ob_trade_zone_technology",
    "ob_trade_zone_semiconductors",
    "ob_trade_zone_consumer_healthcare",
    "ob_trade_zone_financial",
    "ob_trade_zone_hk_stocks",
    "ob_trade_zone_tw_stocks",
    "ob_trade_zone_indian_stocks",
    "ob_trade_zone_preipo",
    "ob_trade_zone_robinhood",
    "ob_trade_zone_private_technology",
)


def load_crypto_contracts():
    """Load active OURBIT USDT-settled perpetual crypto contracts from contract metadata."""
    rows = as_rows(api_get("/api/v1/contract/detail"))
    if not rows:
        raise ValueError("OURBIT contract/detail returned no contract rows; refusing to scan.")

    eligible = {}
    rejected_quote = 0
    rejected_state = 0
    rejected_category = 0
    for row in rows:
        symbol = str(get_any(row, ("symbol",), "")).upper().strip()
        quote = str(get_any(row, ("quoteCoin",), "")).upper().strip()
        settle = str(get_any(row, ("settleCoin",), "")).upper().strip()
        if not symbol or quote != "USDT" or settle != "USDT":
            rejected_quote += 1
            continue
        if number(get_any(row, ("state",), -1), -1) != 0 or bool(get_any(row, ("isHidden",), False)):
            rejected_state += 1
            continue
        concepts = get_any(row, ("conceptPlate",), []) or []
        if not isinstance(concepts, list):
            concepts = []
        if any(str(tag).lower().startswith(NON_CRYPTO_CONCEPT_PREFIXES) for tag in concepts):
            rejected_category += 1
            continue
        eligible[symbol] = row

    if not eligible:
        raise ValueError("No active crypto USDT-M contracts matched OURBIT contract metadata; refusing to scan.")

    logging.info(
        "OURBIT contract universe: total=%d, excluded_quote_or_settlement=%d, "
        "excluded_inactive_or_hidden=%d, excluded_non_crypto_categories=%d, crypto_candidates=%d.",
        len(rows), rejected_quote, rejected_state, rejected_category, len(eligible)
    )
    return eligible


def load_tickers():
    rows = as_rows(api_get("/api/v1/contract/ticker"))
    crypto_contracts = load_crypto_contracts()
    normalized = []
    matched_tickers = set()
    for row in rows:
        symbol = str(get_any(row, ("symbol", "contractCode", "contract_code"), "")).upper()
        if symbol not in crypto_contracts:
            continue
        last = number(get_any(row, ("last", "lastPrice", "last_price", "close")))
        if last <= 0:
            continue
        quote_volume = number(get_any(row, ("amount", "turnover", "quoteVolume", "quote_volume", "amount24")))
        normalized.append({"symbol": symbol, "last": last, "quote_volume": quote_volume})
        matched_tickers.add(symbol)

    if not normalized:
        raise ValueError("No crypto USDT-M contracts matched OURBIT ticker data; refusing to scan.")
    missing_tickers = len(crypto_contracts) - len(matched_tickers)
    logging.info(
        "OURBIT crypto ticker coverage: contract_candidates=%d, matched_with_price=%d, missing_or_invalid_ticker=%d.",
        len(crypto_contracts), len(matched_tickers), missing_tickers
    )
    normalized.sort(key=lambda item: item["quote_volume"], reverse=True)
    return normalized


def get_live_price(symbol):
    # Refresh the ticker snapshot only when a technical setup is found,
    # so the entry reference is current without making one request per contract.
    rows = as_rows(api_get("/api/v1/contract/ticker"))
    for row in rows:
        row_symbol = str(get_any(row, ("symbol", "contractCode", "contract_code"), "")).upper()
        if row_symbol == symbol:
            last = number(get_any(row, ("last", "lastPrice", "last_price", "close")))
            if last > 0:
                return last
            break
    raise ValueError(f"Could not retrieve a valid live OURBIT price for {symbol}")


def validate_signal_live_price(signal, live_price, max_drift_atr=None):
    """Reject alerts invalidated by price movement or a closed 4h setup window."""
    expiry_ms = int(number(signal.get("analysis_valid_until_ms"), 0))
    if expiry_ms and int(time.time() * 1000) >= expiry_ms:
        return False, "اعتبار ستاپ با بسته‌شدن کندل 4H تمام شده؛ تحلیل و قیمت ورود باید دوباره بررسی شود"
    side = str(signal.get("side", "")).upper()
    entry = number(signal.get("entry"))
    stop = number(signal.get("stop"))
    price = number(live_price)
    atr_value = number(signal.get("atr_15m"))
    if atr_value <= 0 and entry > 0:
        atr_value = number(signal.get("atr_pct")) * entry
    if side not in ("LONG", "SHORT") or min(entry, stop, price) <= 0:
        return False, "قیمت/جهت/حد ضرر نامعتبر است"
    if side == "LONG" and price <= stop:
        return False, f"قیمت زنده {price:.8g} به حد ضرر LONG ({stop:.8g}) رسیده یا از آن عبور کرده"
    if side == "SHORT" and price >= stop:
        return False, f"قیمت زنده {price:.8g} به حد ضرر SHORT ({stop:.8g}) رسیده یا از آن عبور کرده"
    limit = MAX_ENTRY_DRIFT_ATR if max_drift_atr is None else max(0.0, float(max_drift_atr))
    if atr_value > 0 and abs(price - entry) / atr_value > limit:
        drift = abs(price - entry) / atr_value
        return False, (
            f"قیمت پیش از ارسال {drift:.2f} ATR از ورود مرجع فاصله گرفته "
            f"(حد مجاز {limit:.2f} ATR)"
        )
    return True, None


def normalize_candle(row):
    if isinstance(row, list) and len(row) >= 6:
        return {
            "time": int(number(row[0])),
            "open": number(row[1]),
            "high": number(row[2]),
            "low": number(row[3]),
            "close": number(row[4]),
            "volume": number(row[5]),
        }
    if isinstance(row, dict):
        return {
            "time": int(number(get_any(row, ("time", "timestamp", "t", "id")))),
            "open": number(get_any(row, ("open", "o"))),
            "high": number(get_any(row, ("high", "h"))),
            "low": number(get_any(row, ("low", "l"))),
            "close": number(get_any(row, ("close", "c"))),
            "volume": number(get_any(row, ("volume", "vol", "v"))),
        }
    raise ValueError(f"Unknown candle row: {row}")


def valid_ohlcv_candle(candle):
    """Reject malformed OHLCV rows before they can distort indicators or outcomes."""
    try:
        timestamp = int(candle["time"])
        open_price = float(candle["open"])
        high = float(candle["high"])
        low = float(candle["low"])
        close = float(candle["close"])
        volume = float(candle["volume"])
    except (KeyError, TypeError, ValueError, OverflowError):
        return False
    values = (open_price, high, low, close, volume)
    if not all(math.isfinite(value) for value in values):
        return False
    return (
        timestamp > 0
        and min(open_price, high, low, close) > 0
        and volume >= 0
        and high >= max(open_price, close)
        and low <= min(open_price, close)
        and high >= low
    )


def clean_ohlcv_candles(candles):
    """Validate, de-duplicate by candle timestamp, and return chronological OHLCV rows."""
    by_timestamp = {}
    for candle in candles:
        if valid_ohlcv_candle(candle):
            by_timestamp[int(candle["time"])] = candle
    return [by_timestamp[timestamp] for timestamp in sorted(by_timestamp)]


def get_candles(symbol, interval, count):
    interval_ms = {"Min1": 60_000, "Min15": 15 * 60_000, "Min60": 60 * 60_000, "Hour4": 4 * 60 * 60_000}[interval]
    end_ms = int(time.time() * 1000)
    start_ms = end_ms - interval_ms * (count + 5)
    path = f"/api/v1/contract/kline/{quote(symbol, safe='')}"
    # Try the documented millisecond range first, then the endpoint's default
    # recent candles, then seconds-based timestamps for API variants.
    attempts = [
        {"interval": interval, "start": start_ms, "end": end_ms},
        {"interval": interval},
        {"interval": interval, "start": start_ms // 1000, "end": end_ms // 1000},
    ]
    rows = []
    last_shape = None
    for params in attempts:
        payload = api_get(path, params)
        try:
            rows = as_rows(payload)
        except ValueError as exc:
            last_shape = str(exc)
            continue
        if rows:
            break
    if not rows:
        raise ValueError(f"OURBIT returned no {interval} candles for {symbol}; response shape={last_shape or 'parallel arrays empty'}")
    candles = clean_ohlcv_candles(normalize_candle(row) for row in rows)
    # Drop the newest candle because it may still be forming.
    if len(candles) > 1:
        candles = candles[:-1]
    if len(candles) < min(count, 60):
        raise ValueError(f"Too few {interval} candles for {symbol}: {len(candles)}")
    return candles[-count:]


def ema(values, period):
    if len(values) < period:
        return float("nan")
    alpha = 2.0 / (period + 1.0)
    result = sum(values[:period]) / period
    for value in values[period:]:
        result = alpha * value + (1 - alpha) * result
    return result


def rsi(values, period=14):
    if len(values) <= period:
        return float("nan")
    gains, losses = [], []
    for previous, current in zip(values[:-1], values[1:]):
        change = current - previous
        gains.append(max(change, 0))
        losses.append(max(-change, 0))
    avg_gain = sum(gains[:period]) / period
    avg_loss = sum(losses[:period]) / period
    for gain, loss in zip(gains[period:], losses[period:]):
        avg_gain = (avg_gain * (period - 1) + gain) / period
        avg_loss = (avg_loss * (period - 1) + loss) / period
    if avg_loss == 0:
        return 100.0
    return 100 - 100 / (1 + avg_gain / avg_loss)


def atr(candles, period=14):
    trs = []
    for previous, current in zip(candles[:-1], candles[1:]):
        trs.append(max(
            current["high"] - current["low"],
            abs(current["high"] - previous["close"]),
            abs(current["low"] - previous["close"]),
        ))
    return sum(trs[-period:]) / min(period, len(trs)) if trs else 0.0



def adx(candles, period=14):
    if len(candles) < period * 2 + 1:
        return float("nan")
    plus_dm, minus_dm, tr_values = [], [], []
    for prev, cur in zip(candles[:-1], candles[1:]):
        up = cur["high"] - prev["high"]
        down = prev["low"] - cur["low"]
        plus_dm.append(up if up > down and up > 0 else 0.0)
        minus_dm.append(down if down > up and down > 0 else 0.0)
        tr_values.append(max(cur["high"] - cur["low"],
                             abs(cur["high"] - prev["close"]),
                             abs(cur["low"] - prev["close"])))
    dx = []
    for i in range(period, len(tr_values) + 1):
        tr_sum = sum(tr_values[i-period:i])
        if tr_sum <= 0:
            continue
        pdi = 100 * sum(plus_dm[i-period:i]) / tr_sum
        mdi = 100 * sum(minus_dm[i-period:i]) / tr_sum
        denom = pdi + mdi
        dx.append(100 * abs(pdi - mdi) / denom if denom else 0.0)
    return sum(dx[-period:]) / len(dx[-period:]) if dx else float("nan")


def rolling_vwap(candles):
    sample = candles[-48:]
    total_volume = sum(max(0.0, c["volume"]) for c in sample)
    if total_volume <= 0:
        return float("nan")
    return sum(((c["high"] + c["low"] + c["close"]) / 3) * c["volume"]
               for c in sample) / total_volume


def market_structure(candles):
    if len(candles) < 12:
        return "نامشخص"
    recent = candles[-6:]
    prior = candles[-12:-6]
    hh = max(c["high"] for c in recent) > max(c["high"] for c in prior)
    hl = min(c["low"] for c in recent) > min(c["low"] for c in prior)
    lh = max(c["high"] for c in recent) < max(c["high"] for c in prior)
    ll = min(c["low"] for c in recent) < min(c["low"] for c in prior)
    if hh and hl:
        return "سقف و کف بالاتر"
    if lh and ll:
        return "سقف و کف پایین‌تر"
    return "ترکیبی/رنج"




def dow_theory_trend(candles):
    """Classify Dow-style trend from confirmed swing highs and lows."""
    if len(candles) < 15:
        return "نامشخص"
    sample = candles[-100:]
    swing_highs, swing_lows = [], []
    for i in range(2, len(sample) - 2):
        high, low = sample[i]["high"], sample[i]["low"]
        neighbors = sample[i-2:i] + sample[i+1:i+3]
        if high > max(x["high"] for x in neighbors):
            swing_highs.append(high)
        if low < min(x["low"] for x in neighbors):
            swing_lows.append(low)
    if len(swing_highs) < 2 or len(swing_lows) < 2:
        return "نامشخص"
    hh = swing_highs[-1] > swing_highs[-2]
    hl = swing_lows[-1] > swing_lows[-2]
    lh = swing_highs[-1] < swing_highs[-2]
    ll = swing_lows[-1] < swing_lows[-2]
    if hh and hl:
        return "صعودی (HH/HL)"
    if lh and ll:
        return "نزولی (LH/LL)"
    return "ترکیبی/درحال‌تغییر"


def dow_score(side, dow_15m, dow_1h, dow_4h):
    """Soft multi-timeframe Dow scoring; opposing short-term trends matter more."""
    aligned = "صعودی" if side == "LONG" else "نزولی"
    score, notes = 0, []
    settings = (
        # The nearest timeframe carries the strongest weight; higher timeframes
        # remain meaningful but should not dominate a fresh 15m setup.
        ("15m", dow_15m, 8, 10),
        ("1h", dow_1h, 6, 8),
        ("4h", dow_4h, 5, 4),
    )
    for timeframe, trend, reward, penalty in settings:
        if trend.startswith(aligned):
            score += reward
            notes.append(f"داو {timeframe} هم‌جهت")
        elif trend.startswith("صعودی") or trend.startswith("نزولی"):
            score -= penalty
            notes.append(f"داو {timeframe} مخالف")
    return score, notes


def support_resistance_analysis(candles, price, atr_value):
    """Identify clustered pivot zones, close-confirmed breaks and post-break retests."""
    empty = {"support": None, "resistance": None, "support_touches": 0,
             "resistance_touches": 0, "breakout": "بدون شکست معتبر",
             "break_level": None, "retest": "بدون بازآزمایی",
             "long_points": 0, "short_points": 0}
    if len(candles) < 30 or atr_value <= 0 or price <= 0:
        return empty
    sample = candles[-120:]
    pivots = {"S": [], "R": []}
    for i in range(2, len(sample) - 5):
        neighbors = sample[i-2:i] + sample[i+1:i+3]
        if sample[i]["low"] < min(x["low"] for x in neighbors):
            pivots["S"].append(sample[i]["low"])
        if sample[i]["high"] > max(x["high"] for x in neighbors):
            pivots["R"].append(sample[i]["high"])
    tolerance = 0.35 * atr_value
    def cluster(values):
        groups = []
        for value in sorted(values):
            if not groups or value - sum(groups[-1]) / len(groups[-1]) > tolerance:
                groups.append([value])
            else:
                groups[-1].append(value)
        result = []
        recent_candles = sample[-60:]
        for group in groups:
            level = sum(group) / len(group)
            touches = 0
            in_touch_episode = False
            last_touch_index = None
            for index, candle in enumerate(recent_candles):
                intersects_zone = (
                    candle["low"] <= level + tolerance
                    and candle["high"] >= level - tolerance
                )
                if intersects_zone:
                    # Consecutive candles in one visit count once. Require a
                    # three-candle separation before counting a fresh retest.
                    if (not in_touch_episode
                            and (last_touch_index is None or index - last_touch_index >= 3)):
                        touches += 1
                        last_touch_index = index
                    in_touch_episode = True
                else:
                    in_touch_episode = False
            result.append((level, touches))
        return result
    support_zones = [(v, n) for v, n in cluster(pivots["S"]) if v < price]
    resistance_zones = [(v, n) for v, n in cluster(pivots["R"]) if v > price]
    support, support_touches = max(support_zones, key=lambda x: x[0]) if support_zones else (None, 0)
    resistance, resistance_touches = min(resistance_zones, key=lambda x: x[0]) if resistance_zones else (None, 0)
    buffer = 0.15 * atr_value
    breakout, retest = "بدون شکست معتبر", "بدون بازآزمایی"
    break_level = None
    long_points = short_points = 0
    recent = sample[-6:]
    for kind, levels in (("R", cluster(pivots["R"])), ("S", cluster(pivots["S"]))):
        for level, _ in levels:
            cross_index = None
            for j in range(1, len(recent)):
                before, after = recent[j-1], recent[j]
                crossed = (before["close"] <= level + buffer and after["close"] > level + buffer) if kind == "R" else (before["close"] >= level - buffer and after["close"] < level - buffer)
                if crossed:
                    cross_index = j
            if cross_index is None:
                continue
            if kind == "R":
                break_level = level
                if recent[-1]["close"] < level - buffer:
                    breakout = "شکست ناموفق مقاومت (بازگشت زیر سطح)"
                    retest = "بازگشت به زیر سطح شکست"
                    long_points = min(long_points, 0) - 8
                    continue
                post_cross = recent[cross_index:]
                confirmed_retest = False
                for candle in post_cross[1:]:
                    if candle["low"] <= level + buffer and candle["close"] > level:
                        retest = "پولبک موفق به مقاومت شکسته‌شده"
                        long_points = max(long_points, 12)
                        confirmed_retest = True
                        break
                if confirmed_retest:
                    breakout = "شکست مقاومت با تثبیت کندلی"
                elif len(post_cross) >= 2 and all(
                    candle["close"] > level + buffer for candle in post_cross[-2:]
                ):
                    breakout = "شکست مقاومت با تثبیت دوکندلی"
                    long_points = max(long_points, 10)
                elif len(post_cross) == 1:
                    # Do not publish a signal on the first breakout close.
                    # Wait for a second completed 15m candle or a successful retest.
                    breakout = "شکست اولیه مقاومت؛ در انتظار کندل تأیید"
                    long_points = max(long_points, 2)
                else:
                    breakout = "شکست مقاومت با تثبیت کندلی"
                    long_points = max(long_points, 6)
            else:
                break_level = level
                if recent[-1]["close"] > level + buffer:
                    breakout = "شکست ناموفق حمایت (بازگشت بالای سطح)"
                    retest = "بازگشت به بالای سطح شکست"
                    short_points = min(short_points, 0) - 8
                    continue
                post_cross = recent[cross_index:]
                confirmed_retest = False
                for candle in post_cross[1:]:
                    if candle["high"] >= level - buffer and candle["close"] < level:
                        retest = "پولبک موفق به حمایت شکسته‌شده"
                        short_points = max(short_points, 12)
                        confirmed_retest = True
                        break
                if confirmed_retest:
                    breakout = "شکست حمایت با تثبیت کندلی"
                elif len(post_cross) >= 2 and all(
                    candle["close"] < level - buffer for candle in post_cross[-2:]
                ):
                    breakout = "شکست حمایت با تثبیت دوکندلی"
                    short_points = max(short_points, 10)
                elif len(post_cross) == 1:
                    breakout = "شکست اولیه حمایت؛ در انتظار کندل تأیید"
                    short_points = max(short_points, 2)
                else:
                    breakout = "شکست حمایت با تثبیت کندلی"
                    short_points = max(short_points, 6)
    if breakout == "بدون شکست معتبر":
        # Wick-only penetration followed by a close back inside the old range is a failed break.
        for level, _ in cluster(pivots["R"]):
            if any(x["high"] > level + buffer and x["close"] <= level for x in recent[-3:]):
                breakout = "شکست جعلی مقاومت (سایه و برگشت)"
                break_level = level
                long_points -= 4
                break
        if breakout == "بدون شکست معتبر":
            for level, _ in cluster(pivots["S"]):
                if any(x["low"] < level - buffer and x["close"] >= level for x in recent[-3:]):
                    breakout = "شکست جعلی حمایت (سایه و برگشت)"
                    break_level = level
                    short_points -= 4
                    break
    if support is not None and abs(price - support) <= 0.75 * atr_value:
        long_points += 2
    if resistance is not None and abs(resistance - price) <= 0.75 * atr_value:
        short_points += 2
    return {"support": support, "resistance": resistance,
            "support_touches": support_touches, "resistance_touches": resistance_touches,
            "breakout": breakout, "break_level": break_level,
            "retest": retest, "long_points": long_points, "short_points": short_points}



def count_independent_level_touches(candles, level, tolerance, lookback=80):
    """Count separated visits to a price zone, not every candle inside one visit."""
    recent = list(candles or [])[-max(1, int(lookback)):]
    touches = 0
    in_episode = False
    last_touch_index = None
    for index, candle in enumerate(recent):
        intersects = (
            number(candle.get("low")) <= level + tolerance
            and number(candle.get("high")) >= level - tolerance
        )
        if intersects:
            if (not in_episode and
                    (last_touch_index is None or index - last_touch_index >= 3)):
                touches += 1
                last_touch_index = index
            in_episode = True
        else:
            in_episode = False
    return touches


def support_resistance_entry_gate(side, entry, atr_values, sr_by_timeframe):
    """Block entries directly into strong opposing S/R zones; penalize nearby obstacles."""
    side = str(side or "").upper()
    if side not in ("LONG", "SHORT") or entry <= 0:
        return False, "جهت یا قیمت ورود برای بررسی حمایت/مقاومت نامعتبر است", 0, None

    level_key = "resistance" if side == "LONG" else "support"
    touches_key = "resistance_touches" if side == "LONG" else "support_touches"
    fakeout_phrase = "شکست جعلی مقاومت" if side == "LONG" else "شکست جعلی حمایت"
    hard_limits = {"15m": 0.12, "1h": 0.18, "4h": 0.20}
    strong_limits = {"15m": 0.20, "1h": 0.25, "4h": 0.28}
    soft_limits = {"15m": 0.55, "1h": 0.45, "4h": 0.35}
    penalty_by_tf = {"15m": 6, "1h": 9, "4h": 10}
    obstacles = []
    higher_tf_fakeout_penalty = 0
    higher_tf_fakeout_reason = None

    for timeframe in ("15m", "1h", "4h"):
        data = (sr_by_timeframe or {}).get(timeframe) or {}
        breakout = str(data.get("breakout", ""))
        if fakeout_phrase in breakout:
            if timeframe in ("15m", "1h"):
                return (
                    False,
                    f"شکست جعلی {('مقاومت' if side == 'LONG' else 'حمایت')} در {timeframe}؛ "
                    "ورود هم‌جهت تا تشکیل ساختار تازه متوقف شد",
                    0,
                    {"timeframe": timeframe, "breakout": breakout},
                )
            higher_tf_fakeout_penalty = 8
            higher_tf_fakeout_reason = (
                f"شکست جعلی {('مقاومت' if side == 'LONG' else 'حمایت')} در 4h؛ "
                "امتیاز سیگنال 8 واحد کاهش یافت"
            )
        level = number(data.get(level_key), float("nan"))
        atr_value = number((atr_values or {}).get(timeframe))
        if not math.isfinite(level) or level <= 0 or atr_value <= 0:
            continue
        distance = level - entry if side == "LONG" else entry - level
        if distance <= 0:
            continue
        normalized = distance / atr_value
        touches = int(number(data.get(touches_key), 0))
        obstacle = {
            "timeframe": timeframe,
            "level": level,
            "distance": distance,
            "distance_atr": normalized,
            "touches": touches,
        }
        obstacles.append(obstacle)

        if normalized <= hard_limits[timeframe]:
            return (
                False,
                f"ورود {side} بیش از حد به {('مقاومت' if side == 'LONG' else 'حمایت')} "
                f"{timeframe} نزدیک است ({normalized:.2f} ATR)",
                0,
                obstacle,
            )
        if touches >= 2 and normalized <= strong_limits[timeframe]:
            return (
                False,
                f"مانع معتبر {('مقاومت' if side == 'LONG' else 'حمایت')} در {timeframe} "
                f"با {touches} برخورد مستقل فقط {normalized:.2f} ATR جلوتر است",
                0,
                obstacle,
            )

    if not obstacles:
        return True, higher_tf_fakeout_reason, higher_tf_fakeout_penalty, None

    nearby = [
        item for item in obstacles
        if item["touches"] >= 2
        and item["distance_atr"] <= soft_limits[item["timeframe"]]
    ]
    if nearby:
        nearest = min(nearby, key=lambda item: (
            item["distance_atr"] / (1.0 + min(item["touches"], 5) * 0.15)
        ))
        penalty = min(18, penalty_by_tf[nearest["timeframe"]] + higher_tf_fakeout_penalty)
        label = "مقاومت" if side == "LONG" else "حمایت"
        reason = (
            f"مانع {label} نزدیک در {nearest['timeframe']}؛ "
            f"{nearest['distance_atr']:.2f} ATR فاصله و {nearest['touches']} برخورد؛ "
            f"کاهش {penalty_by_tf[nearest['timeframe']]} امتیاز"
        )
        if higher_tf_fakeout_reason:
            reason += "؛ " + higher_tf_fakeout_reason
        return True, reason, penalty, nearest
    return True, higher_tf_fakeout_reason, higher_tf_fakeout_penalty, min(
        obstacles, key=lambda item: item["distance_atr"]
    )


def structure_aware_stop(m15_candles, h1_candles, entry, side, atr_15m, atr_1h):
    """Use confirmed 15m/1h pivots and a wider volatility floor for stop placement."""
    if entry <= 0:
        return 0.0, "Invalid entry"

    valid_atrs = [x for x in (atr_15m, atr_1h) if x and x > 0]
    if not valid_atrs:
        return (entry * 0.985 if side == "LONG" else
                entry * 1.015), "Fallback 1.5% (ATR unavailable)"

    # Keep stops clear of ordinary 15m noise while respecting broader 1h volatility.
    minimum_distance = max(
        2.5 * (atr_15m if atr_15m > 0 else 0.0),
        0.75 * (atr_1h if atr_1h > 0 else 0.0),
        entry * 0.005
    )
    buffer = max(
        0.35 * (atr_15m if atr_15m > 0 else 0.0),
        0.12 * (atr_1h if atr_1h > 0 else 0.0)
    )

    def confirmed_pivots(candles):
        sample = candles[-100:]
        highs, lows = [], []
        # Five-candle pivots; the two newest candles are excluded from confirmation.
        for i in range(2, len(sample) - 2):
            neighbors = sample[i-2:i] + sample[i+1:i+3]
            if sample[i]["high"] > max(x["high"] for x in neighbors):
                highs.append(sample[i]["high"])
            if sample[i]["low"] < min(x["low"] for x in neighbors):
                lows.append(sample[i]["low"])
        return highs, lows

    candidates = []
    for timeframe, candles in (("15m", m15_candles), ("1h", h1_candles)):
        highs, lows = confirmed_pivots(candles)
        levels = [x for x in (lows if side == "LONG" else highs)
                  if (x < entry if side == "LONG" else x > entry)]
        for level in levels:
            stop = level - buffer if side == "LONG" else level + buffer
            distance = abs(entry - stop)
            if distance >= minimum_distance:
                candidates.append((distance, stop, timeframe))

    if candidates:
        # Select the nearest confirmed structure that still clears the volatility floor.
        _, stop, timeframe = min(candidates, key=lambda item: item[0])
        pivot_type = "swing low" if side == "LONG" else "swing high"
        return stop, f"{timeframe} {pivot_type} + volatility buffer; min {minimum_distance:.8g}"

    # No confirmed pivot has enough clearance: use the wider ATR-derived floor.
    stop = entry - minimum_distance if side == "LONG" else entry + minimum_distance
    return stop, f"ATR floor fallback ({minimum_distance:.8g} distance)"


def structure_aware_targets(m15_candles, h1_candles, h4_candles, entry, side, risk, atr_15m, atr_1h, atr_4h):
    """Choose targets from the nearest confirmed support/resistance across 15m, 1h and 4h."""
    direction = 1 if side == "LONG" else -1
    fallback1 = entry + direction * 1.5 * risk
    fallback2 = entry + direction * 2.5 * risk
    if risk <= 0 or entry <= 0:
        return fallback1, fallback2, "ATR/R fallback (invalid risk or entry)"

    # Prefer at least 1.2R, but retain nearer obstacles in the analysis.
    # A level below 0.8R is too close for a realistic first target.
    tp1_cap = 1.5 * risk
    tp2_cap = 2.5 * risk
    candidates = []

    for timeframe, candles, atr_value in (
        ("15m", m15_candles, atr_15m),
        ("1h", h1_candles, atr_1h),
        ("4h", h4_candles, atr_4h),
    ):
        if not candles or len(candles) < 12 or atr_value <= 0:
            continue
        sample = candles[-120:]
        buffer = max(0.15 * atr_value, entry * 0.0003)
        tolerance = max(0.25 * atr_value, entry * 0.0005)
        for i in range(2, len(sample) - 2):
            neighbors = sample[i-2:i] + sample[i+1:i+3]
            level = (sample[i]["high"] if side == "LONG" else sample[i]["low"])
            is_pivot = (
                level >= max(x["high"] for x in neighbors + [sample[i]]) if side == "LONG"
                else level <= min(x["low"] for x in neighbors + [sample[i]])
            )
            if not is_pivot:
                continue
            if direction * (level - entry) <= 0:
                continue

            # Count independent candle interactions with the pivot zone.
            touches = count_independent_level_touches(sample, level, tolerance, lookback=80)
            target_before_level = level - direction * buffer
            distance = direction * (target_before_level - entry)
            # Keep even nearby opposing pivots: they are obstacles to realistic
            # profit-taking and must not disappear merely because they are <1.2R away.
            candidates.append({
                "distance": distance,
                "target": target_before_level,
                "timeframe": timeframe,
                "touches": touches,
            })

    # Merge nearly identical levels seen on multiple timeframes.
    candidates.sort(key=lambda x: (x["distance"], -x["touches"]))
    unique = []
    for candidate in candidates:
        merge_tolerance = max(entry * 0.001, 0.10 * risk)
        if any(abs(candidate["target"] - item["target"]) <= merge_tolerance for item in unique):
            continue
        unique.append(candidate)

    if not unique:
        return fallback1, fallback2, "ATR/R fallback (no valid 15m/1h/4h structure)"

    # A nearby opposing pivot is a real obstacle, not a level to ignore.
    # Below MIN_TP1_R there is insufficient clear room for a sensible first target.
    nearest = unique[0]
    if nearest["distance"] < MIN_TP1_R * risk:
        return (
            fallback1, fallback2,
            f"مانع ساختاری بسیار نزدیک در {nearest['timeframe']}؛ فضای آزاد تا مانع کمتر از {MIN_TP1_R:.2f}R"
        )

    tp1_distance = min(nearest["distance"], tp1_cap)
    tp1 = entry + direction * tp1_distance
    tp1_source = nearest["timeframe"]
    tp1_label = (
        f"TP1 ساختاری از {tp1_source}"
        if nearest["distance"] <= tp1_cap
        else f"TP1 جایگزین 1.5R پیش از مانع ساختاری {tp1_source}"
    )
    near_obstacle = nearest["distance"] < 1.2 * risk

    # Prefer the next structural level. Never fall back through a nearer obstacle
    # merely because it is less than 0.5R beyond TP1.
    tp2_min_distance = tp1_distance + 0.5 * risk
    farther = [x for x in unique[1:] if x["distance"] >= tp2_min_distance]
    closer_farther = [
        x for x in unique[1:]
        if tp1_distance + 0.05 * risk < x["distance"] < tp2_min_distance
    ]
    if farther:
        second = farther[0]
        tp2_distance = min(second["distance"], tp2_cap)
        tp2 = entry + direction * tp2_distance
        tp2_source = second["timeframe"]
        basis = (
            f"{tp1_label}؛ TP2 ساختاری از {tp2_source} "
            f"(با سقف 1.5R/2.5R)"
        )
    elif closer_farther:
        second = closer_farther[0]
        tp2 = entry + direction * min(second["distance"], tp2_cap)
        basis = (
            f"{tp1_label}؛ TP2 پیش از مانع بعدی {second['timeframe']} "
            "(فاصله اهداف کمتر از 0.5R است)"
        )
    else:
        tp2 = fallback2
        basis = f"{tp1_label}؛ TP2 جایگزین 2.5R (سطح بعدی معتبر پیدا نشد)"
    if near_obstacle:
        basis += "؛ مانع نزدیک، TP1 زیر 1.2R"

    # Guard against rounding or malformed levels that invert the target order.
    if direction * (tp2 - tp1) < 0.5 * risk:
        tp2 = fallback2
        basis = f"{tp1_label}؛ TP2 جایگزین 2.5R"

    # Preserve the quality warning even if the TP2 fallback guard rewrites the basis.
    if near_obstacle and "مانع نزدیک" not in basis:
        basis += "؛ مانع نزدیک، TP1 زیر 1.2R"

    return tp1, tp2, basis

def optional_market_data(symbol):
    result = {"depth_imbalance": None, "trade_imbalance": None, "funding_rate": None}
    # Public OURBIT contract endpoints listed in its V1 API collection.
    try:
        payload = api_get(f"/api/v1/contract/depth_commits/{quote(symbol, safe='')}/20")
        data = unwrap(payload)
        if isinstance(data, dict):
            bids = get_any(data, ("bids", "bid", "buy"))
            asks = get_any(data, ("asks", "ask", "sell"))
            def depth_qty(levels):
                total = 0.0
                if isinstance(levels, list):
                    for level in levels[:20]:
                        if isinstance(level, dict):
                            total += number(get_any(level, ("quantity", "qty", "vol", "amount", "size")))
                        elif isinstance(level, (list, tuple)) and len(level) >= 2:
                            total += number(level[1])
                return total
            bid_qty, ask_qty = depth_qty(bids), depth_qty(asks)
            if bid_qty + ask_qty > 0:
                result["depth_imbalance"] = (bid_qty - ask_qty) / (bid_qty + ask_qty)
    except Exception as exc:
        logging.info("%s depth data unavailable: %s", symbol, exc)

    try:
        payload = api_get(f"/api/v1/contract/deals/{quote(symbol, safe='')}")
        rows = as_rows(payload)
        buy_qty = sell_qty = 0.0
        for row in rows[-100:]:
            side = str(get_any(row, ("trade_type", "side", "direction", "type"), "")).upper()
            qty = number(get_any(row, ("trade_quantity", "quantity", "qty", "vol", "amount")))
            if side in ("BID", "BUY", "B"):
                buy_qty += qty
            elif side in ("ASK", "SELL", "S"):
                sell_qty += qty
        if buy_qty + sell_qty > 0:
            result["trade_imbalance"] = (buy_qty - sell_qty) / (buy_qty + sell_qty)
    except Exception as exc:
        logging.info("%s trade-flow data unavailable: %s", symbol, exc)

    try:
        payload = api_get("/api/v1/contract/funding_rate/history", {
            "symbol": symbol, "page_num": 1, "page_size": 5
        })
        rows = as_rows(payload)
        rates = [number(get_any(row, ("funding_rate", "fundingRate", "rate", "settle_rate")))
                 for row in rows if isinstance(row, dict)]
        if rates:
            result["funding_rate"] = rates[0]
    except Exception as exc:
        logging.info("%s funding data unavailable: %s", symbol, exc)
    return result


BTC_BIAS_CACHE = None


def btc_market_bias():
    global BTC_BIAS_CACHE
    if BTC_BIAS_CACHE is not None:
        return BTC_BIAS_CACHE
    try:
        candles = get_candles("BTC_USDT", "Hour4", 220)
        closes = [c["close"] for c in candles]
        fast, slow = ema(closes, 50), ema(closes, 200)
        if closes[-1] > fast > slow:
            BTC_BIAS_CACHE = "صعودی"
        elif closes[-1] < fast < slow:
            BTC_BIAS_CACHE = "نزولی"
        else:
            BTC_BIAS_CACHE = "خنثی"
    except Exception as exc:
        logging.info("BTC context unavailable: %s", exc)
        BTC_BIAS_CACHE = "ناموجود"
    return BTC_BIAS_CACHE




def btc_countertrend_gate(side, btc_bias, structure, long_reclaim, short_reclaim,
                          dow_15m, dow_1h, sr_15m, dow_4h=""):
    """Apply mirrored confirmation rules when an altcoin setup opposes BTC 4h bias."""
    breakout = sr_15m.get("breakout", "")
    retest = sr_15m.get("retest", "")

    if side == "LONG" and btc_bias == "نزولی":
        # A confirmed bullish 4h altcoin trend is allowed to lead a weak BTC
        # backdrop. The downstream 1h/4h, structure, S/R, RR and risk gates
        # remain active; this is not a blanket countertrend bypass.
        altcoin_4h_aligned = str(dow_4h).startswith("صعودی")
        if (altcoin_4h_aligned and str(dow_15m).startswith("صعودی")
                and structure != "سقف و کف پایین‌تر"):
            return True, "LONG با روند صعودی مستقل 4h و 15m؛ BTC نزولی به‌عنوان ریسک زمینه‌ای ثبت شد"
        confirmed_retest = (
            "مقاومت" in breakout
            and "پولبک موفق" in retest
            and sr_15m.get("long_points", 0) >= 12
        )
        # Keep the BTC countertrend requirement tied to a confirmed 15m
        # resistance break-and-retest. Do not duplicate the 1h Dow requirement
        # here: higher_timeframe_direction_gate applies it only when the
        # altcoin's own 4h trend is actually opposed. This preserves valid
        # early reversals when 1h is mixed but 4h is not bearish.
        # EMA20 reclaim remains an alternate trigger and needs bullish 1h Dow.
        aligned_reclaim = (
            long_reclaim
            and structure != "سقف و کف پایین‌تر"
            and dow_1h.startswith("صعودی")
        )
        if not (confirmed_retest or aligned_reclaim):
            return False, "LONG مخالف BTC نزولی نیازمند پولبک معتبر مقاومت یا reclaim با تأیید روند 1h است"

    if side == "SHORT" and btc_bias == "صعودی":
        confirmed_retest = (
            "حمایت" in breakout
            and "پولبک موفق" in retest
            and sr_15m.get("short_points", 0) >= 12
        )
        aligned_reclaim = (
            short_reclaim
            and structure != "سقف و کف بالاتر"
            and dow_15m.startswith("نزولی")
            and dow_1h.startswith("نزولی")
        )
        if not (confirmed_retest or aligned_reclaim):
            return False, "SHORT مخالف BTC صعودی بدون retest/reclaim تأییدشده"

    return True, None



def long_reclaim_confirmation(current, ema_value, atr_value, bullish_close_strength):
    """Recognize a controlled bullish EMA20 retest without requiring a near-perfect wick touch."""
    return (
        atr_value > 0
        and current["close"] > current["open"]
        and current["close"] > ema_value
        and current["low"] <= ema_value + 0.35 * atr_value
        and bullish_close_strength >= 0.55
    )


def short_bottom_reversal_guard(candles, atr_value, entry, sr_by_timeframe,
                                average_volume, volume_multiplier=1.15,
                                max_support_distance_atr=0.55):
    """Flag SHORT entries exposed to a nearby support plus confirmed bullish pressure.

    This is intentionally a conjunction, not a blanket support-distance veto:
    a nearby support alone does not block a SHORT. A clear bullish impulse or
    two-candle recovery with meaningful volume is also required.
    """
    if not candles or len(candles) < 3 or atr_value <= 0 or entry <= 0:
        return False, None

    supports = []
    for timeframe, details in (sr_by_timeframe or {}).items():
        if not isinstance(details, dict):
            continue
        level = number(details.get("support"), float("nan"))
        if math.isfinite(level) and 0 < level < entry:
            distance_atr = (entry - level) / atr_value
            if distance_atr <= max_support_distance_atr:
                supports.append((distance_atr, timeframe, level))
    if not supports:
        return False, None

    recent = candles[-3:]
    previous, current = recent[-2], recent[-1]
    candle_range = max(number(current.get("high")) - number(current.get("low")), 1e-12)
    body_ratio = abs(number(current.get("close")) - number(current.get("open"))) / candle_range
    close_strength = (number(current.get("close")) - number(current.get("low"))) / candle_range
    volume = number(current.get("volume"))
    avg_volume = number(average_volume)
    bullish_impulse = (
        number(current.get("close")) > number(current.get("open"))
        and body_ratio >= 0.55
        and close_strength >= 0.72
        and number(current.get("close")) > number(previous.get("high"))
        and avg_volume > 0
        and volume >= avg_volume * volume_multiplier
    )
    prior = recent[-3]
    two_candle_recovery = (
        number(previous.get("close")) > number(previous.get("open"))
        and number(current.get("close")) > number(current.get("open"))
        and number(current.get("close")) > number(previous.get("close"))
        and number(current.get("low")) > number(previous.get("low"))
        and number(current.get("close")) > number(prior.get("open"))
        and avg_volume > 0
        and volume >= avg_volume
    )
    if not (bullish_impulse or two_candle_recovery):
        return False, None

    distance_atr, timeframe, level = min(supports, key=lambda item: item[0])
    pattern = "کندل صعودی پرقدرت با حجم بالا" if bullish_impulse else "بازیابی صعودی دوکندلی"
    return True, (
        f"SHORT متوقف شد: {pattern} نزدیک حمایت {timeframe} "
        f"({level:.8g}؛ فاصله {distance_atr:.2f} ATR)"
    )


def short_validation_gate(entry, vwap_value, adx_value, rsi_value,
                            btc_bias, dow_15m, dow_1h, dow_4h,
                            sr_15m, short_reclaim, volume_ok,
                            bearish_close_strength, structure="نامشخص",
                            regime="unknown", relative_volume=None):
    """Validate SHORT setups without requiring a rare S/R retest for every continuation."""
    breakout = str(sr_15m.get("breakout", ""))
    retest = str(sr_15m.get("retest", ""))
    confirmed_retest = (
        "حمایت" in breakout
        and "پولبک موفق" in retest
        and number(sr_15m.get("short_points"), 0) >= 10
    )
    # A decisive bearish close below the prior candle/EMA is also a valid
    # continuation trigger. Requiring a completed S/R retest had suppressed
    # nearly every otherwise-valid breakdown setup.
    confirmed_rejection = (
        str(dow_15m).startswith("نزولی")
        and number(bearish_close_strength) >= 0.60
    )
    confirmed_ema_rejection = bool(short_reclaim) and number(bearish_close_strength) >= 0.52

    # A confirmed support-break/retest is itself a valid 15m trigger even
    # when the Dow label has not yet flipped bearish. A neutral 15m label may
    # also pass on a decisive bearish close, but a clearly bullish 15m structure
    # still requires the stronger EMA rejection and is not waived here.
    neutral_15m_strong_close = (
        not str(dow_15m).startswith("صعودی")
        and number(bearish_close_strength) >= 0.65
    )
    if not (
        str(dow_15m).startswith("نزولی")
        or confirmed_ema_rejection
        # A completed support-break/retest is stronger evidence than a lagging
        # 15m Dow label, but the 1h/4h and structure checks below still apply.
        or confirmed_retest
        or neutral_15m_strong_close
    ):
        return False, "SHORT نیازمند ساختار نزولی 15m، شکست و پولبک حمایت، یا کندل نزولی قوی است"
    if not (str(dow_1h).startswith("نزولی") or str(dow_4h).startswith("نزولی")):
        return False, "SHORT نیازمند تأیید نزولی حداقل یکی از تایم‌فریم‌های 1h یا 4h است"
    if structure == "سقف و کف بالاتر" and not confirmed_retest:
        return False, "SHORT در برابر ساختار HH/HL بدون شکست و پولبک معتبر رد شد"
    if not 30 <= number(rsi_value, -1) <= 68:
        return False, "SHORT خارج از محدوده RSI تأییدی 30 تا 68 است"
    if not math.isfinite(number(adx_value, float("nan"))) or number(adx_value) < 12:
        return False, "قدرت روند برای SHORT کافی نیست (ADX کمتر از 12)"
    if entry <= 0 or not math.isfinite(number(vwap_value, float("nan"))):
        return False, "داده قیمت یا VWAP برای SHORT معتبر نیست"
    if entry >= vwap_value and not confirmed_retest:
        return False, "SHORT بالای VWAP فقط با شکست حمایت و پولبک معتبر مجاز است"
    if not volume_ok:
        return False, "حجم کندل تأییدکننده برای SHORT کافی نیست"

    # Recent OURBIT signal-path losses exposed two recurring weak SHORT cases:
    # low-volume breaks without a 15m retest, and range/low-ADX breaks without
    # a retest. Keep both directions enabled, but require the missing evidence
    # before publishing these specific SHORT patterns.
    relative = number(relative_volume, float("nan"))
    if math.isfinite(relative) and relative < 0.90 and not confirmed_retest:
        return False, (
            f"SHORT با حجم نسبی {relative:.2f}x و بدون پولبک 15m معتبر رد شد"
        )
    if (str(regime) == "ranging" and number(adx_value, 0.0) < 18
            and not confirmed_retest):
        return False, (
            "SHORT در رژیم رنج با ADX زیر 18 و بدون پولبک معتبر 15m رد شد"
        )

    if not (confirmed_retest or confirmed_rejection or confirmed_ema_rejection
            or neutral_15m_strong_close):
        return False, "SHORT بدون trigger نزولی، پولبک یا rejection معتبر رد شد"

    if str(btc_bias).startswith("صعودی") and not (confirmed_retest or confirmed_ema_rejection):
        return False, "SHORT خلاف جهت BTC صعودی بدون trigger اختصاصی معتبر رد شد"

    return True, "SHORT از اعتبارسنجی متعادل ساختار، تایم‌فریم، VWAP، RSI، ADX و trigger/rejection عبور کرد"


def higher_timeframe_break_conflict_gate(side, dow_15m, dow_1h, btc_bias, sr_1h):
    """Reject a 15m countertrend trigger when 1h structure and market context confirm the opposite move.

    The rule is deliberately mirrored for LONG and SHORT. A single opposing
    1h break is a warning; it becomes a hard veto only when 15m Dow and BTC
    also point against the candidate. This avoids over-filtering early reversals.
    """
    side = str(side).upper()
    opposing_break_word = "حمایت" if side == "LONG" else "مقاومت"
    opposing_trend = "نزولی" if side == "LONG" else "صعودی"
    breakout = str((sr_1h or {}).get("breakout", ""))
    retest = str((sr_1h or {}).get("retest", ""))
    confirmed_opposing_1h_break = (
        opposing_break_word in breakout
        and "شکست جعلی" not in breakout
        and "پولبک موفق" in retest
    )
    dow_15m_opposed = str(dow_15m).startswith(opposing_trend)
    dow_1h_opposed = str(dow_1h).startswith(opposing_trend)
    btc_opposed = str(btc_bias).startswith(opposing_trend)

    if confirmed_opposing_1h_break and (
        (dow_15m_opposed and btc_opposed) or
        (dow_15m_opposed and dow_1h_opposed) or
        (btc_opposed and dow_1h_opposed)
    ):
        return False, (
            f"{side} رد شد: شکست و پولبک معتبر 1h، همراه با تأیید مخالف "
            "داو 15m/1h یا جهت BTC؛ پولبک 15m به‌تنهایی برای نقض این تعارض کافی نیست"
        )
    return True, None


def quality_score_is_sendable(score, minimum=None):
    """Keep obviously weak alerts out while leaving the scanner active."""
    floor = MIN_SIGNAL_QUALITY if minimum is None else int(minimum)
    return int(round(number(score, -1))) >= max(0, min(100, floor))



def weighted_reward_risk(tp1_r, tp2_r, entry, risk, cost_rate=None):
    """50/50 target-path reward/risk estimate, net of estimated round-trip costs."""
    entry, risk = number(entry), number(risk)
    if risk <= 0 or entry <= 0:
        return None
    cost_rate = EST_ROUND_TRIP_COST if cost_rate is None else max(0.0, number(cost_rate))
    return round(0.5 * number(tp1_r) + 0.5 * number(tp2_r) - entry * cost_rate / risk, 4)


def quality_grade(score, weighted_rr):
    """Descriptive A/B/C tier; it is not a win probability or an extra direction filter."""
    score, rr = max(0.0, min(100.0, number(score))), number(weighted_rr, 0.0)
    if score >= 85 and rr >= 1.5:
        return "A", "عالی"
    if score >= 70 and rr >= 1.0:
        return "B", "خوب"
    return "C", "احتیاط"


def next_four_hour_close_ms(now_ms=None):
    """UTC timestamp for the next 4h boundary, used as the setup/limit-order expiry."""
    now_ms = int(time.time() * 1000) if now_ms is None else int(now_ms)
    interval_ms = 4 * 60 * 60 * 1000
    return (now_ms // interval_ms + 1) * interval_ms


def format_analysis_expiry(expiry_ms):
    """Render the next 4h close in Tehran time for the signal message."""
    tehran = timezone(timedelta(hours=3, minutes=30))
    return datetime.fromtimestamp(int(expiry_ms) / 1000, tz=timezone.utc).astimezone(tehran).strftime("%Y-%m-%d %H:%M")


def low_entry_quality_confirmation_gate(side, entry_quality, sr_1h, dow_4h,
                                            vwap_aligned):
    """Require independent higher-timeframe confirmation for very weak entries.

    Scores 45-60 remain eligible but should carry an advisory. Scores below 45
    are sendable only when a confirmed 1h directional break/retest, aligned 4h
    Dow structure, and VWAP all independently support the trade.
    """
    quality = number(entry_quality, 0)
    if quality >= 45:
        return True, None
    side = str(side).upper()
    if side not in ("LONG", "SHORT"):
        return False, "جهت معامله نامعتبر است"
    level_word = "مقاومت" if side == "LONG" else "حمایت"
    aligned_dow = "صعودی" if side == "LONG" else "نزولی"
    breakout = str((sr_1h or {}).get("breakout", ""))
    retest = str((sr_1h or {}).get("retest", ""))
    confirmed_1h = (
        level_word in breakout
        and "شکست جعلی" not in breakout
        and "شکست ناموفق" not in breakout
        and (
            "پولبک موفق" in retest
            or "تثبیت دوکندلی" in breakout
            or "تثبیت کندلی" in breakout
        )
    )
    confirmed_4h = str(dow_4h).startswith(aligned_dow)
    if confirmed_1h and confirmed_4h and bool(vwap_aligned):
        return True, (
            "ورود ضعیف زیر 45؛ ارسال فقط با تأیید مستقل شکست/پولبک 1h، "
            "داو 4h و VWAP مجاز شد"
        )
    missing = []
    if not confirmed_1h:
        missing.append("شکست/پولبک تأییدشده 1h")
    if not confirmed_4h:
        missing.append("هم‌جهتی داو 4h")
    if not vwap_aligned:
        missing.append("هم‌جهتی VWAP")
    return False, (
        f"{side} رد شد: کیفیت نقطه ورود {quality:.0f}/100 و تأیید مستقل کافی نیست؛ "
        f"موارد ناقص: {'، '.join(missing)}"
    )


def higher_timeframe_direction_gate(side, dow_1h, dow_4h, btc_bias, sr_15m,
                                    long_reclaim=False, structure="", dow_15m=""):
    """Reject unsupported counter-4h setups and cap scores when HTF direction is unclear."""
    aligned = "صعودی" if side == "LONG" else "نزولی"
    opposing = "نزولی" if side == "LONG" else "صعودی"
    one_hour_aligned = str(dow_1h).startswith(aligned)
    four_hour_aligned = str(dow_4h).startswith(aligned)
    four_hour_opposed = str(dow_4h).startswith(opposing)
    btc_aligned = str(btc_bias).startswith(aligned)

    breakout = str(sr_15m.get("breakout", ""))
    retest = str(sr_15m.get("retest", ""))
    points_key = "long_points" if side == "LONG" else "short_points"
    level_word = "مقاومت" if side == "LONG" else "حمایت"
    confirmed_15m_retest = (
        level_word in breakout
        and "پولبک موفق" in retest
        and number(sr_15m.get(points_key), 0) >= 12
    )

    if four_hour_opposed:
        # A strong altcoin-specific reversal may lead BTC and the 4h Dow turn.
        # The BTC countertrend gate has already required a confirmed reclaim/retest.
        if side == "LONG" and str(btc_bias).startswith("نزولی"):
            validated_reclaim = (
                long_reclaim
                and one_hour_aligned
                and structure != "سقف و کف پایین‌تر"
            )
            if one_hour_aligned and (confirmed_15m_retest or validated_reclaim):
                confirmation = "پولبک 15m" if confirmed_15m_retest else "reclaim معتبر 15m"
                return True, f"لانگ خلاف جهت داو 4h با {confirmation} و روند 1h؛ سقف کیفیت 69", 69
            return (
                False,
                "LONG خلاف جهت داو 4h؛ نیازمند روند صعودی 1h و پولبک معتبر 15m",
                0,
            )
        # Mirror the independently-confirmed reversal allowance for SHORT:
        # a bearish 1h trend plus a scored 15m support retest can qualify even
        # while BTC/4h remain bullish. Keep the score capped at 69.
        if side == "SHORT" and str(btc_bias).startswith("صعودی"):
            if one_hour_aligned and confirmed_15m_retest:
                return True, "SHORT خلاف جهت داو 4h با پولبک معتبر 15m و روند نزولی 1h؛ سقف کیفیت 69", 69
            return (
                False,
                "SHORT خلاف جهت داو 4h؛ نیازمند روند نزولی 1h و پولبک معتبر حمایت در 15m",
                0,
            )
        if not (one_hour_aligned and confirmed_15m_retest and btc_aligned):
            return (
                False,
                f"{side} خلاف جهت داو 4h بدون تأیید هم‌زمان 1h، پولبک 15m و BTC",
                0,
            )
        return True, "معامله خلاف جهت داو 4h با تأییدهای مکمل؛ سقف کیفیت 69", 69

    # Mixed/unknown higher timeframes cannot support an 80+ quality rating.
    if not one_hour_aligned and not four_hour_aligned:
        return True, "ساختار 1h و 4h هم‌جهت نیست؛ سقف کیفیت 69", 69
    if not one_hour_aligned or not four_hour_aligned:
        return True, "یکی از تایم‌فریم‌های 1h یا 4h هم‌جهت نیست؛ سقف کیفیت 79", 79
    return True, None, 100


def historical_score_adjustment(raw_score, side, closed_records, min_bucket_samples=20):
    """Small, shrinkage-based score adjustment from matured signal-path outcomes.

    This is not a win probability. It only adjusts a raw heuristic score when
    the same side and 10-point score bucket have enough historical observations.
    """
    eligible = [
        item for item in closed_records
        if item.get("side") == side
        and isinstance(item.get("raw_quality_score", item.get("quality_score")), (int, float))
        and isinstance(item.get("estimated_r"), (int, float))
        and math.isfinite(float(item["estimated_r"]))
    ]
    bucket = int(max(0, min(100, raw_score)) // 10) * 10
    bucket_records = [
        item for item in eligible
        if int(max(0, min(100, float(item.get("raw_quality_score", item.get("quality_score"))))) // 10) * 10 == bucket
    ]
    if len(bucket_records) < min_bucket_samples:
        return int(round(raw_score)), 0.0, len(bucket_records), False
    prior_mean_r = (sum(float(item["estimated_r"]) for item in eligible) / len(eligible)
                    if eligible else 0.0)
    observed_sum_r = sum(float(item["estimated_r"]) for item in bucket_records)
    # Twenty pseudo-observations shrink noisy buckets toward the side-wide mean.
    posterior_mean_r = (observed_sum_r + 20.0 * prior_mean_r) / (len(bucket_records) + 20.0)
    adjustment = max(-8.0, min(8.0, 4.0 * posterior_mean_r))
    return int(round(max(0, min(100, raw_score + adjustment)))), adjustment, len(bucket_records), True



def build_research_feature_snapshot(side, regime, structure, dow_15m, dow_1h, dow_4h,
                                     sr_15m, sr_1h, sr_4h, volume_context,
                                     advanced_context, rsi_value, adx_value, atr_pct,
                                     vwap_aligned, entry_drift_atr, tp1_r, tp2_r,
                                     target_basis):
    """Persist point-in-time feature groups for later empirical testing.

    This is observational only: it does not change eligibility or score.
    """
    side = str(side).upper()
    aligned = "صعودی" if side == "LONG" else "نزولی"
    opposite = "نزولی" if side == "LONG" else "صعودی"

    def trend_state(value):
        value = str(value or "")
        return "aligned" if value.startswith(aligned) else (
            "opposed" if value.startswith(opposite) else "mixed_or_unknown"
        )

    def breakout_state(data):
        text = str((data or {}).get("breakout", ""))
        retest = str((data or {}).get("retest", ""))
        expected = "مقاومت" if side == "LONG" else "حمایت"
        if "ناموفق" in text or "جعلی" in text:
            return "failed"
        if expected not in text:
            return "none_or_unaligned"
        if "پولبک موفق" in retest:
            return "break_retest"
        if "تثبیت دوکندلی" in text:
            return "two_close_hold"
        if "شکست اولیه" in text:
            return "initial_break"
        return "break_without_retest"

    volume = volume_context or {}
    advanced = advanced_context or {}
    pattern = advanced.get("patterns", {}) or {}
    sweep = advanced.get("liquidity_sweep", {}) or {}
    fvg = advanced.get("fvg", {}) or {}
    ob = advanced.get("order_block_proxy", {}) or {}
    sr_states = {
        "15m": breakout_state(sr_15m),
        "1h": breakout_state(sr_1h),
        "4h": breakout_state(sr_4h),
    }
    dow_states = {
        "15m": trend_state(dow_15m),
        "1h": trend_state(dow_1h),
        "4h": trend_state(dow_4h),
    }
    structure_aligned = (
        (side == "LONG" and structure == "سقف و کف بالاتر")
        or (side == "SHORT" and structure == "سقف و کف پایین‌تر")
    )
    structure_opposed = (
        (side == "LONG" and structure == "سقف و کف پایین‌تر")
        or (side == "SHORT" and structure == "سقف و کف بالاتر")
    )
    return {
        "schema": "ourbit_research_features_v1",
        "side": side,
        "regime": regime,
        "price_structure": {
            "market_structure": structure,
            "aligned": bool(structure_aligned),
            "opposed": bool(structure_opposed),
            "breakout_states": sr_states,
        },
        "trend": {
            "dow_states": dow_states,
            "aligned_timeframes": sum(value == "aligned" for value in dow_states.values()),
            "opposed_timeframes": sum(value == "opposed" for value in dow_states.values()),
        },
        "momentum_volatility": {
            "rsi_15m": rsi_value, "adx_15m": adx_value, "atr_pct": atr_pct,
        },
        "volume_participation": {
            "relative_volume": volume.get("relative_volume"),
            "obv_trend": volume.get("obv_trend"),
            "cmf": volume.get("cmf"),
        },
        "ohlcv_pattern_proxies": {
            "patterns": list(pattern.get("patterns", [])),
            "liquidity_sweep": sweep.get("signal", "unknown"),
            "fvg_direction": fvg.get("direction", "unknown"),
            "order_block_proxy_direction": ob.get("direction", "unknown"),
        },
        "entry_execution": {
            "vwap_aligned": bool(vwap_aligned),
            "entry_drift_atr": entry_drift_atr,
            "tp1_r": tp1_r, "tp2_r": tp2_r, "target_basis": target_basis,
        },
    }


def apply_context_quality_adjustments(score, side, regime, fvg_direction,
                                      volume_context, sr_1h=None, sr_4h=None):
    """Penalize material evidence against a setup without turning soft context into hard filters.

    Returns the adjusted score, human-readable reasons, and the number of
    independent opposing-context flags. These are heuristic quality points,
    not estimated win probabilities.
    """
    opposing = "bearish" if side == "LONG" else "bullish"
    reasons = []
    conflicts = 0

    if regime == "transition":
        score -= 4
        conflicts += 1
        reasons.append("رژیم Transition؛ کاهش کیفیت به‌دلیل نبود روند تثبیت‌شده")
    elif regime == "ranging":
        score -= 2
        conflicts += 1
        reasons.append("رژیم رنج؛ کاهش محدود کیفیت و نیاز به تأیید شکست")

    if fvg_direction == opposing:
        score -= 5
        conflicts += 1
        reasons.append("FVG مخالف جهت معامله؛ جریمه تعارض ساختاری")
    
    relative_volume = volume_context.get("relative_volume")
    if isinstance(relative_volume, (int, float)) and math.isfinite(float(relative_volume)):
        if relative_volume < 0.75:
            score -= 5
            conflicts += 1
            reasons.append(f"حجم نسبی بسیار ضعیف ({relative_volume:.2f}x)؛ کاهش کیفیت شکست")
        elif relative_volume < 0.90:
            score -= 3
            conflicts += 1
            reasons.append(f"حجم نسبی زیر آستانه تأیید ({relative_volume:.2f}x)")
    
    obv_trend = volume_context.get("obv_trend")
    if obv_trend == opposing:
        score -= 2
        conflicts += 1
        reasons.append("OBV مخالف جهت معامله؛ تأیید جریان حجم وجود ندارد")

    cmf = volume_context.get("cmf")
    cmf_opposed = (
        isinstance(cmf, (int, float)) and math.isfinite(float(cmf))
        and ((side == "LONG" and cmf <= -0.10) or (side == "SHORT" and cmf >= 0.10))
    )
    if cmf_opposed:
        score -= 3
        conflicts += 1
        reasons.append("CMF مخالف جهت معامله؛ فشار جریان پول تأییدکننده نیست")

    # Failed higher-timeframe breaks are already penalized in the main
    # multi-timeframe S/R scoring loop; do not double-count them here.

    # Multiple independent conflicts should prevent an inflated high score,
    # while the setup remains eligible for delivery and both sides stay active.
    if conflicts >= 3:
        score = min(score, 74)
        reasons.append("سقف امتیاز 74: سه یا چند شاهد مستقلِ مخالف جهت")
    elif conflicts == 2:
        score = min(score, 82)
        reasons.append("سقف امتیاز 82: دو شاهد مستقلِ مخالف جهت")

    return max(0, min(100, int(round(score)))), reasons, conflicts


def apply_side_specific_quality_adjustments(score, side, structure, regime, sr_15m, sr_1h, sr_4h):
    """Apply small, non-blocking directional quality adjustments from observed outcomes.

    These are experimental score nudges, not hard filters or win probabilities.
    They deliberately preserve LONG opportunities without full HTF alignment.
    """
    side = str(side).upper()
    reasons = []

    def confirmed_break_retest(sr_data, level_word):
        return (
            level_word in str((sr_data or {}).get("breakout", ""))
            and "شکست جعلی" not in str((sr_data or {}).get("breakout", ""))
            and "پولبک موفق" in str((sr_data or {}).get("retest", ""))
        )

    if side == "SHORT":
        retest_15m = confirmed_break_retest(sr_15m, "حمایت")
        retest_1h = confirmed_break_retest(sr_1h, "حمایت")
        if retest_15m and retest_1h:
            score += 4
            reasons.append("تقویت کیفیت SHORT: شکست حمایت و پولبک موفق در 15m و 1h")
        if str(regime) == "ranging":
            score -= 3
            reasons.append("کاهش کیفیت SHORT در رژیم رنج؛ شکست‌ها مستعد برگشت‌اند")
        elif str(structure) == "ترکیبی/رنج" and not retest_15m:
            score -= 2
            reasons.append("کاهش کیفیت SHORT: ساختار 15m ترکیبی و بدون پولبک معتبر")
    elif side == "LONG":
        retest_15m = confirmed_break_retest(sr_15m, "مقاومت")
        aligned_higher_break = any(
            "مقاومت" in str((sr_data or {}).get("breakout", ""))
            and "شکست جعلی" not in str((sr_data or {}).get("breakout", ""))
            for sr_data in (sr_1h, sr_4h)
        )
        if retest_15m:
            score += 2
            reasons.append("تقویت محدود کیفیت LONG: پولبک موفق پس از شکست مقاومت 15m")
        if "مقاومت" in str((sr_15m or {}).get("breakout", "")) and aligned_higher_break:
            score += 2
            reasons.append("تقویت محدود کیفیت LONG: شکست مقاومت در 15m و حداقل یک تایم‌فریم بالاتر")

    return max(0, min(100, int(round(score)))), reasons


def ranging_breakout_quality_cap(side, regime, adx_value, sr_15m, sr_1h,
                                    vwap_aligned):
    """Apply a soft score ceiling to provisional breakouts in weak/ranging conditions.

    A single confirmed 4h move must not outweigh an unconfirmed 15m trigger and
    an unconfirmed 1h structure when ADX still describes a range. This is a
    symmetric LONG/SHORT quality adjustment, not a hard signal veto.
    """
    side = str(side).upper()
    if side not in ("LONG", "SHORT") or str(regime) != "ranging":
        return 100, None
    adx_num = number(adx_value, float("nan"))
    if not math.isfinite(adx_num) or adx_num >= 20:
        return 100, None

    level_word = "مقاومت" if side == "LONG" else "حمایت"
    breakout_15m = str((sr_15m or {}).get("breakout", ""))
    retest_15m = str((sr_15m or {}).get("retest", ""))
    provisional_15m = (
        level_word in breakout_15m
        and "شکست جعلی" not in breakout_15m
        and "شکست ناموفق" not in breakout_15m
        and "پولبک موفق" not in retest_15m
        and "تثبیت دوکندلی" not in breakout_15m
    )
    if not provisional_15m:
        return 100, None

    breakout_1h = str((sr_1h or {}).get("breakout", ""))
    retest_1h = str((sr_1h or {}).get("retest", ""))
    confirmed_1h = (
        level_word in breakout_1h
        and "شکست جعلی" not in breakout_1h
        and "شکست ناموفق" not in breakout_1h
        and (
            "پولبک موفق" in retest_1h
            or "تثبیت دوکندلی" in breakout_1h
            or "تثبیت کندلی" in breakout_1h
        )
    )
    if confirmed_1h:
        return 100, None

    cap = 68 if vwap_aligned else 62
    reason = (
        f"سقف امتیاز {cap}: شکست 15m هنوز پولبک/تثبیت ندارد، "
        "1h تأیید نشده و ADX زیر 20 در رژیم رنج است"
    )
    if not vwap_aligned:
        reason += "؛ قیمت در سمت مخالف VWAP نیز قرار دارد"
    return cap, reason


def breakout_candle_quality(candle, side, sr_data, atr_value, relative_volume=None):
    """Score the quality of the latest closed breakout candle without requiring a retest.

    Weak closes, rejection wicks, and closes barely beyond the broken level are
    warnings. A successful retest remains a separate positive confirmation.
    """
    breakout = str((sr_data or {}).get("breakout", ""))
    level = number((sr_data or {}).get("break_level"), 0.0)
    expected_word = "مقاومت" if side == "LONG" else "حمایت"
    if expected_word not in breakout or "ناموفق" in breakout or level <= 0 or atr_value <= 0:
        return 0, None

    candle_range = max(number(candle.get("high")) - number(candle.get("low")), 1e-12)
    if side == "LONG":
        close_strength = (number(candle.get("close")) - number(candle.get("low"))) / candle_range
        rejection_wick = (number(candle.get("high")) - max(
            number(candle.get("open")), number(candle.get("close"))
        )) / candle_range
        clearance_atr = (number(candle.get("close")) - level) / atr_value
    else:
        close_strength = (number(candle.get("high")) - number(candle.get("close"))) / candle_range
        rejection_wick = (min(number(candle.get("open")), number(candle.get("close")))
                          - number(candle.get("low"))) / candle_range
        clearance_atr = (level - number(candle.get("close"))) / atr_value

    weak_close = close_strength < 0.52
    rejected_wick = rejection_wick >= 0.42
    marginal_clearance = clearance_atr < 0.05
    if weak_close or rejected_wick or marginal_clearance:
        penalty = -4
        details = []
        if weak_close:
            details.append("بسته‌شدن ضعیف کندل شکست")
        if rejected_wick:
            details.append("سایه برگشتی بلند")
        if marginal_clearance:
            details.append("فاصله ناچیز تثبیت از سطح شکست")
        if "پولبک موفق" not in str((sr_data or {}).get("retest", "")):
            penalty -= 2
            details.append("بدون پولبک تأییدشده")
        return penalty, "کیفیت ضعیف کندل شکست: " + "؛ ".join(details)

    strong_close = close_strength >= 0.70 and rejection_wick <= 0.25 and clearance_atr >= 0.12
    if strong_close and number(relative_volume, 0.0) >= 1.20:
        return 2, "کندل شکست با بسته‌شدن قوی، سایه مخالف کوتاه و حجم مناسب"
    return 0, None



def entry_quality_score_cap(entry_score):
    """Keep directional trend points from hiding poor execution timing."""
    value = max(0, min(100, int(round(number(entry_score)))))
    if value <= 35:
        return 64
    if value <= 50:
        return 72
    if value <= 65:
        return 80
    return 100


def trend_quality_score(side, structure, dow_15m, dow_1h, dow_4h, adx_value, regime):
    """Separate directional trend strength from the quality/timing of the entry."""
    aligned = "صعودی" if side == "LONG" else "نزولی"
    opposing = "نزولی" if side == "LONG" else "صعودی"
    score = 50
    for trend, weight in ((dow_15m, 12), (dow_1h, 10), (dow_4h, 8)):
        if str(trend).startswith(aligned):
            score += weight
        elif str(trend).startswith(opposing):
            score -= weight
    aligned_structure = (
        (side == "LONG" and structure == "سقف و کف بالاتر")
        or (side == "SHORT" and structure == "سقف و کف پایین‌تر")
    )
    opposed_structure = (
        (side == "LONG" and structure == "سقف و کف پایین‌تر")
        or (side == "SHORT" and structure == "سقف و کف بالاتر")
    )
    if aligned_structure:
        score += 10
    elif opposed_structure:
        score -= 10
    if math.isfinite(number(adx_value, float("nan"))):
        if number(adx_value) >= 25:
            score += 7
        elif number(adx_value) < 15:
            score -= 4
    if regime == "trending":
        score += 5
    elif regime == "ranging":
        score -= 3
    elif regime == "transition":
        score -= 2
    return max(0, min(100, int(round(score))))


def entry_quality_assessment(side, breakout, retest, relative_volume,
                             rsi_value, close_strength, rejection_wick):
    """Score entry timing independently; soft warnings do not suppress a setup."""
    score = 60
    reasons = []
    breakout = str(breakout or "")
    retest = str(retest or "")
    expected = "مقاومت" if side == "LONG" else "حمایت"
    aligned_break = expected in breakout
    confirmed_retest = aligned_break and "پولبک موفق" in retest
    confirmed_hold = aligned_break and "تثبیت دوکندلی" in breakout
    failed_break = aligned_break and ("ناموفق" in breakout or "شکست جعلی" in breakout)

    if failed_break:
        score -= 22
        reasons.append("شکست ناموفق/جعلی؛ کیفیت نقطه ورود به‌شدت کاهش یافت")
    elif aligned_break and confirmed_retest:
        score += 10
        reasons.append("پولبک موفق؛ تأیید مثبت کیفیت نقطه ورود")
    elif confirmed_hold:
        score += 5
        reasons.append("دو کندل 15m بالای/پایین سطح شکست بسته شدند؛ تثبیت اولیه تأیید شد")
    elif aligned_break:
        score -= 12
        reasons.append("شکست 15m بدون پولبک یا تثبیت دوکندلی؛ ورود زودهنگام و پرریسک‌تر")

    volume = number(relative_volume, float("nan"))
    if math.isfinite(volume):
        if volume < 0.75:
            score -= 12
            reasons.append(f"حجم شکست بسیار ضعیف ({volume:.2f}x)")
        elif volume < 0.90:
            score -= 7
            reasons.append(f"حجم شکست کمتر از میانگین ({volume:.2f}x)")
        elif volume >= 1.20:
            score += 6
            reasons.append("حجم مناسب برای تأیید حرکت")

    rsi_num = number(rsi_value, float("nan"))
    stretched = False
    if math.isfinite(rsi_num):
        if side == "LONG" and rsi_num >= 70:
            score -= 10
            stretched = True
            reasons.append(f"RSI بالا ({rsi_num:.1f})؛ خطر تعقیب حرکت")
        elif side == "LONG" and rsi_num >= 65:
            score -= 6
            stretched = True
            reasons.append(f"RSI نزدیک اشباع خرید ({rsi_num:.1f})")
        elif side == "SHORT" and rsi_num <= 30:
            score -= 10
            stretched = True
            reasons.append(f"RSI پایین ({rsi_num:.1f})؛ خطر تعقیب ریزش")
        elif side == "SHORT" and rsi_num <= 35:
            score -= 6
            stretched = True
            reasons.append(f"RSI نزدیک اشباع فروش ({rsi_num:.1f})")

    if number(close_strength, 1.0) < 0.52:
        score -= 5
        reasons.append("بسته‌شدن کندل در موقعیت ضعیف دامنه")
    if number(rejection_wick, 0.0) >= 0.42:
        score -= 5
        reasons.append("سایه برگشتی بلند در کندل محرک")

    weak_breakout_combo = (
        aligned_break and not confirmed_retest and not confirmed_hold
        and math.isfinite(volume) and volume < 0.90 and stretched
    )
    score_adjustment = 0
    if weak_breakout_combo:
        score -= 8
        score_adjustment = -6
        reasons.append("ترکیب شکست بدون پولبک، حجم ضعیف و RSI کشیده؛ سقف امتیاز کل 64")

    return {
        "score": max(0, min(100, int(round(score)))),
        "reasons": reasons,
        "weak_breakout_combo": weak_breakout_combo,
        "score_adjustment": score_adjustment,
    }

def higher_timeframe_retest_confluence_bonus(side, sr_1h, dow_4h, vwap_aligned):
    """Reward a confirmed 1h break/retest when 4h Dow and VWAP agree.

    This is a small, symmetric confirmation bonus. It does not erase weak
    15m timing, poor volume, opposing OBV/CMF, or existing quality ceilings.
    """
    side = str(side).upper()
    if side not in ("LONG", "SHORT") or not vwap_aligned:
        return 0
    level_word = "مقاومت" if side == "LONG" else "حمایت"
    aligned_dow = "صعودی" if side == "LONG" else "نزولی"
    breakout = str((sr_1h or {}).get("breakout", ""))
    retest = str((sr_1h or {}).get("retest", ""))
    confirmed_1h_retest = (
        level_word in breakout
        and "شکست جعلی" not in breakout
        and "شکست ناموفق" not in breakout
        and "پولبک موفق" in retest
    )
    if confirmed_1h_retest and str(dow_4h).startswith(aligned_dow):
        return 4
    return 0


def unconfirmed_breakout_quality_cap(side, sr_15m, sr_1h, sr_4h,
                                      dow_1h, dow_4h, relative_volume,
                                      obv_trend, cmf):
    """Allow a higher score ceiling only when both higher timeframes independently confirm.

    A provisional 15m break remains capped at 64 by default. The ceiling may
    rise to 74 only when 1h and 4h both confirm the same directional break,
    both Dow trends align, and volume/OBV/CMF do not contradict the setup.
    This is a quality ceiling, not a signal gate or a win-probability estimate.
    """
    side = str(side).upper()
    level_word = "مقاومت" if side == "LONG" else "حمایت"
    aligned = "صعودی" if side == "LONG" else "نزولی"
    opposing_cmf = (
        (side == "LONG" and number(cmf, float("nan")) <= -0.10)
        or (side == "SHORT" and number(cmf, float("nan")) >= 0.10)
    )

    breakout_15m = str((sr_15m or {}).get("breakout", ""))
    retest_15m = str((sr_15m or {}).get("retest", ""))
    provisional_15m = (
        level_word in breakout_15m
        and "شکست جعلی" not in breakout_15m
        and "شکست ناموفق" not in breakout_15m
        and "پولبک موفق" not in retest_15m
        and "تثبیت دوکندلی" not in breakout_15m
    )
    if not provisional_15m:
        return 100

    def higher_timeframe_confirmed(data):
        breakout = str((data or {}).get("breakout", ""))
        retest = str((data or {}).get("retest", ""))
        valid = (
            level_word in breakout
            and "شکست جعلی" not in breakout
            and "شکست ناموفق" not in breakout
        )
        return valid and (
            "پولبک موفق" in retest
            or "تثبیت دوکندلی" in breakout
            or "تثبیت کندلی" in breakout
        )

    strong_volume_confirmation = (
        number(relative_volume, 0.0) >= 1.20
        and str(obv_trend) == ("bullish" if side == "LONG" else "bearish")
        and math.isfinite(number(cmf, float("nan")))
        and not opposing_cmf
    )
    higher_timeframes_aligned = (
        str(dow_1h).startswith(aligned)
        and str(dow_4h).startswith(aligned)
        and higher_timeframe_confirmed(sr_1h)
        and higher_timeframe_confirmed(sr_4h)
    )
    return 74 if higher_timeframes_aligned and strong_volume_confirmation else 64



def choose_execution_plan(side, live_price, ema20, vwap, atr_value, sr_context=None):
    """Select MARKET or a nearby LIMIT; explain why candidate pullbacks are unusable.

    LIMIT levels are constrained to the correct side of price and a bounded
    ATR distance. The wider 0.10-1.00 ATR EMA window captures practical
    pullbacks without treating negligible gaps or distant levels as entries.
    """
    side = str(side).upper()
    live, ema_value, vwap_value, atr_now = map(number, (live_price, ema20, vwap, atr_value))
    if side not in ("LONG", "SHORT") or live <= 0 or atr_now <= 0:
        return {"type": "MARKET", "entry": live, "reason": "داده کافی برای LIMIT وجود ندارد"}

    candidates = []
    diagnostics = []
    if ema_value > 0:
        ema_distance = abs(live - ema_value) / atr_now
        correct_side = ema_value < live if side == "LONG" else ema_value > live
        vwap_aligned = (
            vwap_value <= 0
            or (ema_value >= vwap_value if side == "LONG" else ema_value <= vwap_value)
        )
        if correct_side and vwap_aligned and 0.10 <= ema_distance <= 1.00:
            candidates.append((ema_distance, ema_value,
                               f"پولبک به EMA20 با هم‌جهتی VWAP؛ فاصله {ema_distance:.2f} ATR"))
        elif not correct_side:
            diagnostics.append("EMA20 در سمت نامعتبر قیمت است")
        elif not vwap_aligned:
            diagnostics.append("EMA20 با VWAP هم‌جهت نیست")
        else:
            diagnostics.append(f"فاصله EMA20 برابر {ema_distance:.2f} ATR و خارج از بازه LIMIT است")

    level_key = "support" if side == "LONG" else "resistance"
    for timeframe, details in (sr_context or {}).items():
        if not isinstance(details, dict):
            continue
        level = number(details.get(level_key))
        if level <= 0:
            continue
        correct_side = level < live if side == "LONG" else level > live
        distance = abs(live - level) / atr_now
        if not correct_side or not (0.08 <= distance <= 0.80):
            continue
        retest = str(details.get("retest", "")).lower()
        confirmed = "پولبک موفق" in retest or "retest successful" in retest
        touches = number(details.get(level_key + "_touches"), 0)
        if confirmed or touches >= 2:
            label = "بازآزمایی تأییدشده" if confirmed else "سطح چندبارآزمایش‌شده"
            candidates.append((distance, level,
                               f"LIMIT روی {level_key} تایم‌فریم {timeframe}؛ {label}؛ فاصله {distance:.2f} ATR"))

    if candidates:
        _, price, reason = min(candidates, key=lambda item: item[0])
        return {"type": "LIMIT", "entry": price, "reason": reason}
    detail = "؛ ".join(diagnostics) if diagnostics else "سطح حمایت/مقاومت معتبر نزدیک وجود ندارد"
    return {"type": "MARKET", "entry": live,
            "reason": f"سطح LIMIT معتبر در فاصله مناسب پیدا نشد؛ ورود بازار ({detail})"}
def long_continuation_confirmation(current, previous, ema20, atr_value,
                                      rsi_value, close_strength, dow_1h, dow_4h):
    """Recognize a controlled two-candle EMA20 pullback continuation for LONG.

    This is an additional trigger, not a directional bypass: the main 4h bullish
    bias, price-above-EMA, RSI, volume, extension, countertrend, S/R, RR and
    risk gates remain in force.
    """
    if atr_value <= 0 or ema20 <= 0:
        return False
    higher_timeframe_support = (
        str(dow_1h).startswith("صعودی") or str(dow_4h).startswith("صعودی")
    )
    prior_pullback = number(previous.get("low")) <= ema20 + 0.35 * atr_value
    current_recovery = (
        number(current.get("close")) > number(current.get("open"))
        and number(current.get("close")) > number(previous.get("close"))
        and number(current.get("close")) > ema20
        and number(close_strength) >= 0.62
    )
    return bool(
        higher_timeframe_support
        and prior_pullback
        and current_recovery
        and 45 <= number(rsi_value) <= 68
    )


def long_countertrend_reclaim_confirmation(long_reclaim, long_pullback,
                                              long_continuation, dow_1h, dow_4h,
                                              structure, rsi_value):
    """Allow a clean LONG reclaim/continuation to lead a 15m Dow turn.

    At least one higher timeframe must be bullish; a clearly bearish 15m
    swing structure or overbought RSI still blocks the override.
    """
    higher_timeframe_bullish = (
        str(dow_1h).startswith("صعودی") or str(dow_4h).startswith("صعودی")
    )
    return bool(
        (long_reclaim or long_pullback or long_continuation)
        and higher_timeframe_bullish
        and structure != "سقف و کف پایین‌تر"
        and number(rsi_value) <= 68
    )


def analyze(symbol, performance=None):
    # Multi-timeframe trend + conservative 15m breakout confirmation.
    h4 = get_candles(symbol, "Hour4", 220)
    h1 = get_candles(symbol, "Min60", 80)
    m15 = get_candles(symbol, "Min15", 60)

    c4 = [x["close"] for x in h4]
    c1 = [x["close"] for x in h1]
    c15 = [x["close"] for x in m15]
    e4_50, e4_200 = ema(c4, 50), ema(c4, 200)
    e1_20, e1_50 = ema(c1, 20), ema(c1, 50)
    e15_20 = ema(c15, 20)
    current, previous = m15[-1], m15[-2]
    price_action_setup = evaluate_price_action(m15, h1)
    current_rsi = rsi(c15)
    current_atr = atr(m15)
    current_adx = adx(m15)
    current_vwap = rolling_vwap(m15)
    structure = market_structure(m15)
    sr_15m = support_resistance_analysis(m15, m15[-1]["close"], current_atr)
    sr_1h = support_resistance_analysis(h1, h1[-1]["close"], atr(h1))
    sr_4h = support_resistance_analysis(h4, h4[-1]["close"], atr(h4))
    dow_15m = dow_theory_trend(m15)
    dow_1h = dow_theory_trend(h1)
    dow_4h = dow_theory_trend(h4)
    avg_volume = sum(x["volume"] for x in m15[-21:-1]) / 20
    advanced_context = advanced_market_context(m15, current_adx, current_atr)

    indicators = (e4_50, e4_200, e1_20, e1_50, e15_20, current_rsi)
    if not all(math.isfinite(x) for x in indicators):
        return record_analysis_rejection("invalid_or_insufficient_indicators")
    if current_atr <= 0 or avg_volume <= 0:
        return record_analysis_rejection("invalid_atr_or_volume_data")

    # Normalized setup filters:
    # 4H direction is the main bias; EMA200 and 1H alignment are confirmations,
    # not mandatory gates. This avoids requiring every indicator to agree.
    ema4_prior = ema(c4[:-5], 50)
    ema4_rising = e4_50 > ema4_prior
    ema4_falling = e4_50 < ema4_prior
    bullish = c4[-1] > e4_50 and (ema4_rising or c1[-1] > e1_50)
    bearish = c4[-1] < e4_50 and (ema4_falling or c1[-1] < e1_50)
    # Accept either a prior-candle breakout or a genuine EMA20 pullback/reclaim.
    # Require a closer probe to EMA20 and a directional close to avoid weak drift setups.
    volume_ok = current["volume"] >= avg_volume * MIN_RELATIVE_VOLUME
    long_breakout = (
        current["close"] > previous["high"]
        or "تثبیت دوکندلی" in str(sr_15m.get("breakout", ""))
    )
    short_breakout = (
        current["close"] < previous["low"]
        or "تثبیت دوکندلی" in str(sr_15m.get("breakout", ""))
    )
    candle_range = max(current["high"] - current["low"], 1e-12)
    bullish_close_strength = (current["close"] - current["low"]) / candle_range
    bearish_close_strength = (current["high"] - current["close"]) / candle_range
    long_reclaim = long_reclaim_confirmation(
        current, e15_20, current_atr, bullish_close_strength
    )
    # Additional controlled LONG trigger: a shallow EMA20 pullback that holds
    # the average and closes bullishly. This catches continuation entries that
    # are neither fresh breakouts nor strict reclaim patterns.
    long_pullback = (
        current["close"] > current["open"]
        and current["close"] > e15_20
        and current["low"] <= e15_20 + 0.15 * current_atr
        and bullish_close_strength >= 0.55
        and 45 <= current_rsi <= 68
    )
    long_continuation = long_continuation_confirmation(
        current, previous, e15_20, current_atr, current_rsi,
        bullish_close_strength, dow_1h, dow_4h
    )
    short_reclaim = (current["close"] < current["open"] and
                     current["close"] < e15_20 and
                     current["high"] >= e15_20 - 0.20 * current_atr and
                     bearish_close_strength >= 0.60)
    # Mirrored continuation trigger: controlled EMA20 retest with bearish close.
    short_pullback = (
        current["close"] < current["open"]
        and current["close"] < e15_20
        and current["high"] >= e15_20 - 0.15 * current_atr
        and bearish_close_strength >= 0.55
        and 38 <= current_rsi <= 65
    )
    # Permit normal volatility around the 15m mean; reject only extended moves.
    not_overextended = abs(current["close"] - e15_20) <= 2.0 * current_atr
    relative_volume_ratio = current["volume"] / avg_volume if avg_volume > 0 else 0.0
    short_shadow_reason = short_shadow_near_miss_reason(
        bearish, current["close"], e15_20, current_rsi,
        short_breakout or short_reclaim or short_pullback, relative_volume_ratio,
        not_overextended
    )
    long_shadow_reason = long_shadow_near_miss_reason(
        bullish, current["close"], e15_20, current_rsi,
        long_breakout or long_reclaim or long_pullback or long_continuation, relative_volume_ratio,
        not_overextended
    )

    # Primary direction comes from confirmed closed-candle price action.
    # Indicators remain context/diagnostics, not setup triggers.
    side = price_action_setup["side"] if price_action_setup else None
    if side != "SHORT" and short_shadow_reason:
        recorded = record_directional_near_miss_shadow_candidate(
            performance, symbol, current, m15, h1, h4, current_atr,
            "SHORT", short_shadow_reason
        )
        if recorded:
            logging.info(
                "%s SHORT near-miss recorded for shadow-only validation: %s",
                symbol, short_shadow_reason
            )
    if side != "LONG" and long_shadow_reason:
        recorded = record_directional_near_miss_shadow_candidate(
            performance, symbol, current, m15, h1, h4, current_atr,
            "LONG", long_shadow_reason
        )
        if recorded:
            logging.info(
                "%s LONG near-miss recorded for shadow-only validation: %s",
                symbol, long_shadow_reason
            )

    for diagnostic_side, bias, price_side, rsi_ok, trigger in (
        ("LONG", bullish, current["close"] > e15_20,
         36 <= current_rsi <= 75, long_breakout or long_reclaim or long_pullback or long_continuation),
        ("SHORT", bearish, current["close"] < e15_20,
         25 <= current_rsi <= 65, short_breakout or short_reclaim or short_pullback),
    ):
        record_analysis_funnel(
            diagnostic_side, bias=bias, price_side=price_side, rsi=rsi_ok,
            trigger=trigger, volume=volume_ok, not_overextended=not_overextended,
            setup_ready=bool(bias and price_side and rsi_ok and trigger
                             and volume_ok and not_overextended),
        )

    if not side:
        record_no_setup_diagnostics(
            long_bias=bullish,
            short_bias=bearish,
            long_above_ema15=current["close"] > e15_20,
            short_below_ema15=current["close"] < e15_20,
            long_rsi_ok=36 <= current_rsi <= 75,
            short_rsi_ok=25 <= current_rsi <= 65,
            long_trigger=long_breakout or long_reclaim or long_pullback or long_continuation,
            short_trigger=short_breakout or short_reclaim or short_pullback,
            volume_ok=volume_ok,
            not_overextended=not_overextended,
        )
        logging.debug(
            "%s no setup: bull4h=%s bear4h=%s above_ema15=%s below_ema15=%s "
            "rsi=%.1f long_rsi_ok=%s short_rsi_ok=%s long_trigger=%s short_trigger=%s "
            "volume_ok=%s (min_relative=%.2f) not_overextended=%s",
            symbol, bullish, bearish, current["close"] > e15_20, current["close"] < e15_20,
            current_rsi, 36 <= current_rsi <= 75, 25 <= current_rsi <= 65,
            long_breakout or long_reclaim or long_pullback or long_continuation, short_breakout or short_reclaim or short_pullback,
            volume_ok, MIN_RELATIVE_VOLUME, not_overextended
        )
        return record_analysis_rejection("no_directional_setup")

    # Avoid chasing an already extended move. A short with RSI below 35, or a
    # long above 65, needs a fresh directional 15m structure confirmation.
    # This is deliberately symmetric and is a setup-quality gate, not a claim
    # that RSI alone predicts reversals.
    if not price_action_setup and side == "SHORT" and current_rsi < 35:
        logging.info(
            "%s SHORT rejected: RSI %.1f is in the downside-exhaustion zone; "
            "wait for a reset/retest instead of chasing the move",
            symbol, current_rsi
        )
        return record_analysis_rejection("short_rsi_exhaustion")
    if not price_action_setup and side == "LONG" and current_rsi > 70:
        logging.info(
            "%s LONG rejected: RSI %.1f is in the upside-exhaustion zone; "
            "wait for a reset/retest instead of chasing the move",
            symbol, current_rsi
        )
        return record_analysis_rejection("long_rsi_exhaustion")

    # A 15m Dow trend opposing the candidate direction is a hard conflict.
    # Permit it only when RSI has recovered from exhaustion and the 15m
    # breakout itself has a confirmed retest. Higher-timeframe signals alone
    # cannot override an opposing immediate swing structure.
    if not price_action_setup and side == "SHORT" and dow_15m.startswith("صعودی"):
        confirmed_short_retest = (
            "حمایت" in sr_15m["breakout"]
            and "پولبک موفق" in sr_15m["retest"]
            and sr_15m["short_points"] >= 12
        )
        # A valid 15m EMA20 rejection can lead a confirmed 1h/4h bearish turn.
        confirmed_short_reclaim = (
            short_reclaim
            and (dow_1h.startswith("نزولی") or dow_4h.startswith("نزولی"))
            and structure != "سقف و کف بالاتر"
            and current_rsi >= 32
        )
        if current_rsi < 32 or not (confirmed_short_retest or confirmed_short_reclaim):
            logging.info(
                "%s SHORT rejected: 15m Dow is bullish (RSI=%.1f, retest=%s, reclaim=%s)",
                symbol, current_rsi, confirmed_short_retest, confirmed_short_reclaim
            )
            return record_analysis_rejection("15m_dow_conflict_short")
    if not price_action_setup and side == "LONG" and dow_15m.startswith("نزولی"):
        confirmed_long_retest = (
            "مقاومت" in sr_15m["breakout"]
            and "پولبک موفق" in sr_15m["retest"]
            and sr_15m["long_points"] >= 12
        )
        # A clean EMA20 reclaim can lead the 15m Dow turn when either higher
        # timeframe confirms the bullish structure. Requiring 1h alone was too restrictive.
        confirmed_long_reclaim = long_countertrend_reclaim_confirmation(
            long_reclaim, long_pullback, long_continuation,
            dow_1h, dow_4h, structure, current_rsi
        )
        if current_rsi > 72 or not (confirmed_long_retest or confirmed_long_reclaim):
            logging.info(
                "%s LONG rejected: 15m Dow is bearish (RSI=%.1f, retest=%s, reclaim=%s)",
                symbol, current_rsi, confirmed_long_retest, confirmed_long_reclaim
            )
            return record_analysis_rejection("15m_dow_conflict_long")

    # Contradictory 15m structure is treated as a real conflict, not hidden by
    # otherwise aligned Dow swings. Countertrend Dow still requires a retest.
    structure_opposed_early = (
        (side == "LONG" and structure == "سقف و کف پایین‌تر") or
        (side == "SHORT" and structure == "سقف و کف بالاتر")
    )
    btc_bias = btc_market_bias()
    opposing_trend = "نزولی" if side == "LONG" else "صعودی"
    dow_15m_opposed = dow_15m.startswith(opposing_trend)
    dow_1h_opposed = dow_1h.startswith(opposing_trend)

    if not price_action_setup:
        btc_gate_allowed, btc_gate_reason = btc_countertrend_gate(
            side, btc_bias, structure, long_reclaim, short_reclaim,
            dow_15m, dow_1h, sr_15m, dow_4h=dow_4h
        )
        if not btc_gate_allowed:
            logging.info("%s rejected: %s", symbol, btc_gate_reason)
            return record_analysis_rejection("btc_countertrend_gate")
        htf_allowed, htf_gate_reason, htf_score_cap = higher_timeframe_direction_gate(
            side, dow_1h, dow_4h, btc_bias, sr_15m,
            long_reclaim=long_reclaim, structure=structure, dow_15m=dow_15m
        )
        if not htf_allowed:
            logging.info("%s rejected: %s", symbol, htf_gate_reason)
            return record_analysis_rejection("higher_timeframe_direction_gate")
        break_conflict_allowed, break_conflict_reason = higher_timeframe_break_conflict_gate(
            side, dow_15m, dow_1h, btc_bias, sr_1h
        )
        if not break_conflict_allowed:
            logging.info("%s rejected: %s", symbol, break_conflict_reason)
            return record_analysis_rejection("confirmed_1h_break_context_conflict")

    # Use OURBIT's latest ticker price as the entry reference.
    # Put the stop beyond a confirmed market swing with an ATR buffer.
    entry = get_live_price(symbol)
    entry_drift_atr = abs(entry - current["close"]) / current_atr
    if not price_action_setup and entry_drift_atr > MAX_ENTRY_DRIFT_ATR:
        logging.info(
            "%s rejected: live price drift %.2f ATR exceeds %.2f ATR from the signal candle close",
            symbol, entry_drift_atr, MAX_ENTRY_DRIFT_ATR
        )
        return record_analysis_rejection("entry_drift_exceeded")

    if side == "SHORT" and not price_action_setup:
        short_allowed, short_reason = short_validation_gate(
            entry, current_vwap, current_adx, current_rsi,
            btc_bias, dow_15m, dow_1h, dow_4h, sr_15m,
            short_reclaim, volume_ok, bearish_close_strength,
            structure=structure,
            regime=advanced_context["regime"]["regime"],
            relative_volume=relative_volume_ratio
        )
        if not short_allowed:
            logging.info("%s SHORT rejected by dedicated validation: %s", symbol, short_reason)
            return record_analysis_rejection("short_validation_gate")
        reversal_risk, reversal_reason = short_bottom_reversal_guard(
            m15, current_atr, entry,
            {"15m": sr_15m, "1h": sr_1h, "4h": sr_4h},
            avg_volume,
        )
        if reversal_risk:
            logging.info("%s %s", symbol, reversal_reason)
            return record_analysis_rejection("short_bottom_reversal_near_support")

    # If the 15m setup is explicitly based on a confirmed S/R breakout,
    # do not enter after price has reclaimed the broken level.
    # A small 0.10 ATR tolerance avoids rejecting harmless quote noise.
    broken_level = sr_15m.get("break_level")
    breakout_text = sr_15m.get("breakout", "")
    entry_tolerance = 0.10 * current_atr
    if broken_level is not None and "شکست جعلی" not in breakout_text:
        if side == "SHORT" and "حمایت" in breakout_text and entry > broken_level + entry_tolerance:
            logging.info(
                "%s SHORT rejected: live entry %.8g reclaimed broken support %.8g",
                symbol, entry, broken_level
            )
            return record_analysis_rejection("breakout_level_invalidated")
        if side == "LONG" and "مقاومت" in breakout_text and entry < broken_level - entry_tolerance:
            logging.info(
                "%s LONG rejected: live entry %.8g fell back below broken resistance %.8g",
                symbol, entry, broken_level
            )
            return record_analysis_rejection("breakout_level_invalidated")

    if price_action_setup:
        sr_gate_ok, sr_gate_reason, sr_obstacle_penalty, sr_obstacle = True, "", 0, None
    else:
        sr_gate_ok, sr_gate_reason, sr_obstacle_penalty, sr_obstacle = support_resistance_entry_gate(
            side, entry,
            {"15m": current_atr, "1h": atr(h1), "4h": atr(h4)},
            {"15m": sr_15m, "1h": sr_1h, "4h": sr_4h},
        )
        if not sr_gate_ok:
            logging.info("%s %s rejected by S/R entry gate: %s", symbol, side, sr_gate_reason)
            return record_analysis_rejection("opposing_support_resistance_or_fakeout")
    live_entry_price = entry
    execution_plan = (
        {"type": "MARKET", "entry": live_entry_price,
         "reason": "تأیید ساختار قیمت؛ ورود بازار تا زمان تعریف پولبک معتبر"}
        if price_action_setup else
        choose_execution_plan(side, live_entry_price, e15_20, current_vwap, current_atr,
                              {"15m": sr_15m, "1h": sr_1h, "4h": sr_4h})
    )
    entry = execution_plan["entry"]
    stop, stop_basis = structure_aware_stop(m15, h1, entry, side, current_atr, atr(h1))
    risk = abs(entry - stop)
    if risk <= 0:
        return record_analysis_rejection("invalid_stop_risk")
    tp1, tp2, target_basis = structure_aware_targets(m15, h1, h4, entry, side, risk, current_atr, atr(h1), atr(h4))
    tp1_r = abs(tp1 - entry) / risk
    tp2_r = abs(tp2 - entry) / risk
    weighted_rr = weighted_reward_risk(tp1_r, tp2_r, entry, risk)

    # Report both execution alternatives when a valid pullback LIMIT exists.
    # Each alternative gets its own structure-aware stop and targets.
    execution_options = [{
        "type": execution_plan["type"], "entry": entry, "stop": stop,
        "tp1": tp1, "tp2": tp2, "tp1_r": tp1_r, "tp2_r": tp2_r,
        "weighted_rr": weighted_rr, "stop_basis": stop_basis,
        "target_basis": target_basis,
    }]
    if execution_plan["type"] == "LIMIT":
        market_entry = live_entry_price
        market_stop, market_stop_basis = structure_aware_stop(
            m15, h1, market_entry, side, current_atr, atr(h1)
        )
        market_risk = abs(market_entry - market_stop)
        if market_risk > 0:
            market_tp1, market_tp2, market_target_basis = structure_aware_targets(
                m15, h1, h4, market_entry, side, market_risk,
                current_atr, atr(h1), atr(h4)
            )
            market_tp1_r = abs(market_tp1 - market_entry) / market_risk
            market_tp2_r = abs(market_tp2 - market_entry) / market_risk
            market_weighted_rr = weighted_reward_risk(
                market_tp1_r, market_tp2_r, market_entry, market_risk
            )
            execution_options.insert(0, {
                "type": "MARKET", "entry": market_entry, "stop": market_stop,
                "tp1": market_tp1, "tp2": market_tp2,
                "tp1_r": market_tp1_r, "tp2_r": market_tp2_r,
                "weighted_rr": market_weighted_rr,
                "stop_basis": market_stop_basis,
                "target_basis": market_target_basis,
            })
    # Validate every displayed execution plan independently before presenting it.
    for option in execution_options:
        option.update(validate_execution_option(side, option))
    primary_option = next(
        (item for item in execution_options if item["type"] == execution_plan["type"]),
        None,
    )
    if not primary_option or not primary_option["valid"]:
        # A LIMIT pullback can have worse structural room than the current
        # MARKET entry. Do not discard the entire setup when the independently
        # validated alternative is safe: fall back to that plan explicitly.
        fallback_option = next(
            (item for item in execution_options
             if item is not primary_option and item.get("valid")),
            None,
        )
        if fallback_option:
            rejected_reason = (
                primary_option.get("validation_reason", "invalid_primary_plan")
                if primary_option else "missing_primary_plan"
            )
            logging.info(
                "%s %s primary %s plan rejected (%s); falling back to validated %s plan",
                symbol, side, execution_plan["type"], rejected_reason,
                fallback_option["type"],
            )
            execution_plan = {
                "type": fallback_option["type"],
                "entry": fallback_option["entry"],
                "reason": (
                    execution_plan.get("reason", "")
                    + "; پلن اصلی نامعتبر بود، گزینه جایگزین پس از اعتبارسنجی انتخاب شد"
                ),
            }
            entry = fallback_option["entry"]
            stop = fallback_option["stop"]
            tp1 = fallback_option["tp1"]
            tp2 = fallback_option["tp2"]
            tp1_r = fallback_option["tp1_r"]
            tp2_r = fallback_option["tp2_r"]
            weighted_rr = fallback_option["weighted_rr"]
            stop_basis = fallback_option["stop_basis"]
            target_basis = fallback_option["target_basis"]
            primary_option = fallback_option
        else:
            reason = primary_option.get("validation_reason", "missing_primary_plan") if primary_option else "missing_primary_plan"
            logging.info("%s %s rejected: primary execution plan invalid and no valid alternative: %s", symbol, side, reason)
            return record_analysis_rejection("execution_plan_invalid_" + reason)

    if weighted_rr is None or weighted_rr < MIN_WEIGHTED_RR:
        logging.info("%s %s rejected: net weighted R:R %.2f is below minimum %.2f", symbol, side, number(weighted_rr, 0.0), MIN_WEIGHTED_RR)
        return record_analysis_rejection("weighted_reward_risk_below_minimum")
    if "فضای آزاد تا مانع کمتر از " in target_basis:
        logging.info(
            "%s %s rejected: opposing structure leaves less than %.2fR clear room before TP1 (%s)",
            symbol, side, MIN_TP1_R, target_basis
        )
        return record_analysis_rejection("insufficient_room_to_target")

    # Risk-based sizing. Fees, slippage and maintenance margin are estimates,
    # not confirmed contract-specific OURBIT values.
    risk_budget = ACCOUNT_EQUITY * (RISK_PERCENT / 100.0)
    stop_pct = abs(entry - stop) / entry
    total_cost_rate = EST_ROUND_TRIP_COST
    effective_risk_rate = stop_pct + total_cost_rate
    if risk_budget <= 0 or stop_pct <= 0 or effective_risk_rate <= 0:
        return record_analysis_rejection("invalid_risk_budget_or_stop")

    notional = risk_budget / effective_risk_rate
    max_margin = ACCOUNT_EQUITY * MAX_MARGIN_FRACTION
    leverage_needed = max(MIN_LEVERAGE, math.ceil(notional / max_margin))

    # Approximate liquidation-distance screen; verify actual liquidation price in OURBIT.
    required_liq_distance = (stop_pct * LIQUIDATION_BUFFER_MULTIPLIER
                             + EST_MAINTENANCE_MARGIN + total_cost_rate)
    if required_liq_distance <= 0:
        return record_analysis_rejection("invalid_liquidation_distance")
    safe_max_leverage = math.floor(1.0 / required_liq_distance)
    # Keep the leverage/liquidation guard, but do not reject a setup solely
    # because the rough estimate is slightly below the configured minimum.
    # In that case use the estimated safe cap and label the estimate clearly.
    if safe_max_leverage < MIN_LEVERAGE:
        logging.info(
            "%s rejected: estimated liquidation buffer is below minimum leverage "
            "safety (safe_max=%sx, stop=%.3f%%)",
            symbol, safe_max_leverage, stop_pct * 100
        )
        return record_analysis_rejection("liquidation_safety_guard")
    leverage = min(leverage_needed, safe_max_leverage)
    margin = notional / leverage
    estimated_stop_loss = notional * stop_pct
    estimated_cost = notional * total_cost_rate
    estimated_total_loss = estimated_stop_loss + estimated_cost
    if margin > max_margin * 1.001:
        return record_analysis_rejection("margin_limit")

    flow = optional_market_data(symbol)
    atr_pct = current_atr / entry if entry > 0 else 0.0
    score = 50
    reasons = []
    if ((side == "LONG" and str(btc_bias).startswith("نزولی"))
            or (side == "SHORT" and str(btc_bias).startswith("صعودی"))):
        score -= 6
        reasons.append("جهت BTC مخالف؛ امتیاز کیفیت 6 واحد کاهش یافت")
    if sr_obstacle_penalty:
        score -= sr_obstacle_penalty
    if sr_gate_reason:
        reasons.append(sr_gate_reason)
    advanced_points = (advanced_context["long_points"] if side == "LONG"
                       else advanced_context["short_points"])
    # Keep newly added pattern/SMC/volume heuristics subordinate to price structure.
    score += min(10, advanced_points)
    regime = advanced_context["regime"]["regime"]
    if regime == "high_volatility":
        score -= 4
        reasons.append("رژیم نوسان بسیار بالا؛ امتیاز تحلیل پیشرفته تعدیل شد")
    elif regime == "ranging":
        reasons.append("رژیم رنج؛ شکست‌ها نیازمند تأیید و تثبیت بیشترند")
    if advanced_context["patterns"]["patterns"]:
        reasons.append("الگوهای کندلی: " + ", ".join(advanced_context["patterns"]["patterns"]))
    sweep_name = advanced_context["liquidity_sweep"]["signal"]
    if sweep_name != "none":
        reasons.append("وضعیت نقدینگی: " + sweep_name)
    if advanced_context["fvg"]["direction"] != "none":
        reasons.append("عدم تعادل سه‌کندلی FVG: " + advanced_context["fvg"]["direction"])
    if advanced_context["order_block_proxy"]["direction"] != "none":
        reasons.append("ناحیه کندلی شبیه Order Block (صرفاً proxy): " + advanced_context["order_block_proxy"]["direction"])
    volume_context = advanced_context["volume"]
    breakout_quality_points, breakout_quality_reason = breakout_candle_quality(
        current, side, sr_15m, current_atr, volume_context.get("relative_volume")
    )
    score += breakout_quality_points
    if breakout_quality_reason:
        reasons.append(breakout_quality_reason)
    if volume_context["relative_volume"] is not None:
        reasons.append(f"حجم نسبی: {volume_context['relative_volume']:.2f}x؛ OBV: {volume_context['obv_trend']}؛ CMF: {volume_context['cmf']}")
    # VWAP and candle rejection are directional evidence, not neutral metadata.
    vwap_opposed = (
        (side == "LONG" and entry < current_vwap) or
        (side == "SHORT" and entry > current_vwap)
    )
    if vwap_opposed:
        score -= 4
        reasons.append("قیمت در سمت مخالف VWAP است؛ کاهش کیفیت ورود")

    pattern_names = set(advanced_context["patterns"].get("patterns", []))
    opposing_patterns = (
        {"shooting_star_or_bearish_pin", "engulfing_bearish"}
        if side == "LONG" else
        {"hammer_or_bullish_pin", "engulfing_bullish"}
    )
    detected_opposing_patterns = sorted(pattern_names & opposing_patterns)
    if detected_opposing_patterns:
        score -= 3
        reasons.append(
            "الگوی کندلی مخالف جهت معامله؛ کاهش کیفیت: "
            + ", ".join(detected_opposing_patterns)
        )

    # An opposing 1h break/retest is a material obstacle even when the full
    # multi-market veto above is not triggered.
    opposing_1h_break_word = "حمایت" if side == "LONG" else "مقاومت"
    if (opposing_1h_break_word in str(sr_1h.get("breakout", ""))
            and "پولبک موفق" in str(sr_1h.get("retest", ""))):
        score -= 6
        reasons.append("شکست و پولبک 1h در جهت مخالف؛ جریمه ساختاری")

    # Soft multi-timeframe S/R confirmation. It never blocks a setup.
    sr_points = 0
    for timeframe, sr_data, weight in (("15m", sr_15m, 1.0), ("1h", sr_1h, 0.5), ("4h", sr_4h, 0.5)):
        points = sr_data["long_points"] if side == "LONG" else sr_data["short_points"]
        sr_points += int(points * weight)
        aligned_break = (side == "LONG" and "مقاومت" in sr_data["breakout"]) or (side == "SHORT" and "حمایت" in sr_data["breakout"])
        if points >= 8 and aligned_break:
            reasons.append(f"شکست سطح در {timeframe}: {sr_data['breakout']}")
            if "پولبک موفق" in sr_data["retest"]:
                reasons.append(f"بازآزمایی موفق در {timeframe}")
            elif timeframe == "15m":
                score -= 8
                reasons.append("شکست 15m بدون پولبک؛ جریمه تقویت‌شده برای ریسک شکست ناموفق")
        elif ("شکست جعلی" in sr_data["breakout"]
              or "شکست ناموفق" in sr_data["breakout"]):
            fake_break_penalty = {"15m": 7, "1h": 6, "4h": 7}[timeframe]
            score -= fake_break_penalty
            reasons.append(f"هشدار شکست ناموفق/جعلی در {timeframe}: {sr_data['breakout']}")
    score += sr_points
    dow_points, dow_reasons = dow_score(side, dow_15m, dow_1h, dow_4h)
    score += dow_points
    reasons.extend(dow_reasons)
    if dow_15m_opposed and dow_1h_opposed:
        aligned_breaks = (
            (side == "LONG" and "مقاومت" in sr_15m["breakout"] and
             "پولبک موفق" in sr_15m["retest"] and sr_15m["long_points"] >= 12) or
            (side == "SHORT" and "حمایت" in sr_15m["breakout"] and
             "پولبک موفق" in sr_15m["retest"] and sr_15m["short_points"] >= 12) or
            (side == "LONG" and "مقاومت" in sr_1h["breakout"] and
             "پولبک موفق" in sr_1h["retest"] and sr_1h["long_points"] >= 12) or
            (side == "SHORT" and "حمایت" in sr_1h["breakout"] and
             "پولبک موفق" in sr_1h["retest"] and sr_1h["short_points"] >= 12)
        )
        long_reclaim_override = (
            side == "LONG"
            and long_countertrend_reclaim_confirmation(
                long_reclaim, long_pullback, long_continuation,
                dow_1h, dow_4h, structure, current_rsi
            )
        )
        short_reclaim_override = (
            side == "SHORT"
            and short_reclaim
            and (dow_1h.startswith("نزولی") or dow_4h.startswith("نزولی"))
            and structure != "سقف و کف بالاتر"
            and current_rsi >= 32
        )
        reclaim_override = long_reclaim_override or short_reclaim_override
        if not aligned_breaks and not reclaim_override:
            logging.info(
                "%s rejected: Dow 15m and 1h both oppose %s; no confirmed aligned break-and-retest/reclaim",
                symbol, side
            )
            return record_analysis_rejection("15m_and_1h_dow_conflict")
        if long_reclaim_override:
            score -= 8
            reasons.append("لانگ برگشتی با reclaim EMA20 و تأیید روند 1h/4h؛ امتیاز تعدیل شد")
        elif short_reclaim_override:
            score -= 8
            reasons.append("شورت برگشتی با rejection EMA20 و تأیید روند 1h/4h؛ امتیاز تعدیل شد")
        score -= 6
        reasons.append("داو 15m و 1h مخالف‌اند؛ فقط با شکست و پولبک تأییدشده پذیرفته شد")
    if (side == "LONG" and entry > current_vwap) or (side == "SHORT" and entry < current_vwap):
        score += 8
        reasons.append("هم‌جهت با VWAP")
    structure_aligned = (
        (side == "LONG" and structure == "سقف و کف بالاتر") or
        (side == "SHORT" and structure == "سقف و کف پایین‌تر")
    )
    structure_opposed = (
        (side == "LONG" and structure == "سقف و کف پایین‌تر") or
        (side == "SHORT" and structure == "سقف و کف بالاتر")
    )
    if math.isfinite(current_adx) and current_adx >= 20:
        if structure_aligned or dow_15m.startswith("صعودی" if side == "LONG" else "نزولی"):
            score += 3
            reasons.append("قدرت روند مناسب و دارای تأیید جهت")
        else:
            reasons.append("ADX بالا است، اما جهت روند به‌تنهایی تأیید نشده")
    if structure_aligned:
        score += 8
        reasons.append("ساختار بازار 15m هم‌جهت")
    elif structure_opposed:
        score -= 10
        reasons.append("تعارض ساختار بازار 15m با جهت سیگنال؛ امتیاز به‌شدت تعدیل شد")
    if flow["depth_imbalance"] is not None:
        aligned = flow["depth_imbalance"] > 0.08 if side == "LONG" else flow["depth_imbalance"] < -0.08
        score += 7 if aligned else -4
        if aligned:
            reasons.append("عدم‌تعادل دفتر سفارش هم‌جهت")
    if flow["trade_imbalance"] is not None:
        aligned = flow["trade_imbalance"] > 0.08 if side == "LONG" else flow["trade_imbalance"] < -0.08
        score += 8 if aligned else -5
        if aligned:
            reasons.append("جریان معاملات هم‌جهت")
    if flow["funding_rate"] is not None:
        crowded = flow["funding_rate"] > 0.001 if side == "LONG" else flow["funding_rate"] < -0.001
        if crowded:
            score -= 5
            reasons.append("هشدار ازدحام فاندینگ")
    if (side == "LONG" and btc_bias == "صعودی") or (side == "SHORT" and btc_bias == "نزولی"):
        score += 7
        reasons.append("جهت بیت‌کوین هم‌سو")
    elif btc_bias in ("صعودی", "نزولی") and btc_bias != ("صعودی" if side == "LONG" else "نزولی"):
        score -= 5
        reasons.append("جهت بیت‌کوین مخالف")
        if side == "LONG" and btc_bias == "نزولی":
            score -= 7
            reasons.append("لانگ خلاف روند BTC؛ فقط با تأیید قوی پذیرفته شد و جریمه اضافه گرفت")
    if atr_pct >= 0.03:
        score -= 5
        reasons.append("نوسان بسیار بالا")
    if "fallback" in target_basis or "جایگزین" in target_basis:
        score -= 4
        reasons.append("تارگت دوم/سطح ساختاری کامل نیست؛ امتیاز اندکی کاهش یافت")
    if "مانع نزدیک" in target_basis:
        score -= 8
        reasons.append("مانع ساختاری نزدیک است؛ هدف اول زیر 1.2R و کیفیت سود به ریسک ضعیف‌تر است")
    if "فاصله اهداف کمتر از 0.5R" in target_basis:
        score -= 4
        reasons.append("مانع بعدی نزدیک است؛ هدف دوم پیش از آن و با فاصله محدود تعیین شد")

    entry_assessment = entry_quality_assessment(
        side, sr_15m.get("breakout"), sr_15m.get("retest"),
        volume_context.get("relative_volume"), current_rsi,
        bullish_close_strength if side == "LONG" else bearish_close_strength,
        ((current["high"] - max(current["open"], current["close"])) / max(current["high"] - current["low"], 1e-12))
        if side == "LONG" else
        ((min(current["open"], current["close"]) - current["low"]) / max(current["high"] - current["low"], 1e-12))
    )
    trend_quality = trend_quality_score(
        side, structure, dow_15m, dow_1h, dow_4h, current_adx, regime
    )
    htf_vwap_aligned = (
        (side == "LONG" and entry > current_vwap)
        or (side == "SHORT" and entry < current_vwap)
    )
    htf_retest_bonus = higher_timeframe_retest_confluence_bonus(
        side, sr_1h, dow_4h, htf_vwap_aligned
    )
    if htf_retest_bonus:
        score += htf_retest_bonus
        trend_quality = min(100, trend_quality + htf_retest_bonus)
        reasons.append(
            f"تقویت +{htf_retest_bonus}: پولبک موفق 1h، داو 4h و VWAP هم‌جهت"
        )
    reasons.extend(entry_assessment["reasons"])
    score += entry_assessment["score_adjustment"]

    # Explicitly price in opposing FVG, transition regime, weak volume and
    # failed higher-timeframe breaks. These are soft penalties, not hard gates.
    score, context_reasons, context_conflicts = apply_context_quality_adjustments(
        score, side, regime, advanced_context["fvg"]["direction"],
        volume_context, sr_1h=sr_1h, sr_4h=sr_4h
    )
    reasons.extend(context_reasons)
    score, side_quality_reasons = apply_side_specific_quality_adjustments(
        score, side, structure, regime, sr_15m, sr_1h, sr_4h
    )
    reasons.extend(side_quality_reasons)

    aligned_15m_break = (
        (side == "LONG" and "مقاومت" in sr_15m["breakout"])
        or (side == "SHORT" and "حمایت" in sr_15m["breakout"])
    )
    confirmed_15m_hold = (
        aligned_15m_break
        and "تثبیت دوکندلی" in str(sr_15m.get("breakout", ""))
    )
    unconfirmed_breakout_cap = unconfirmed_breakout_quality_cap(
        side, sr_15m, sr_1h, sr_4h, dow_1h, dow_4h,
        volume_context.get("relative_volume"),
        volume_context.get("obv_trend"), volume_context.get("cmf")
    )
    if unconfirmed_breakout_cap < 100:
        score = min(score, unconfirmed_breakout_cap)
        if unconfirmed_breakout_cap == 74:
            reasons.append(
                "سقف امتیاز 74: شکست 15m هنوز تأیید نشده، اما شکست 1h و 4h، "
                "داو و جریان حجم هم‌جهت‌اند"
            )
        else:
            reasons.append(
                "سقف امتیاز 64 اعمال شد: شکست 15m بدون پولبک/تثبیت و "
                "تأیید کامل هم‌زمان 1h و 4h وجود ندارد"
            )
    vwap_aligned = (
        (side == "LONG" and entry > current_vwap)
        or (side == "SHORT" and entry < current_vwap)
    )
    ranging_breakout_cap, ranging_breakout_reason = ranging_breakout_quality_cap(
        side, regime, current_adx, sr_15m, sr_1h, vwap_aligned
    )
    if ranging_breakout_cap < 100:
        score = min(score, ranging_breakout_cap)
        reasons.append(ranging_breakout_reason)

    if structure_opposed:
        score = min(score, 64)
        reasons.append("سقف امتیاز 64 اعمال شد: ساختار 15m با جهت سیگنال متناقض است")
    if entry_assessment["weak_breakout_combo"] or entry_assessment["score"] <= 35:
        score = min(score, 64)
        reasons.append("کیفیت نقطه ورود ضعیف است؛ امتیاز کل حداکثر 64 شد")

    missing_flow_data = sum(
        value is None for value in (
            flow["depth_imbalance"], flow["trade_imbalance"], flow["funding_rate"]
        )
    )
    if missing_flow_data >= 2:
        score = min(score, 90)
        reasons.append("سقف امتیاز اعمال شد: چند داده بازار در دسترس نیست")
    elif missing_flow_data == 1:
        score = min(score, 96)
        reasons.append("یک داده بازار در دسترس نیست؛ سقف امتیاز تعدیل شد")
    if btc_bias == "ناموجود":
        score = min(score, 94)
        reasons.append("جهت بیت‌کوین در دسترس نیست؛ سقف امتیاز تعدیل شد")

    if htf_score_cap < 100:
        score = min(score, htf_score_cap)
        if htf_gate_reason:
            reasons.append(htf_gate_reason)
    score = min(score, ranging_breakout_cap)

    raw_quality_score = max(0, min(100, score))
    calibrated_score, historical_adjustment, calibration_samples, calibrated = historical_score_adjustment(
        raw_quality_score, side, (performance or {}).get("closed", [])
    )
    score = max(0, min(100, calibrated_score))
    # Historical adjustment must never bypass higher-timeframe or
    # opposing-context quality ceilings.
    score = min(score, htf_score_cap)
    if context_conflicts >= 3:
        score = min(score, 74)
    elif context_conflicts == 2:
        score = min(score, 82)
    # Historical calibration must never lift structural or weak-entry ceilings.
    score = min(score, unconfirmed_breakout_cap)
    if entry_assessment["weak_breakout_combo"] or entry_assessment["score"] <= 35:
        score = min(score, 64)
    entry_score_cap = entry_quality_score_cap(entry_assessment["score"])
    if entry_score_cap < 100:
        score = min(score, entry_score_cap)
        reasons.append(
            f"سقف امتیاز {entry_score_cap} اعمال شد: کیفیت مستقل نقطه ورود "
            f"{entry_assessment['score']}/100 اجازه امتیاز بالاتر نمی‌دهد"
        )
    if calibrated:
        reasons.append(
            f"تعدیل تجربی امتیاز: {historical_adjustment:+.1f} بر اساس {calibration_samples} نتیجه مشابه؛ احتمال برد نیست"
        )
    else:
        reasons.append(
            f"کالیبراسیون تاریخی هنوز فعال نشد: فقط {calibration_samples} نتیجه در بازه امتیاز مشابه؛ حداقل 20 لازم است"
        )

    entry_vwap_aligned = (
        (side == "LONG" and entry > current_vwap)
        or (side == "SHORT" and entry < current_vwap)
    )
    entry_gate_ok, entry_gate_reason = low_entry_quality_confirmation_gate(
        side, entry_assessment["score"], sr_1h, dow_4h, entry_vwap_aligned
    )
    if entry_gate_reason:
        reasons.append(entry_gate_reason)
    if not entry_gate_ok:
        logging.info("%s %s rejected: %s", symbol, side, entry_gate_reason)
        return record_analysis_rejection("low_entry_quality_without_htf_confirmation")

    if 45 <= entry_assessment["score"] < 60:
        reasons.append(
            "کیفیت ورود متوسط (45 تا 59)؛ سیگنال قابل ارسال است اما نیازمند احتیاط بیشتر"
        )

    if not quality_score_is_sendable(score):
        logging.info(
            "%s %s rejected: quality score %d is below minimum %d",
            symbol, side, score, MIN_SIGNAL_QUALITY
        )
        return record_analysis_rejection("quality_score_below_minimum")

    grade_code, grade_label = quality_grade(score, weighted_rr)
    analysis_valid_until_ms = next_four_hour_close_ms()

    research_features = build_research_feature_snapshot(
        side, regime, structure, dow_15m, dow_1h, dow_4h,
        sr_15m, sr_1h, sr_4h, volume_context, advanced_context,
        current_rsi, current_adx, atr_pct,
        ((side == "LONG" and entry > current_vwap)
         or (side == "SHORT" and entry < current_vwap)),
        entry_drift_atr, abs(tp1 - entry) / risk,
        abs(tp2 - entry) / risk, target_basis,
    )
    return {
        "symbol": symbol, "side": side, "entry": entry,
        "execution_type": execution_plan["type"], "execution_reason": execution_plan["reason"],
        "execution_options": execution_options,
        "live_price_at_signal": live_entry_price,
        "stop": stop, "stop_basis": stop_basis,
        "tp1": tp1, "tp2": tp2, "tp1_r": abs(tp1 - entry) / risk, "tp2_r": abs(tp2 - entry) / risk, "target_basis": target_basis, "rsi": current_rsi,
        "adx": current_adx, "vwap": current_vwap, "structure": structure,
        "dow_15m": dow_15m, "dow_1h": dow_1h, "dow_4h": dow_4h,
        "sr_15m": sr_15m, "sr_1h": sr_1h, "sr_4h": sr_4h,
        "sr_obstacle": sr_obstacle,
        "depth_imbalance": flow["depth_imbalance"],
        "trade_imbalance": flow["trade_imbalance"],
        "funding_rate": flow["funding_rate"],
        "btc_bias": btc_bias, "atr_pct": atr_pct, "atr_15m": current_atr,
        "entry_drift_atr": entry_drift_atr,
        "advanced_context": advanced_context,
        "research_features": research_features,
        "quality_score": score, "raw_quality_score": raw_quality_score,
        "quality_grade": grade_code, "quality_grade_label": grade_label,
        "weighted_rr": weighted_rr, "analysis_valid_until_ms": analysis_valid_until_ms,
        "trend_quality": trend_quality, "entry_quality": entry_assessment["score"],
        "context_conflicts": context_conflicts,
        "historical_score_adjustment": historical_adjustment,
        "calibration_samples": calibration_samples, "reasons": reasons,
        "risk_budget": risk_budget, "notional": notional, "margin": margin,
        "leverage": leverage, "estimated_total_loss": estimated_total_loss,
        "safe_max_leverage_est": safe_max_leverage,
        "candle_time": current["time"], "created_at": datetime.now(timezone.utc).isoformat()
    }

def signal_side_enabled(side, disabled_sides=None):
    """Return whether a direction is allowed to generate user-facing alerts."""
    disabled = DISABLED_SIGNAL_SIDES if disabled_sides is None else {
        str(value).strip().upper() for value in disabled_sides
    }
    return str(side).strip().upper() not in disabled


def signal_block_reason(performance, symbol, now=None):
    """Avoid stacking same-symbol alerts and rapid re-entries after a closed signal."""
    symbol = str(symbol).upper()
    now = now or datetime.now(timezone.utc)
    now_for_expiry = now if now.tzinfo is not None else now.replace(tzinfo=timezone.utc)
    now_ms = int(now_for_expiry.timestamp() * 1000)
    for item in performance.get("pending", []):
        if str(item.get("symbol", "")).upper() == symbol:
            expiry_ms = int(number(item.get("analysis_valid_until_ms"), 0))
            # Keep tracking the old path, but do not block a fresh entry after its expiry.
            if expiry_ms and now_ms >= expiry_ms:
                continue
            return "سیگنال قبلی همین نماد هنوز در حال پیگیری است"
    cooldown = max(0, SIGNAL_COOLDOWN_MINUTES) * 60
    if cooldown:
        for item in reversed(performance.get("closed", [])):
            if str(item.get("symbol", "")).upper() != symbol:
                continue
            stamp = item.get("closed_at") or item.get("created_at")
            if not stamp:
                continue
            try:
                closed_at = datetime.fromisoformat(str(stamp).replace("Z", "+00:00"))
                if closed_at.tzinfo is None:
                    closed_at = closed_at.replace(tzinfo=timezone.utc)
                age = (now - closed_at).total_seconds()
                if 0 <= age < cooldown:
                    remaining = int((cooldown - age + 59) // 60)
                    return f"وقفه {SIGNAL_COOLDOWN_MINUTES} دقیقه‌ای پس از سیگنال قبلی؛ حدود {remaining} دقیقه باقی‌مانده"
            except (TypeError, ValueError):
                continue
    return None


def estimated_outcome_r(item, result):
    """Estimate signal-path R using a 50% TP1 / 50% TP2-or-stop exit model."""
    risk = abs(number(item.get("entry")) - number(item.get("stop")))
    entry = number(item.get("entry"))
    if risk <= 0 or entry <= 0:
        return None
    tp1_r = abs(number(item.get("tp1")) - entry) / risk
    tp2_r = abs(number(item.get("tp2")) - entry) / risk
    estimated_cost_r = entry * EST_ROUND_TRIP_COST / risk
    if result == "SL":
        gross_r = -1.0
    elif result == "TP2":
        gross_r = 0.5 * tp1_r + 0.5 * tp2_r
    elif result == "TP1_THEN_SL":
        gross_r = 0.5 * tp1_r - 0.5
    else:
        return None
    return round(gross_r - estimated_cost_r, 4)




def filter_closed_records_to_universe(closed_records, eligible_symbols):
    """Keep historical records only for the currently eligible crypto USDT-M universe."""
    eligible = {str(symbol).upper() for symbol in eligible_symbols}
    return [
        item for item in (closed_records or [])
        if str(item.get("symbol", "")).upper() in eligible
    ]


def wilson_confidence_interval(successes, trials, z=1.959963984540054):
    """Return a two-sided Wilson score interval for a binomial proportion."""
    successes = int(successes)
    trials = int(trials)
    if trials <= 0 or successes < 0 or successes > trials:
        return None
    proportion = successes / trials
    z_squared = z * z
    denominator = 1.0 + z_squared / trials
    center = (proportion + z_squared / (2.0 * trials)) / denominator
    margin = (
        z * math.sqrt(
            proportion * (1.0 - proportion) / trials
            + z_squared / (4.0 * trials * trials)
        ) / denominator
    )
    return (max(0.0, center - margin), min(1.0, center + margin))


def build_performance_analytics(closed_records):
    """Summarize estimated signal-path results overall and separately by direction."""
    def summarize(records):
        scored = []
        for item in records:
            value = item.get("estimated_r")
            try:
                value = float(value)
            except (TypeError, ValueError):
                continue
            if math.isfinite(value):
                scored.append((item, value))

        wins = sum(1 for _, value in scored if value > 0)
        losses = sum(1 for _, value in scored if value < 0)
        flats = len(scored) - wins - losses
        gross_profit = sum(value for _, value in scored if value > 0)
        gross_loss = -sum(value for _, value in scored if value < 0)
        win_interval = wilson_confidence_interval(wins, len(scored))
        average_win_r = gross_profit / wins if wins else None
        average_loss_r = (
            -gross_loss / losses if losses else None
        )
        payoff_ratio = (
            average_win_r / abs(average_loss_r)
            if average_win_r is not None and average_loss_r not in (None, 0)
            else None
        )

        equity_r = 0.0
        peak_r = 0.0
        max_drawdown_r = 0.0
        for _, value in sorted(scored, key=lambda pair: str(pair[0].get("closed_at", ""))):
            equity_r += value
            peak_r = max(peak_r, equity_r)
            max_drawdown_r = max(max_drawdown_r, peak_r - equity_r)

        return {
            "closed_records": len(records),
            "scored_records": len(scored),
            "unscored_records": len(records) - len(scored),
            "wins": wins,
            "losses": losses,
            "breakeven": flats,
            "win_rate_pct": round(100.0 * wins / len(scored), 2) if scored else None,
            "win_rate_95ci_pct": (
                [round(100.0 * win_interval[0], 2), round(100.0 * win_interval[1], 2)]
                if win_interval is not None else None
            ),
            "average_r": round(sum(value for _, value in scored) / len(scored), 4) if scored else None,
            "average_win_r": round(average_win_r, 4) if average_win_r is not None else None,
            "average_loss_r": round(average_loss_r, 4) if average_loss_r is not None else None,
            "payoff_ratio": round(payoff_ratio, 4) if payoff_ratio is not None else None,
            "net_r": round(sum(value for _, value in scored), 4) if scored else 0.0,
            "profit_factor": round(gross_profit / gross_loss, 4) if gross_loss > 0 else None,
            "max_drawdown_r": round(max_drawdown_r, 4),
        }

    records = list(closed_records or [])
    by_side = {
        side: summarize([item for item in records if str(item.get("side", "")).upper() == side])
        for side in ("LONG", "SHORT")
    }
    return {"overall": summarize(records), "by_side": by_side}


def build_research_feature_analytics(closed_records, min_reliable_samples=20):
    """Describe matured outcomes by point-in-time research features; never changes live eligibility."""
    dimensions = ("regime", "trend_alignment", "breakout_15m", "relative_volume_bucket")

    def bucket_for(item, dimension):
        features = item.get("research_features") or {}
        if not isinstance(features, dict) or features.get("schema") != "ourbit_research_features_v1":
            return None
        if dimension == "regime":
            return str(features.get("regime") or "unknown")
        if dimension == "trend_alignment":
            trend = features.get("trend") or {}
            aligned = trend.get("aligned_timeframes")
            if not isinstance(aligned, (int, float)):
                return "unknown"
            return "0-1 aligned" if aligned <= 1 else "2-3 aligned"
        if dimension == "breakout_15m":
            structure = features.get("price_structure") or {}
            states = structure.get("breakout_states") or {}
            return str(states.get("15m") or "unknown")
        if dimension == "relative_volume_bucket":
            volume = features.get("volume_participation") or {}
            value = volume.get("relative_volume")
            try:
                value = float(value)
            except (TypeError, ValueError):
                return "unknown"
            if not math.isfinite(value):
                return "unknown"
            if value < 0.75:
                return "<0.75x"
            if value < 1.0:
                return "0.75-1.00x"
            if value < 1.5:
                return "1.00-1.50x"
            return ">=1.50x"
        return None

    def summarize_group(records):
        scored = []
        for item in records:
            try:
                value = float(item.get("estimated_r"))
            except (TypeError, ValueError):
                continue
            if math.isfinite(value):
                scored.append(value)
        wins = sum(value > 0 for value in scored)
        gross_profit = sum(value for value in scored if value > 0)
        gross_loss = -sum(value for value in scored if value < 0)
        count = len(scored)
        return {
            "sample_count": count,
            "reliable_sample": count >= min_reliable_samples,
            "win_rate_pct": round(100.0 * wins / count, 2) if count else None,
            "average_r": round(sum(scored) / count, 4) if count else None,
            "net_r": round(sum(scored), 4),
            "profit_factor": round(gross_profit / gross_loss, 4) if gross_loss > 0 else None,
        }

    result = {
        "schema": "ourbit_research_outcomes_v1",
        "minimum_sample_for_interpretation": int(min_reliable_samples),
        "by_side": {},
    }
    records = list(closed_records or [])
    for side in ("LONG", "SHORT"):
        side_records = [item for item in records if str(item.get("side", "")).upper() == side]
        side_result = {}
        for dimension in dimensions:
            groups = {}
            for item in side_records:
                key = bucket_for(item, dimension)
                if key is not None:
                    groups.setdefault(key, []).append(item)
            side_result[dimension] = {
                key: summarize_group(group)
                for key, group in sorted(groups.items())
            }
        result["by_side"][side] = side_result
    return result


def shadow_side_release_decision(performance, side, min_samples=50,
                                 min_average_r=0.15, min_profit_factor=1.30,
                                 max_drawdown_r=6.0, min_win_rate_pct=40.0,
                                 min_recent_average_r=0.05):
    """Release a quarantined direction only after a positive forward shadow sample."""
    side = str(side).upper()
    records = [
        item for item in performance.get("shadow_closed", [])
        if str(item.get("side", "")).upper() == side
    ]
    stats = build_performance_analytics(records)["by_side"].get(side, {})
    count = stats.get("scored_records", 0)
    if count < min_samples:
        return False, f"فقط {count}/{min_samples} نتیجه سایه‌ای معتبر"
    average_r = stats.get("average_r")
    profit_factor = stats.get("profit_factor")
    drawdown = stats.get("max_drawdown_r")
    win_rate = stats.get("win_rate_pct")
    ordered = sorted(records, key=lambda item: str(item.get("closed_at", item.get("created_at", ""))))
    recent_scored = [
        item for item in ordered
        if isinstance(item.get("estimated_r"), (int, float))
        and math.isfinite(float(item["estimated_r"]))
    ][-20:]
    recent_average_r = (
        sum(float(item["estimated_r"]) for item in recent_scored) / len(recent_scored)
        if len(recent_scored) == 20 else None
    )
    if (average_r is None or average_r < min_average_r
            or profit_factor is None or profit_factor < min_profit_factor
            or drawdown is None or drawdown > max_drawdown_r
            or win_rate is None or win_rate < min_win_rate_pct
            or recent_average_r is None or recent_average_r < min_recent_average_r
            or stats.get("net_r", 0) <= 0):
        return False, (
            f"شرایط آزادسازی برقرار نیست: AvgR={average_r}, PF={profit_factor}, "
            f"DD={drawdown}, WinRate={win_rate}, Recent20AvgR={recent_average_r}, "
            f"NetR={stats.get('net_r')}"
        )
    return True, (
        f"آزادسازی خودکار تأیید شد: n={count}, AvgR={average_r}, "
        f"PF={profit_factor}, DD={drawdown}, WinRate={win_rate}, "
        f"Recent20AvgR={recent_average_r}"
    )


def log_performance_analytics(analytics):
    """Log directional statistics without presenting them as verified account PnL."""
    for side in ("LONG", "SHORT"):
        stats = analytics["by_side"][side]
        if not stats["scored_records"]:
            logging.info("Signal-path performance %s: no scored outcomes yet.", side)
            continue
        win_ci = stats.get("win_rate_95ci_pct")
        win_ci_text = (
            f"{win_ci[0]:.1f}-{win_ci[1]:.1f}%"
            if isinstance(win_ci, list) and len(win_ci) == 2 else "n/a"
        )
        logging.info(
            "Signal-path performance %s: scored=%d win_rate=%.1f%% (95%% Wilson CI %s) "
            "average_R=%.3f avg_win_R=%s avg_loss_R=%s payoff=%s "
            "net_R=%.3f profit_factor=%s max_drawdown_R=%.3f",
            side, stats["scored_records"], stats["win_rate_pct"], win_ci_text,
            stats["average_r"],
            stats["average_win_r"] if stats["average_win_r"] is not None else "n/a",
            stats["average_loss_r"] if stats["average_loss_r"] is not None else "n/a",
            stats["payoff_ratio"] if stats["payoff_ratio"] is not None else "n/a",
            stats["net_r"],
            stats["profit_factor"] if stats["profit_factor"] is not None else "n/a",
            stats["max_drawdown_r"]
        )


def load_state():
    try:
        return json.loads(STATE_FILE.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        return {}


def load_performance():
    try:
        data = json.loads(PERFORMANCE_FILE.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        data = {}
    if not isinstance(data, dict):
        data = {}
    data.setdefault("pending", [])
    data.setdefault("closed", [])
    data.setdefault("shadow_pending", [])
    data.setdefault("shadow_closed", [])
    data.setdefault("notification_outbox", [])
    data.setdefault("notification_log", [])
    if not isinstance(data["notification_outbox"], list):
        data["notification_outbox"] = []
    if not isinstance(data["notification_log"], list):
        data["notification_log"] = []
    if not isinstance(data["pending"], list):
        data["pending"] = []
    if not isinstance(data["closed"], list):
        data["closed"] = []
    if not isinstance(data["shadow_pending"], list):
        data["shadow_pending"] = []
    if not isinstance(data["shadow_closed"], list):
        data["shadow_closed"] = []
    return data



def get_candles_in_range(symbol, interval, start_ms, end_ms):
    """Fetch fully closed candles for an exact time window."""
    interval_ms = {"Min1": 60_000, "Min5": 5 * 60_000}[interval]
    path = f"/api/v1/contract/kline/{quote(symbol, safe='')}"
    attempts = [
        {"interval": interval, "start": start_ms, "end": end_ms},
        {"interval": interval, "start": start_ms // 1000, "end": end_ms // 1000},
    ]
    last_error = None
    for params in attempts:
        try:
            rows = as_rows(api_get(path, params))
            candles = clean_ohlcv_candles(normalize_candle(row) for row in rows)
            now_ms = int(time.time() * 1000)
            selected = []
            for candle in candles:
                stamp = int(candle["time"])
                stamp_ms = stamp if stamp > 100_000_000_000 else stamp * 1000
                if (start_ms <= stamp_ms < end_ms
                        and stamp_ms + interval_ms <= now_ms):
                    candle["time"] = stamp_ms
                    selected.append(candle)
            if selected:
                return selected
        except Exception as exc:
            last_error = exc
    raise ValueError(f"No closed {interval} candles for {symbol} in requested window: {last_error}")


def resolve_same_15m_candle(item, candle, performance):
    """Use closed 1m candles to resolve target/stop order inside an ambiguous 15m candle."""
    stamp = int(candle["time"])
    start_ms = stamp if stamp > 100_000_000_000 else stamp * 1000
    minutes = get_candles_in_range(item["symbol"], "Min1", start_ms, start_ms + 15 * 60_000)
    if not minutes:
        raise ValueError("No 1m candles available to resolve the 15m candle")

    for minute in minutes:
        if item["side"] == "LONG":
            stop_hit = minute["low"] <= item["stop"]
            tp1_hit = minute["high"] >= item["tp1"]
            tp2_hit = minute["high"] >= item["tp2"]
        else:
            stop_hit = minute["high"] >= item["stop"]
            tp1_hit = minute["low"] <= item["tp1"]
            tp2_hit = minute["low"] <= item["tp2"]

        if not item.get("tp1_hit", False):
            if stop_hit and (tp1_hit or tp2_hit):
                return "AMBIGUOUS_SL_TP_SAME_1M_CANDLE"
            if stop_hit:
                return "SL"
            if tp1_hit:
                enqueue_outcome_alert(
                    performance, item, "TP1",
                    f"✅ هدف اول فعال شد | {item['symbol']} #{item['side']}\n"
                    f"ورود مرجع: {item['entry']:.8g} | TP1: {item['tp1']:.8g}\n"
                )
                item["tp1_hit"] = True
                item["tp1_hit_time"] = minute["time"]
                item["tp1_alerted"] = True
            if tp2_hit:
                enqueue_outcome_alert(
                    performance, item, "TP2",
                    f"🎯 هدف دوم فعال شد | {item['symbol']} #{item['side']}\n"
                    f"TP2: {item['tp2']:.8g} | ورود مرجع: {item['entry']:.8g}\n"
                    "ترتیب برخورد با کندل‌های بسته‌شده ۱ دقیقه‌ای تأیید شد."
                )
                return "TP2"
        else:
            if stop_hit and tp2_hit:
                return "AMBIGUOUS_SL_TP2_SAME_1M_CANDLE"
            if stop_hit:
                return "TP1_THEN_SL"
            if tp2_hit:
                enqueue_outcome_alert(
                    performance, item, "TP2",
                    f"🎯 هدف دوم فعال شد | {item['symbol']} #{item['side']}\n"
                    f"TP2: {item['tp2']:.8g} | ورود مرجع: {item['entry']:.8g}\n"
                    "ترتیب برخورد با کندل‌های بسته‌شده ۱ دقیقه‌ای تأیید شد."
                )
                return "TP2"
    return None


def update_signal_outcomes(performance):
    """Track outcomes from closed 1m candles instead of waiting for 15m candles."""
    still_pending = []
    newly_closed = []
    performance.setdefault("notification_outbox", [])
    performance.setdefault("notification_log", [])

    for item in performance["pending"]:
        try:
            created = datetime.fromisoformat(item["created_at"].replace("Z", "+00:00"))
            if created.tzinfo is None:
                created = created.replace(tzinfo=timezone.utc)
            created_ms = int(created.timestamp() * 1000)
            now_ms = int(time.time() * 1000)

            # Start at the first full minute after signal creation to avoid
            # counting price movement that may have happened before the alert.
            first_full_minute_ms = ((created_ms + 59_999) // 60_000) * 60_000
            checked_through_ms = int(number(item.get("outcome_checked_through_ms", 0)))
            start_ms = max(first_full_minute_ms, checked_through_ms)
            candles = []
            if start_ms < now_ms - 60_000:
                candles = get_candles_in_range(
                    item["symbol"], "Min1", start_ms, now_ms
                )

            result = None
            result_event_time_ms = None
            for candle in candles:
                minute_open_ms = int(candle["time"])
                minute_close_ms = minute_open_ms + 60_000
                if item["side"] == "LONG":
                    stop_hit = candle["low"] <= item["stop"]
                    tp1_hit = candle["high"] >= item["tp1"]
                    tp2_hit = candle["high"] >= item["tp2"]
                else:
                    stop_hit = candle["high"] >= item["stop"]
                    tp1_hit = candle["low"] <= item["tp1"]
                    tp2_hit = candle["low"] <= item["tp2"]

                # OHLC cannot establish the order when stop and target occur
                # inside the same 1m candle. Keep that outcome explicitly ambiguous.
                if not item.get("tp1_hit", False):
                    if stop_hit and (tp1_hit or tp2_hit):
                        result = "AMBIGUOUS_SL_TP_SAME_1M_CANDLE"
                        result_event_time_ms = minute_close_ms
                        break
                    if stop_hit:
                        result = "SL"
                        result_event_time_ms = minute_close_ms
                        break
                    if tp1_hit or tp2_hit:
                        enqueue_outcome_alert(
                            performance, item, "TP1",
                            f"✅ هدف اول فعال شد | {item['symbol']} #{item['side']}\n"
                            f"ورود مرجع: {item['entry']:.8g} | TP1: {item['tp1']:.8g}\n"
                            "بر اساس کندل یک‌دقیقه‌ای بسته‌شده تأیید شد.",
                            event_time_ms=minute_close_ms,
                        )
                        item["tp1_hit"] = True
                        item["tp1_hit_time"] = minute_close_ms
                        item["tp1_alerted"] = True
                    if tp2_hit:
                        enqueue_outcome_alert(
                            performance, item, "TP2",
                            f"🎯 هدف دوم فعال شد | {item['symbol']} #{item['side']}\n"
                            f"TP2: {item['tp2']:.8g} | ورود مرجع: {item['entry']:.8g}\n"
                            "بر اساس کندل یک‌دقیقه‌ای بسته‌شده تأیید شد.",
                            event_time_ms=minute_close_ms,
                        )
                        result = "TP2"
                        result_event_time_ms = minute_close_ms
                        break
                else:
                    if stop_hit and tp2_hit:
                        result = "AMBIGUOUS_SL_TP2_SAME_1M_CANDLE"
                        result_event_time_ms = minute_close_ms
                        break
                    if stop_hit:
                        result = "TP1_THEN_SL"
                        result_event_time_ms = minute_close_ms
                        break
                    if tp2_hit:
                        enqueue_outcome_alert(
                            performance, item, "TP2",
                            f"🎯 هدف دوم فعال شد | {item['symbol']} #{item['side']}\n"
                            f"TP2: {item['tp2']:.8g} | ورود مرجع: {item['entry']:.8g}\n"
                            "بر اساس کندل یک‌دقیقه‌ای بسته‌شده تأیید شد.",
                            event_time_ms=minute_close_ms,
                        )
                        result = "TP2"
                        result_event_time_ms = minute_close_ms
                        break

            if candles:
                # The cursor is the end of the last fully processed minute.
                # This prevents duplicate API work while ensuring no closed
                # minute is skipped between scheduled workflow runs.
                item["outcome_checked_through_ms"] = int(candles[-1]["time"]) + 60_000
                item["outcome_last_checked_at"] = datetime.now(timezone.utc).isoformat()

            created_age_seconds = (datetime.now(timezone.utc) - created).total_seconds()
            if result is None and created_age_seconds >= 96 * 15 * 60:
                result = "TP1_ONLY_EXPIRED" if item.get("tp1_hit") else "EXPIRED"

            if result:
                if result in ("SL", "TP1_THEN_SL"):
                    enqueue_outcome_alert(
                        performance, item, "SL",
                        f"🛑 حد ضرر فعال شد | {item['symbol']} #{item['side']}\n"
                        f"ورود مرجع: {item['entry']:.8g} | حد ضرر: {item['stop']:.8g}\n"
                        + ("توجه: هدف اول قبلاً ثبت شده بود.\n" if item.get("tp1_hit") else "")
                        + "بر اساس کندل یک‌دقیقه‌ای بسته‌شده تأیید شد.",
                        event_time_ms=result_event_time_ms,
                    )
                elif result in (
                    "AMBIGUOUS_SL_TP_SAME_1M_CANDLE",
                    "AMBIGUOUS_SL_TP2_SAME_1M_CANDLE",
                ):
                    enqueue_outcome_alert(
                        performance, item, "AMBIGUOUS",
                        f"⚠️ نتیجه مبهم | {item['symbol']} #{item['side']}\n"
                        "در یک کندل یک‌دقیقه‌ای هم حد سود و هم حد ضرر لمس شده‌اند؛ ترتیب برخورد قابل تشخیص نیست.",
                        event_time_ms=result_event_time_ms,
                    )
                closed_item = dict(item)
                closed_item["result"] = result
                closed_item["estimated_r"] = estimated_outcome_r(closed_item, result)
                closed_item["outcome_model"] = "50% TP1, 50% TP2/SL; estimated round-trip cost"
                closed_item["tracking_type"] = item.get("tracking_type", "signal_path_only")
                closed_item["execution_status"] = item.get("execution_status", "not_verified")
                closed_item["closed_at"] = datetime.now(timezone.utc).isoformat()
                newly_closed.append(closed_item)
            else:
                still_pending.append(item)
        except Exception as exc:
            logging.warning("Outcome tracking failed for %s: %s", item.get("symbol", "unknown"), exc)
            still_pending.append(item)

    performance["pending"] = still_pending
    performance["closed"].extend(newly_closed)
    performance["closed"] = performance["closed"][-500:]
    if newly_closed:
        counts = {}
        for item in performance["closed"]:
            counts[item["result"]] = counts.get(item["result"], 0) + 1
        logging.info("Outcome tracker closed %d signals. Cumulative tracked results: %s",
                     len(newly_closed), counts)


def record_directional_near_miss_shadow_candidate(performance, symbol, candle,
                                                   m15_candles, h1_candles, h4_candles,
                                                   atr_15m, side, shadow_reason):
    """Track a narrowly relaxed LONG/SHORT near-miss at the closed-candle price; never alert."""
    side = str(side).upper()
    if performance is None or side not in ("LONG", "SHORT") or not shadow_reason:
        return False
    entry = number(candle.get("close"))
    if entry <= 0 or atr_15m <= 0:
        return False
    stop, stop_basis = structure_aware_stop(
        m15_candles, h1_candles, entry, side, atr_15m, atr(h1_candles)
    )
    risk = abs(entry - stop)
    if risk <= 0 or (side == "LONG" and stop >= entry) or (side == "SHORT" and stop <= entry):
        return False
    tp1, tp2, target_basis = structure_aware_targets(
        m15_candles, h1_candles, h4_candles, entry, side,
        risk, atr_15m, atr(h1_candles), atr(h4_candles)
    )
    if "فضای آزاد تا مانع کمتر از " in target_basis:
        return False
    signal = {
        "symbol": symbol, "side": side, "entry": entry, "stop": stop,
        "tp1": tp1, "tp2": tp2, "candle_time": int(candle.get("time", 0)),
        "created_at": datetime.now(timezone.utc).isoformat(),
        "quality_score": None, "raw_quality_score": None, "risk_budget": 0.0,
        "stop_basis": stop_basis, "target_basis": target_basis,
        "reasons": [f"{side} shadow near-miss: " + shadow_reason],
        "shadow_reason": shadow_reason,
    }
    return record_shadow_candidate(
        performance, signal, shadow_profile=f"{side.lower()}_near_miss"
    )


def record_short_near_miss_shadow_candidate(performance, symbol, candle,
                                            m15_candles, h1_candles, h4_candles,
                                            atr_15m, shadow_reason):
    """Backward-compatible SHORT wrapper for the directional shadow recorder."""
    return record_directional_near_miss_shadow_candidate(
        performance, symbol, candle, m15_candles, h1_candles, h4_candles,
        atr_15m, "SHORT", shadow_reason
    )


def record_shadow_candidate(performance, signal, shadow_profile=None):
    """Persist a candidate for silent forward paper validation."""
    performance.setdefault("shadow_pending", [])
    performance.setdefault("shadow_closed", [])
    symbol = str(signal["symbol"]).upper()
    side = str(signal["side"]).upper()
    candle_time = int(signal["candle_time"])
    for item in performance["shadow_pending"] + performance["shadow_closed"]:
        if (str(item.get("symbol", "")).upper() == symbol
                and str(item.get("side", "")).upper() == side
                and int(item.get("candle_time", -1)) == candle_time):
            return False
    item = {
        "symbol": symbol, "side": side,
        "entry": signal["entry"], "stop": signal["stop"],
        "tp1": signal["tp1"], "tp2": signal["tp2"],
        "candle_time": candle_time,
        "created_at": signal.get("created_at") or datetime.now(timezone.utc).isoformat(),
        "quality_score": signal.get("quality_score"),
        "raw_quality_score": signal.get("raw_quality_score", signal.get("quality_score")),
        "risk_budget": signal.get("risk_budget"),
        "rsi": signal.get("rsi"), "adx": signal.get("adx"),
        "atr_pct": signal.get("atr_pct"), "btc_bias": signal.get("btc_bias"),
        "structure": signal.get("structure"),
        "dow_15m": signal.get("dow_15m"), "dow_1h": signal.get("dow_1h"),
        "dow_4h": signal.get("dow_4h"),
        "entry_drift_atr": signal.get("entry_drift_atr"),
        "tp1_r": signal.get("tp1_r"), "tp2_r": signal.get("tp2_r"),
        "stop_basis": signal.get("stop_basis"),
        "target_basis": signal.get("target_basis"),
        "reasons": signal.get("reasons", []),
        "advanced_context": signal.get("advanced_context", {}),
        "research_features": signal.get("research_features", {}),
        "tp1_hit": False,
        "tracking_type": "shadow",
        "execution_status": "not_executed",
        "shadow_profile": shadow_profile or signal.get("shadow_profile", "direction_quarantine"),
        "shadow_reason": signal.get("shadow_reason"),
    }
    performance["shadow_pending"].append(item)
    logging.info("Shadow candidate recorded: %s %s score=%s", symbol, side, item["quality_score"])
    return True


def track_shadow_outcomes(performance):
    """Reuse the conservative live path resolver while keeping shadow results isolated."""
    shadow_pending = performance.setdefault("shadow_pending", [])
    shadow_closed = performance.setdefault("shadow_closed", [])
    if not shadow_pending:
        return
    before_closed = len(performance.setdefault("closed", []))
    performance["pending"] = list(performance.get("pending", [])) + shadow_pending
    performance["shadow_pending"] = []
    update_signal_outcomes(performance)
    all_pending = performance.get("pending", [])
    performance["pending"] = [item for item in all_pending if item.get("tracking_type") != "shadow"]
    performance["shadow_pending"] = [item for item in all_pending if item.get("tracking_type") == "shadow"]
    all_closed = performance.get("closed", [])
    shadow_new = [item for item in all_closed if item.get("tracking_type") == "shadow"]
    performance["closed"] = [item for item in all_closed if item.get("tracking_type") != "shadow"]
    shadow_closed.extend(shadow_new)
    performance["shadow_closed"] = shadow_closed[-500:]
    if shadow_new:
        logging.info("Shadow tracker closed %d candidates; total shadow outcomes=%d",
                     len(shadow_new), len(performance["shadow_closed"]))


def enqueue_outcome_alert(performance, item, alert_type, message, event_time_ms=None):
    """Persist live outcome alerts with event, detection and delivery timestamps."""
    if item.get("tracking_type") == "shadow":
        logging.info("Shadow outcome recorded without Telegram alert: %s %s", item.get("symbol"), alert_type)
        return
    alert_id = f"{item['symbol']}:{item['side']}:{item['candle_time']}:{alert_type}"
    outbox = performance.setdefault("notification_outbox", [])
    sent_log = performance.setdefault("notification_log", [])
    if (any(alert.get("id") == alert_id for alert in outbox)
            or any(alert.get("id") == alert_id for alert in sent_log)):
        return
    detected_at = datetime.now(timezone.utc)
    event_closed_at = (
        datetime.fromtimestamp(event_time_ms / 1000, tz=timezone.utc).isoformat()
        if event_time_ms else None
    )
    outbox.append({
        "id": alert_id,
        "text": message,
        "attempts": 0,
        "event_candle_closed_at": event_closed_at,
        "detected_at": detected_at.isoformat(),
        "queued_at": detected_at.isoformat(),
    })
    logging.info("Outcome alert queued: %s (event_candle_closed_at=%s detected_at=%s)",
                 alert_id, event_closed_at, detected_at.isoformat())


def flush_telegram_outbox(performance):
    """Deliver queued alerts and retain a bounded audit trail of delivery latency."""
    outbox = performance.setdefault("notification_outbox", [])
    sent_log = performance.setdefault("notification_log", [])
    remaining = []
    for alert in outbox:
        try:
            send_started_at = datetime.now(timezone.utc)
            result = send_telegram(alert["text"], alert_id=alert["id"])
            sent_at = datetime.now(timezone.utc)
            event_at = alert.get("event_candle_closed_at")
            detected_at = alert.get("detected_at")
            detection_delay = None
            delivery_delay = None
            try:
                if event_at and detected_at:
                    detection_delay = round((
                        datetime.fromisoformat(detected_at) -
                        datetime.fromisoformat(event_at)
                    ).total_seconds(), 2)
                if detected_at:
                    delivery_delay = round((
                        sent_at - datetime.fromisoformat(detected_at)
                    ).total_seconds(), 2)
            except (TypeError, ValueError):
                pass
            sent_log.append({
                "id": alert["id"],
                "event_candle_closed_at": event_at,
                "detected_at": detected_at,
                "send_started_at": send_started_at.isoformat(),
                "sent_at": sent_at.isoformat(),
                "detection_delay_seconds": detection_delay,
                "delivery_delay_seconds": delivery_delay,
                "telegram_message_id": result.get("message_id"),
            })
            logging.info(
                "Outcome alert delivered: %s (telegram_message_id=%s detection_delay_s=%s delivery_delay_s=%s)",
                alert["id"], result.get("message_id"), detection_delay, delivery_delay
            )
        except Exception as exc:
            alert["attempts"] = int(alert.get("attempts", 0)) + 1
            alert["last_error"] = str(exc)[:500]
            alert["last_attempt_at"] = datetime.now(timezone.utc).isoformat()
            remaining.append(alert)
            logging.error(
                "Outcome alert delivery failed; will retry: %s (attempt=%d): %s",
                alert.get("id", "unknown"), alert["attempts"], exc
            )
    performance["notification_outbox"] = remaining
    performance["notification_log"] = sent_log[-500:]
    logging.info("Outcome notification outbox: delivered=%d remaining=%d",
                 len(outbox) - len(remaining), len(remaining))


def send_telegram(text, alert_id=None):
    if not TELEGRAM_TOKEN or not TELEGRAM_CHAT_ID:
        raise RuntimeError("Missing TELEGRAM_BOT_TOKEN or TELEGRAM_CHAT_ID secret.")
    url = f"https://api.telegram.org/bot{TELEGRAM_TOKEN}/sendMessage"
    try:
        response = session.post(url, json={"chat_id": TELEGRAM_CHAT_ID, "text": text}, timeout=TIMEOUT)
        response.raise_for_status()
        result = response.json()
        if not result.get("ok"):
            raise RuntimeError(f"Telegram API error: {result}")
        logging.info("Telegram send accepted: alert_id=%s message_id=%s",
                     alert_id or "signal", result.get("result", {}).get("message_id"))
        return result.get("result", {})
    except Exception:
        logging.exception("Telegram send failed: alert_id=%s", alert_id or "signal")
        raise


def validate_execution_option(side, option):
    """Validate one entry plan's price direction, reward/risk and risk sizing."""
    side = str(side).upper()
    entry, stop, tp1, tp2 = (number(option.get(key)) for key in ("entry", "stop", "tp1", "tp2"))
    if side not in ("LONG", "SHORT") or not all(math.isfinite(v) and v > 0 for v in (entry, stop, tp1, tp2)):
        return {"valid": False, "validation_reason": "invalid_price_levels"}
    # TP1 and TP2 must be distinct and correctly ordered.
    direction_ok = (stop < entry < tp1 < tp2) if side == "LONG" else (tp2 < tp1 < entry < stop)
    if not direction_ok:
        return {"valid": False, "validation_reason": "levels_not_in_trade_direction"}
    risk = abs(entry - stop)
    tp1_r, tp2_r = abs(tp1 - entry) / risk, abs(tp2 - entry) / risk
    weighted_rr = weighted_reward_risk(tp1_r, tp2_r, entry, risk)

    config_values = (
        ACCOUNT_EQUITY, RISK_PERCENT, MAX_MARGIN_FRACTION,
        EST_ROUND_TRIP_COST, EST_MAINTENANCE_MARGIN,
        LIQUIDATION_BUFFER_MULTIPLIER, MIN_TP1_R, MIN_WEIGHTED_RR,
    )
    if (not all(math.isfinite(number(value, float("nan"))) for value in config_values)
            or ACCOUNT_EQUITY <= 0 or not 0 < RISK_PERCENT <= 100
            or not 0 < MAX_MARGIN_FRACTION <= 1 or MIN_LEVERAGE < 1
            or EST_ROUND_TRIP_COST < 0 or EST_MAINTENANCE_MARGIN < 0
            or LIQUIDATION_BUFFER_MULTIPLIER <= 0 or MIN_TP1_R <= 0
            or MIN_WEIGHTED_RR < 0):
        return {"valid": False, "validation_reason": "invalid_risk_or_margin_configuration"}

    if tp1_r < MIN_TP1_R:
        return {"valid": False, "validation_reason": "tp1_r_below_minimum",
                "tp1_r": tp1_r, "tp2_r": tp2_r, "weighted_rr": weighted_rr}
    if weighted_rr is None or not math.isfinite(weighted_rr) or weighted_rr < MIN_WEIGHTED_RR:
        return {"valid": False, "validation_reason": "weighted_rr_below_minimum",
                "tp1_r": tp1_r, "tp2_r": tp2_r, "weighted_rr": weighted_rr}
    if "فضای آزاد تا مانع کمتر از " in str(option.get("target_basis") or ""):
        return {"valid": False, "validation_reason": "insufficient_room_to_target",
                "tp1_r": tp1_r, "tp2_r": tp2_r, "weighted_rr": weighted_rr}

    risk_budget = ACCOUNT_EQUITY * RISK_PERCENT / 100.0
    stop_pct = risk / entry
    cost_rate = EST_ROUND_TRIP_COST
    max_margin = ACCOUNT_EQUITY * MAX_MARGIN_FRACTION
    effective_risk_rate = stop_pct + cost_rate
    if (not all(math.isfinite(v) for v in (risk_budget, stop_pct, max_margin, effective_risk_rate))
            or risk_budget <= 0 or stop_pct <= 0 or max_margin <= 0 or effective_risk_rate <= 0):
        return {"valid": False, "validation_reason": "invalid_risk_or_margin_configuration"}
    notional = risk_budget / effective_risk_rate
    required_liq_distance = stop_pct * LIQUIDATION_BUFFER_MULTIPLIER + EST_MAINTENANCE_MARGIN + cost_rate
    if not math.isfinite(required_liq_distance) or required_liq_distance <= 0:
        return {"valid": False, "validation_reason": "invalid_liquidation_distance"}
    safe_max_leverage = math.floor(1.0 / required_liq_distance)
    if safe_max_leverage < MIN_LEVERAGE:
        return {"valid": False, "validation_reason": "liquidation_safety_guard",
                "safe_max_leverage_est": safe_max_leverage}
    leverage_needed = max(MIN_LEVERAGE, math.ceil(notional / max_margin))
    leverage = min(leverage_needed, safe_max_leverage)
    margin = notional / leverage
    estimated_stop_loss = notional * stop_pct
    estimated_cost = notional * cost_rate
    estimated_total_loss = estimated_stop_loss + estimated_cost
    if (not all(math.isfinite(v) for v in (notional, margin, estimated_total_loss))
            or margin > max_margin * 1.001):
        return {"valid": False, "validation_reason": "margin_limit",
                "safe_max_leverage_est": safe_max_leverage,
                "notional": notional, "margin": margin, "leverage": leverage}
    return {"valid": True, "validation_reason": None, "tp1_r": tp1_r,
            "tp2_r": tp2_r, "weighted_rr": weighted_rr,
            "risk_budget": risk_budget, "estimated_stop_loss": estimated_stop_loss,
            "estimated_cost": estimated_cost, "estimated_total_loss": estimated_total_loss,
            "notional": notional, "margin": margin,
            "leverage": leverage, "safe_max_leverage_est": safe_max_leverage}


def format_execution_options(options, execution_reason=''):
    lines = ["\n--- پلن‌های مستقل ورود ---"]
    for option in options or []:
        rr = option.get("weighted_rr")
        rr_text = f"{rr:.2f}" if isinstance(rr, (int, float)) else "نامشخص"
        status = ("قابل اجرا از نظر کنترل‌های داخلی" if option.get("valid")
                  else "غیرقابل اجرا: " + str(option.get("validation_reason") or "اعتبارسنجی نشده"))
        rr_text += " | " + status
        sizing = ""
        if option.get("valid") and all(
            key in option for key in ("risk_budget", "estimated_total_loss", "notional", "margin", "leverage")
        ):
            sizing = (
                f"\nریسک هدف: {option['risk_budget']:.2f} USDT | "
                f"زیان تخمینی با هزینه‌ها: {option['estimated_total_loss']:.2f} USDT | "
                f"حجم: {option['notional']:.2f} USDT | "
                f"مارجین: {option['margin']:.2f} USDT | اهرم برآوردی: {option['leverage']}x"
            )
        lines.append(
            f"\n{option['type']}: ورود {option['entry']:.8g} | "
            f"حد ضرر {option['stop']:.8g} | "
            f"TP1 {option['tp1']:.8g} ({option['tp1_r']:.2f}R) | "
            f"TP2 {option['tp2']:.8g} ({option['tp2_r']:.2f}R) | "
            f"R:R وزنی خالص {rr_text}\n"
            f"مبنای حد ضرر: {option.get('stop_basis', 'نامشخص')} | "
            f"مبنای اهداف: {option.get('target_basis', 'نامشخص')}"
            f"{sizing}"
        )
    if not any(item.get("type") == "LIMIT" for item in (options or [])):
        lines.append(f"\nLIMIT: ناحیه معتبر پیدا نشد؛ {execution_reason}")
    return "".join(lines) + "\n"


def format_signal(signal):
    return (
        f"OURBIT | {signal['symbol']} | #{signal['side']}\n"
        f"اعتبار: {signal.get('quality_grade', 'C')} ({signal.get('quality_grade_label', 'احتیاط')}) | R:R وزنی خالص: {signal.get('weighted_rr', 0):.2f}\n"
        f"اعتبار ورود تا بسته‌شدن کندل 4H: {format_analysis_expiry(signal.get('analysis_valid_until_ms', next_four_hour_close_ms()))} به وقت تهران؛ سفارش لیمیت فعال‌نشده را پس از آن لغو و تحلیل را تازه کن.\n"
        f"نوع ورود: {'سفارش LIMIT' if signal.get('execution_type') == 'LIMIT' else 'ورود MARKET'}\n"
        f"قیمت ورود پیشنهادی: {signal['entry']:.8g}\n"
        f"قیمت بازار هنگام تحلیل: {signal.get('live_price_at_signal', signal['entry']):.8g}\n"
        f"دلیل انتخاب روش ورود: {signal.get('execution_reason', 'بر اساس قیمت و ساختار')}\n"
        f"{format_execution_options(signal.get('execution_options', []), signal.get('execution_reason', ''))}"
        f"فاصله ورود از بسته‌شدن کندل سیگنال: {signal.get('entry_drift_atr', 0):.2f} ATR\n"
        f"حد ضرر: {signal['stop']:.8g}\n"
        f"مبنای حد ضرر: {signal.get('stop_basis', 'ATR fallback')}\n"
        f"هدف ۱ ({signal['tp1_r']:.2f}R): {signal['tp1']:.8g}\n"
        f"هدف ۲ ({signal['tp2_r']:.2f}R): {signal['tp2']:.8g}\n"
        f"مبنای اهداف: {signal.get('target_basis', 'ATR/R')}\n"
        f"\n--- مدیریت سرمایه (حساب مبنا: {ACCOUNT_EQUITY:.2f} USDT) ---\n"
        f"اهرم قابل تنظیم در OURBIT: {signal['leverage']}x (Isolated)\n"
        f"مارجین موردنیاز این پوزیشن: {signal['margin']:.2f} USDT\n"
        f"حجم کل پوزیشن (ارزش اسمی): {signal['notional']:.2f} USDT\n"
        f"سقف مارجین مجاز برای هر سیگنال: {ACCOUNT_EQUITY * MAX_MARGIN_FRACTION:.2f} USDT\n"
        f"ریسک هدف: {signal['risk_budget']:.2f} USDT ({RISK_PERCENT:.2f}٪ سرمایه)\n"
        f"زیان تخمینی در حد ضرر با هزینه‌ها: {signal['estimated_total_loss']:.2f} USDT\n"
        f"حد بالای اهرم برآوردی با بافر لیکوییدیشن: {signal['safe_max_leverage_est']}x\n"
        f"امتیاز کیفیت (شاخص داخلی، نه احتمال برد): {signal['quality_score']}/100\n"
        f"کیفیت روند: {signal.get('trend_quality', 'ناموجود')}/100 | کیفیت نقطه ورود: {signal.get('entry_quality', 'ناموجود')}/100\n"
        f"ساختار بازار: {signal['structure']} | ADX: {signal['adx']:.1f}\n"
        f"داو تئوری: 15m {signal['dow_15m']} | 1h {signal['dow_1h']} | 4h {signal['dow_4h']}\n"
        f"حمایت/مقاومت 15m: {signal['sr_15m']['support'] if signal['sr_15m']['support'] is not None else 'نامشخص'} / {signal['sr_15m']['resistance'] if signal['sr_15m']['resistance'] is not None else 'نامشخص'}\n"
        f"تعداد برخورد 15m: حمایت {signal['sr_15m']['support_touches']} | مقاومت {signal['sr_15m']['resistance_touches']}\n"
        f"شکست/پولبک 15m: {signal['sr_15m']['breakout']} | سطح شکست: {signal['sr_15m'].get('break_level') if signal['sr_15m'].get('break_level') is not None else 'نامشخص'} | {signal['sr_15m']['retest']}\n"
        f"شکست/پولبک 1h: {signal['sr_1h']['breakout']} | سطح شکست: {signal['sr_1h'].get('break_level') if signal['sr_1h'].get('break_level') is not None else 'نامشخص'} | {signal['sr_1h']['retest']}\n"
        f"شکست/پولبک 4h: {signal['sr_4h']['breakout']} | سطح شکست: {signal['sr_4h'].get('break_level') if signal['sr_4h'].get('break_level') is not None else 'نامشخص'} | {signal['sr_4h']['retest']}\n"
        f"مانع ساختاری مقابل: {signal.get('sr_obstacle', {}).get('timeframe', 'نامشخص')} | سطح: {signal.get('sr_obstacle', {}).get('level', 'نامشخص')} | فاصله: {signal.get('sr_obstacle', {}).get('distance_atr', 'نامشخص')} ATR | برخوردها: {signal.get('sr_obstacle', {}).get('touches', 'نامشخص')}\n"
        f"VWAP: {signal['vwap']:.8g}\n"
        f"عدم‌تعادل دفتر سفارش: {signal['depth_imbalance'] if signal['depth_imbalance'] is not None else 'ناموجود'}\n"
        f"عدم‌تعادل معاملات: {signal['trade_imbalance'] if signal['trade_imbalance'] is not None else 'ناموجود'}\n"
        f"Funding: {signal['funding_rate'] if signal['funding_rate'] is not None else 'ناموجود'}\n"
        f"جهت BTC چهار‌ساعته: {signal['btc_bias']} | ATR٪: {signal['atr_pct']*100:.2f}%\n"
        f"دلایل تقویت: {', '.join(signal['reasons']) if signal['reasons'] else 'تأیید اضافه ثبت نشد'}\n"
        f"RSI 15m: {signal['rsi']:.1f}\n"
        f"رژیم بازار: {signal.get('advanced_context', {}).get('regime', {}).get('regime', 'نامشخص')}\n"
        f"الگوهای کندلی: {', '.join(signal.get('advanced_context', {}).get('patterns', {}).get('patterns', [])) or 'موردی ثبت نشد'}\n"
        f"شکار نقدینگی: {signal.get('advanced_context', {}).get('liquidity_sweep', {}).get('signal', 'none')} | FVG: {signal.get('advanced_context', {}).get('fvg', {}).get('direction', 'none')}\n"
        f"Order Block proxy: {signal.get('advanced_context', {}).get('order_block_proxy', {}).get('direction', 'none')}\n"
        f"حجم نسبی: {signal.get('advanced_context', {}).get('volume', {}).get('relative_volume', 'ناموجود')} | OBV: {signal.get('advanced_context', {}).get('volume', {}).get('obv_trend', 'unknown')} | CMF: {signal.get('advanced_context', {}).get('volume', {}).get('cmf', 'ناموجود')}\n"
        "هشدار: کارمزد/لغزش و فاصله لیکوییدیشن تخمینی‌اند و تضمین ایمنی نیستند؛ اهرم و مارجین واقعی را در OURBIT بررسی کن. امتیاز کیفیت احتمال برد نیست. پیگیری TP/SL فقط مسیر فرضی قیمت سیگنال را می‌سنجد، نه اجرای واقعی سفارش یا پوزیشن حساب. سفارش خودکار غیرفعال است."
    )


def main():
    if os.getenv("SAMPLE_SIGNAL_TEST", "false").lower() == "true":
        send_telegram(
            "⚠️ سیگنال کاملاً آزمایشی، غیرواقعی و فقط برای تست قالب پیام\n"
            "OURBIT | DEMO_USDT | #LONG\n"
            "ورود مرجع: 1.0000 (ساختگی)\n"
            "حد ضرر: 0.9850 (ساختگی)\n"
            "هدف ۱ (2R): 1.0300 (ساختگی)\n"
            "هدف ۲ (3R): 1.0450 (ساختگی)\n"
            "RSI 15m: 58.0 (نمونه)\n"
            "این پیام سیگنال بازار نیست. هیچ سفارش یا معامله‌ای انجام نشده است."
        )
        logging.info("Sample signal test sent. Market scan skipped.")
        return
    if TELEGRAM_TEST_ONLY:
        send_telegram("OURBIT Scanner: اتصال تلگرام با موفقیت آزمایش شد. ارسال سیگنال و معامله خودکار در این تست غیرفعال است.")
        logging.info("Telegram connection test sent successfully. Scanner did not run.")
        return
    logging.info("OURBIT scanner starting. Signals enabled=%s", ENABLE_SIGNALS)
    all_tickers = load_tickers()
    state = load_state()
    total_symbols = len(all_tickers)
    if total_symbols == 0:
        raise ValueError("No eligible OURBIT crypto USDT-M contracts found.")
    cursor = int(state.get("_scan_cursor", 0)) % total_symbols
    batch_size = min(max(1, MAX_SYMBOLS), total_symbols)
    tickers = [all_tickers[(cursor + offset) % total_symbols] for offset in range(batch_size)]
    state["_scan_cursor"] = (cursor + batch_size) % total_symbols
    logging.info(
        "Loaded %d eligible crypto USDT-M contracts; scanning batch %d/%d (symbols %d-%d).",
        total_symbols, batch_size, total_symbols,
        cursor + 1, ((cursor + batch_size - 1) % total_symbols) + 1
    )
    performance = load_performance()
    eligible_symbols = {ticker["symbol"] for ticker in all_tickers}
    calibration_performance = dict(performance)
    calibration_performance["closed"] = filter_closed_records_to_universe(
        performance["closed"], eligible_symbols
    )
    logging.info(
        "Historical calibration universe: eligible_closed=%d excluded_noncurrent_or_noncrypto=%d",
        len(calibration_performance["closed"]),
        len(performance["closed"]) - len(calibration_performance["closed"])
    )

    # Remove stale pending trackers and duplicate-alert keys for contracts no longer
    # present in OURBIT's current supported crypto USDT-M universe. Keep closed history.
    old_pending_count = len(performance["pending"])
    performance["pending"] = [
        item for item in performance["pending"]
        if str(item.get("symbol", "")).upper() in eligible_symbols
    ]
    removed_pending = old_pending_count - len(performance["pending"])
    if removed_pending:
        logging.info("Removed %d stale pending records for unsupported/non-crypto contracts.", removed_pending)

    old_shadow_pending_count = len(performance["shadow_pending"])
    performance["shadow_pending"] = [
        item for item in performance["shadow_pending"]
        if str(item.get("symbol", "")).upper() in eligible_symbols
    ]
    removed_shadow_pending = old_shadow_pending_count - len(performance["shadow_pending"])
    if removed_shadow_pending:
        logging.info("Removed %d stale shadow records for unsupported/non-crypto contracts.", removed_shadow_pending)

    cleaned_state = {}
    for key, value in state.items():
        if str(key).startswith("_"):
            cleaned_state[key] = value
            continue
        state_symbol = str(key).rsplit(":", 1)[0].upper()
        if state_symbol in eligible_symbols:
            cleaned_state[key] = value
    removed_state = len(state) - len(cleaned_state)
    state = cleaned_state
    if removed_state:
        logging.info("Removed %d stale duplicate-alert state keys for unsupported contracts.", removed_state)

    update_signal_outcomes(performance)
    track_shadow_outcomes(performance)
    flush_telegram_outbox(performance)
    found = 0
    quarantined = 0
    ANALYSIS_REJECTIONS.clear()
    NO_SETUP_DIAGNOSTICS.clear()
    ANALYSIS_FUNNEL.clear()
    for index, ticker in enumerate(tickers, start=1):
        symbol = ticker["symbol"]
        try:
            signal = analyze(symbol, calibration_performance)
            if not signal:
                continue
            if not signal_side_enabled(signal["side"]):
                release_ready, release_reason = shadow_side_release_decision(
                    performance, signal["side"]
                )
                if not release_ready:
                    quarantined += 1
                    recorded = record_shadow_candidate(performance, signal)
                    logging.warning(
                        "%s %s candidate quarantined; shadow_recorded=%s; %s",
                        symbol, signal["side"], recorded, release_reason
                    )
                    continue
                logging.warning("%s %s quarantine automatically lifted: %s",
                                symbol, signal["side"], release_reason)
            block_reason = signal_block_reason(performance, symbol)
            if block_reason:
                logging.info("%s candidate suppressed: %s", symbol, block_reason)
                continue
            key = f"{symbol}:{signal['side']}"
            if state.get(key) == signal["candle_time"]:
                continue
            if ENABLE_SIGNALS:
                try:
                    latest_price = get_live_price(symbol)
                except Exception as exc:
                    logging.warning("%s %s not sent: final live-price check failed: %s",
                                    symbol, signal["side"], exc)
                    record_analysis_rejection("final_live_price_unavailable")
                    continue
                still_valid, invalidation_reason = validate_signal_live_price(
                    signal, latest_price
                )
                if not still_valid:
                    logging.info("%s %s not sent: %s",
                                 symbol, signal["side"], invalidation_reason)
                    record_analysis_rejection("signal_invalidated_before_send")
                    continue
            found += 1
            logging.info("Candidate: %s %s", symbol, signal["side"])
            # Pending records are outcome trackers only, never a gate on new alerts.
            if ENABLE_SIGNALS:
                send_telegram(format_signal(signal))
                state[key] = signal["candle_time"]
                performance["pending"].append({
                    "symbol": signal["symbol"], "side": signal["side"],
                    "entry": signal["entry"], "stop": signal["stop"],
                    "tp1": signal["tp1"], "tp2": signal["tp2"],
                    "candle_time": signal["candle_time"],
                    "created_at": signal["created_at"],
                    "quality_score": signal["quality_score"],
                    "quality_grade": signal.get("quality_grade"),
                    "weighted_rr": signal.get("weighted_rr"),
                    "analysis_valid_until_ms": signal.get("analysis_valid_until_ms"),
                    "raw_quality_score": signal.get("raw_quality_score", signal["quality_score"]),
                    "risk_budget": signal["risk_budget"],
                    "rsi": signal.get("rsi"),
                    "adx": signal.get("adx"),
                    "atr_pct": signal.get("atr_pct"),
                    "btc_bias": signal.get("btc_bias"),
                    "structure": signal.get("structure"),
                    "dow_15m": signal.get("dow_15m"),
                    "dow_1h": signal.get("dow_1h"),
                    "dow_4h": signal.get("dow_4h"),
                    "entry_drift_atr": signal.get("entry_drift_atr"),
                    "tp1_r": signal.get("tp1_r"),
                    "tp2_r": signal.get("tp2_r"),
                    "stop_basis": signal.get("stop_basis"),
                    "target_basis": signal.get("target_basis"),
                    "reasons": signal.get("reasons", []),
                    "advanced_context": signal.get("advanced_context", {}),
                    "research_features": signal.get("research_features", {}),
                    "tp1_hit": False
                })
            else:
                logging.info("DRY RUN: alert suppressed for %s", symbol)
        except Exception as exc:
            logging.warning("%s skipped: %s", symbol, exc)
        if index % 25 == 0:
            logging.info("Progress %d/%d", index, len(tickers))
        time.sleep(0.12)

    log_analysis_rejection_summary()
    eligible_closed_records = filter_closed_records_to_universe(
        performance["closed"], eligible_symbols
    )
    performance["analytics"] = build_performance_analytics(eligible_closed_records)
    performance["research_analytics"] = build_research_feature_analytics(eligible_closed_records)
    performance["shadow_analytics"] = build_performance_analytics(
        filter_closed_records_to_universe(performance["shadow_closed"], eligible_symbols)
    )
    log_performance_analytics(performance["analytics"])
    log_performance_analytics(performance["shadow_analytics"])
    for side in ("LONG", "SHORT"):
        stats = performance["shadow_analytics"]["by_side"][side]
        logging.info("Shadow paper performance %s: scored=%d win_rate=%s average_R=%s net_R=%s PF=%s",
                     side, stats["scored_records"], stats["win_rate_pct"], stats["average_r"],
                     stats["net_r"], stats["profit_factor"])

    if ENABLE_SIGNALS and found == 0:
        now_ts = time.time()
        last_notice = number(state.get("_last_no_signal_notice", 0))
        if now_ts - last_notice >= NO_SIGNAL_HEARTBEAT_HOURS * 3600:
            heartbeat = (
                "گزارش سلامت اسکنر OURBIT\n"
                f"اسکن این نوبت: {batch_size} از {total_symbols} قرارداد واجد شرایط\n"
                f"سیگنال جدید قابل ارسال: {found}\n"
                f"نامزدهای جهتِ موقتاً قرنطینه‌شده: {quarantined}\n"
                "نامزدهای LONG و SHORT بررسی می‌شوند؛ جهت‌های قرنطینه‌شده فقط در حالت سایه ارزیابی می‌شوند. "
                "نبود پیام سیگنال به معنی توقف اسکن نیست؛ فقط ستاپِ قابل ارسال پیدا نشده است."
            )
            try:
                send_telegram(heartbeat)
                state["_last_no_signal_notice"] = now_ts
                logging.info("No-signal heartbeat sent.")
            except Exception as exc:
                logging.warning("No-signal heartbeat could not be sent: %s", exc)

    STATE_FILE.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")
    PERFORMANCE_FILE.write_text(json.dumps(performance, ensure_ascii=False, indent=2), encoding="utf-8")
    logging.info("Scan complete. New candidates=%d. Alerts enabled=%s. Pending outcomes=%d. Closed outcomes=%d",
                 found, ENABLE_SIGNALS, len(performance["pending"]), len(performance["closed"]))


if __name__ == "__main__":
    try:
        main()
    except Exception:
        logging.exception("Scanner stopped safely.")
        sys.exit(1)