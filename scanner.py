import json
import logging
import math
import os
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import quote

import requests

BASE_URL = os.getenv("OURBIT_BASE_URL", "https://futures.ourbit.com").rstrip("/")
TELEGRAM_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "")
TELEGRAM_CHAT_ID = os.getenv("TELEGRAM_CHAT_ID", "")
ENABLE_SIGNALS = os.getenv("ENABLE_SIGNALS", "false").lower() == "true"
TELEGRAM_TEST_ONLY = os.getenv("TELEGRAM_TEST_ONLY", "false").lower() == "true"
MAX_SYMBOLS = int(os.getenv("MAX_SYMBOLS_PER_RUN", "500"))
MIN_QUOTE_VOLUME = float(os.getenv("MIN_QUOTE_VOLUME_USDT", "100000"))
ACCOUNT_EQUITY = float(os.getenv("ACCOUNT_EQUITY_USDT", "30"))
RISK_PERCENT = float(os.getenv("RISK_PERCENT", "1.5"))
MIN_LEVERAGE = int(os.getenv("MIN_LEVERAGE", "10"))
MAX_MARGIN_FRACTION = float(os.getenv("MAX_MARGIN_FRACTION", "0.20"))
EST_ROUND_TRIP_COST = float(os.getenv("EST_ROUND_TRIP_COST", "0.0015"))
EST_MAINTENANCE_MARGIN = float(os.getenv("EST_MAINTENANCE_MARGIN", "0.005"))
LIQUIDATION_BUFFER_MULTIPLIER = float(os.getenv("LIQUIDATION_BUFFER_MULTIPLIER", "1.5"))
STATE_FILE = Path("state.json")
TIMEOUT = 20

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
session = requests.Session()
session.headers.update({"User-Agent": "ourbit-ai-scanner/0.1"})


def api_get(path, params=None):
    url = BASE_URL + path
    response = session.get(url, params=params, timeout=TIMEOUT)
    response.raise_for_status()
    payload = response.json()
    if isinstance(payload, dict) and payload.get("code") not in (None, 0, 200, "0", "200"):
        raise RuntimeError(f"OURBIT API error: {payload}")
    return payload


def unwrap(payload):
    if isinstance(payload, dict):
        for key in ("data", "result", "list", "rows"):
            value = payload.get(key)
            if value is not None:
                return value
    return payload


def as_rows(payload):
    value = unwrap(payload)
    if isinstance(value, list):
        return value
    if isinstance(value, dict):
        for key in ("list", "rows", "ticker", "items"):
            if isinstance(value.get(key), list):
                return value[key]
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


def load_tickers():
    rows = as_rows(api_get("/api/v1/contract/ticker"))
    normalized = []
    for row in rows:
        symbol = str(get_any(row, ("symbol", "contractCode", "contract_code"), "")).upper()
        last = number(get_any(row, ("last", "lastPrice", "last_price", "close")))
        quote_volume = number(get_any(row, ("amount", "turnover", "quoteVolume", "quote_volume", "amount24")))
        if symbol.endswith("_USDT") and last > 0:
            normalized.append({"symbol": symbol, "last": last, "quote_volume": quote_volume})
    if not normalized:
        raise ValueError("Ticker response parsed but no *_USDT contracts were found; refusing to scan.")
    normalized.sort(key=lambda item: item["quote_volume"], reverse=True)
    return [x for x in normalized if x["quote_volume"] >= MIN_QUOTE_VOLUME][:MAX_SYMBOLS]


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


def get_candles(symbol, interval, count):
    interval_ms = {"Min15": 15 * 60_000, "Min60": 60 * 60_000, "Hour4": 4 * 60 * 60_000}[interval]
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
    candles = [normalize_candle(row) for row in rows]
    candles = [c for c in candles if c["time"] > 0 and c["close"] > 0 and c["high"] >= c["low"]]
    candles.sort(key=lambda c: c["time"])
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


def analyze(symbol):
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
    current_rsi = rsi(c15)
    current_atr = atr(m15)
    avg_volume = sum(x["volume"] for x in m15[-21:-1]) / 20

    indicators = (e4_50, e4_200, e1_20, e1_50, e15_20, current_rsi)
    if not all(math.isfinite(x) for x in indicators):
        return None
    if current_atr <= 0 or avg_volume <= 0:
        return None

    # Require aligned trends and a non-flat 4H EMA50.
    ema4_rising = e4_50 > ema(c4[:-5], 50)
    ema4_falling = e4_50 < ema(c4[:-5], 50)
    bullish = c4[-1] > e4_50 > e4_200 and ema4_rising and e1_20 > e1_50
    bearish = c4[-1] < e4_50 < e4_200 and ema4_falling and e1_20 < e1_50

    # Demand a decisive close beyond the prior candle with stronger volume.
    volume_ok = current["volume"] >= avg_volume * 1.2
    long_breakout = current["close"] > previous["high"]
    short_breakout = current["close"] < previous["low"]
    # Avoid chasing a candle already stretched far from its 15m mean.
    not_overextended = abs(current["close"] - e15_20) <= 1.5 * current_atr

    side = None
    if (bullish and current["close"] > e15_20 and
            50 <= current_rsi <= 70 and long_breakout and
            volume_ok and not_overextended):
        side = "LONG"
    elif (bearish and current["close"] < e15_20 and
            30 <= current_rsi <= 50 and short_breakout and
            volume_ok and not_overextended):
        side = "SHORT"
    if not side:
        return None

    # Use OURBIT's latest ticker price as the entry reference.
    # Recalculate SL/TP around that live entry while preserving the ATR risk distance.
    entry = get_live_price(symbol)
    risk = 1.5 * current_atr
    stop = entry - risk if side == "LONG" else entry + risk
    tp1 = entry + 2 * risk if side == "LONG" else entry - 2 * risk
    tp2 = entry + 3 * risk if side == "LONG" else entry - 3 * risk

    # Risk-based sizing. Fees, slippage and maintenance margin are estimates,
    # not confirmed contract-specific OURBIT values.
    risk_budget = ACCOUNT_EQUITY * (RISK_PERCENT / 100.0)
    stop_pct = abs(entry - stop) / entry
    total_cost_rate = EST_ROUND_TRIP_COST
    effective_risk_rate = stop_pct + total_cost_rate
    if risk_budget <= 0 or stop_pct <= 0 or effective_risk_rate <= 0:
        return None

    notional = risk_budget / effective_risk_rate
    max_margin = ACCOUNT_EQUITY * MAX_MARGIN_FRACTION
    leverage_needed = max(MIN_LEVERAGE, math.ceil(notional / max_margin))

    # Approximate liquidation-distance screen; verify actual liquidation price in OURBIT.
    required_liq_distance = (stop_pct * LIQUIDATION_BUFFER_MULTIPLIER
                             + EST_MAINTENANCE_MARGIN + total_cost_rate)
    if required_liq_distance <= 0:
        return None
    safe_max_leverage = math.floor(1.0 / required_liq_distance)
    if safe_max_leverage < MIN_LEVERAGE or leverage_needed > safe_max_leverage:
        logging.info(
            "%s rejected: leverage/margin safety check failed (needed=%sx, "
            "estimated_safe_max=%sx, stop=%.3f%%)",
            symbol, leverage_needed, safe_max_leverage, stop_pct * 100
        )
        return None

    leverage = leverage_needed
    margin = notional / leverage
    estimated_stop_loss = notional * stop_pct
    estimated_cost = notional * total_cost_rate
    estimated_total_loss = estimated_stop_loss + estimated_cost
    if margin > max_margin * 1.001:
        return None

    return {
        "symbol": symbol, "side": side, "entry": entry, "stop": stop,
        "tp1": tp1, "tp2": tp2, "rsi": current_rsi,
        "risk_budget": risk_budget, "notional": notional, "margin": margin,
        "leverage": leverage, "estimated_total_loss": estimated_total_loss,
        "safe_max_leverage_est": safe_max_leverage,
        "candle_time": current["time"], "created_at": datetime.now(timezone.utc).isoformat()
    }

def load_state():
    try:
        return json.loads(STATE_FILE.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        return {}


def send_telegram(text):
    if not TELEGRAM_TOKEN or not TELEGRAM_CHAT_ID:
        raise RuntimeError("Missing TELEGRAM_BOT_TOKEN or TELEGRAM_CHAT_ID secret.")
    url = f"https://api.telegram.org/bot{TELEGRAM_TOKEN}/sendMessage"
    response = session.post(url, json={"chat_id": TELEGRAM_CHAT_ID, "text": text}, timeout=TIMEOUT)
    response.raise_for_status()
    result = response.json()
    if not result.get("ok"):
        raise RuntimeError(f"Telegram API error: {result}")


def format_signal(signal):
    return (
        f"OURBIT | {signal['symbol']} | #{signal['side']}\n"
        f"ورود مرجع: {signal['entry']:.8g}\n"
        f"حد ضرر: {signal['stop']:.8g}\n"
        f"هدف ۱ (2R): {signal['tp1']:.8g}\n"
        f"هدف ۲ (3R): {signal['tp2']:.8g}\n"
        f"اهرم پیشنهادی: {signal['leverage']}x (تخمینی)\\n"
        f"حجم اسمی پوزیشن: {signal['notional']:.2f} USDT\\n"
        f"مارجین تخمینی: {signal['margin']:.2f} USDT (Isolated)\\n"
        f"ریسک هدف: {signal['risk_budget']:.2f} USDT | زیان با هزینه تخمینی: {signal['estimated_total_loss']:.2f} USDT\\n"
        f"حد امن تخمینی اهرم: {signal['safe_max_leverage_est']}x\\n"
        f"RSI 15m: {signal['rsi']:.1f}\n"
        "هشدار: کارمزد/لغزش و لیکوییدشدن تخمینی‌اند؛ اهرم و مارجین واقعی را در OURBIT بررسی کن. سفارش خودکار غیرفعال است."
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
    tickers = load_tickers()
    logging.info("Loaded %d USDT contracts.", len(tickers))
    state = load_state()
    found = 0
    for index, ticker in enumerate(tickers, start=1):
        symbol = ticker["symbol"]
        try:
            signal = analyze(symbol)
            if not signal:
                continue
            key = f"{symbol}:{signal['side']}"
            if state.get(key) == signal["candle_time"]:
                continue
            found += 1
            logging.info("Candidate: %s %s", symbol, signal["side"])
            if ENABLE_SIGNALS:
                send_telegram(format_signal(signal))
                state[key] = signal["candle_time"]
            else:
                logging.info("DRY RUN: alert suppressed for %s", symbol)
        except Exception as exc:
            logging.warning("%s skipped: %s", symbol, exc)
        if index % 25 == 0:
            logging.info("Progress %d/%d", index, len(tickers))
        time.sleep(0.12)

    STATE_FILE.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")
    logging.info("Scan complete. New candidates=%d. Alerts enabled=%s", found, ENABLE_SIGNALS)


if __name__ == "__main__":
    try:
        main()
    except Exception:
        logging.exception("Scanner stopped safely.")
        sys.exit(1)
