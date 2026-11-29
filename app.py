import os
import math
import logging
from datetime import datetime, timezone

import requests
from flask import Flask, jsonify, render_template, request

app = Flask(__name__)
logging.basicConfig(level=logging.INFO)

# BingX public market-data API. No API key is needed for these endpoints.
BINGX_BASE = os.getenv("BINGX_BASE_URL", "https://open-api.bingx.com")
TIMEOUT = 10
ALLOWED_INTERVALS = {"1m", "5m", "15m", "30m", "1h", "4h", "1d"}
DEFAULT_SYMBOL = "BTC-USDT"


def bingx_get(path, params=None):
    url = f"{BINGX_BASE}{path}"
    response = requests.get(url, params=params or {}, timeout=TIMEOUT)
    response.raise_for_status()
    payload = response.json()
    if payload.get("code") not in (0, "0", None):
        raise RuntimeError(payload.get("msg", "Errore API BingX"))
    return payload.get("data")


def get_klines(symbol, interval, limit=200):
    data = bingx_get(
        "/openApi/swap/v3/quote/klines",
        {"symbol": symbol, "interval": interval, "limit": limit},
    )
    if not isinstance(data, list) or len(data) < 30:
        raise RuntimeError("Dati candlestick insufficienti per l'analisi.")
    candles = []
    for item in data:
        # BingX v3 returns candle objects with named fields.
        candles.append({
            "time": int(float(item.get("time", 0))),
            "open": float(item["open"]),
            "high": float(item["high"]),
            "low": float(item["low"]),
            "close": float(item["close"]),
            "volume": float(item.get("volume", 0)),
        })
    return candles


def ema(values, period):
    if len(values) < period:
        return None
    alpha = 2 / (period + 1)
    result = sum(values[:period]) / period
    for value in values[period:]:
        result = alpha * value + (1 - alpha) * result
    return result


def rsi(values, period=14):
    if len(values) <= period:
        return None
    gains, losses = [], []
    for i in range(1, len(values)):
        change = values[i] - values[i - 1]
        gains.append(max(change, 0))
        losses.append(max(-change, 0))
    avg_gain = sum(gains[:period]) / period
    avg_loss = sum(losses[:period]) / period
    for i in range(period, len(gains)):
        avg_gain = (avg_gain * (period - 1) + gains[i]) / period
        avg_loss = (avg_loss * (period - 1) + losses[i]) / period
    if avg_loss == 0:
        return 100.0
    return 100 - (100 / (1 + avg_gain / avg_loss))


def make_signal(candles):
    closes = [c["close"] for c in candles]
    price = closes[-1]
    fast = ema(closes, 9)
    slow = ema(closes, 21)
    strength = rsi(closes, 14)

    if fast is None or slow is None or strength is None:
        raise RuntimeError("Indicatori non disponibili.")

    # Conservative educational filter: no trade in neutral/overbought/oversold conditions.
    if fast > slow and 50 <= strength <= 68:
        direction = "LONG"
        reason = "EMA 9 sopra EMA 21 e RSI in zona di conferma."
    elif fast < slow and 32 <= strength <= 50:
        direction = "SHORT"
        reason = "EMA 9 sotto EMA 21 e RSI in zona di conferma."
    else:
        direction = "WAIT"
        reason = "Conferme non sufficienti: nessun ingresso suggerito."

    # ATR(14) used only to illustrate a volatility-based risk reference.
    trs = []
    for i in range(1, len(candles)):
        cur, prev = candles[i], candles[i - 1]
        trs.append(max(cur["high"] - cur["low"],
                       abs(cur["high"] - prev["close"]),
                       abs(cur["low"] - prev["close"])))
    atr = sum(trs[-14:]) / min(14, len(trs)) if trs else 0

    stop = None
    target = None
    if direction == "LONG":
        stop, target = price - 1.5 * atr, price + 3 * atr
    elif direction == "SHORT":
        stop, target = price + 1.5 * atr, price - 3 * atr

    return {
        "direction": direction,
        "price": price,
        "ema9": fast,
        "ema21": slow,
        "rsi14": strength,
        "atr14": atr,
        "stop_reference": stop,
        "target_reference": target,
        "reason": reason,
        "updated_at": datetime.now(timezone.utc).isoformat(),
        "notice": "Segnale didattico sperimentale: non è consulenza finanziaria né garanzia di risultato."
    }


@app.get("/")
def index():
    return render_template("index.html")


@app.get("/api/market")
def market():
    symbol = request.args.get("symbol", DEFAULT_SYMBOL).upper().strip()
    interval = request.args.get("interval", "15m").strip()
    if not symbol.endswith("-USDT") or len(symbol) > 25:
        return jsonify({"error": "Simbolo non valido. Usa ad esempio BTC-USDT."}), 400
    if interval not in ALLOWED_INTERVALS:
        return jsonify({"error": "Intervallo temporale non valido."}), 400

    try:
        candles = get_klines(symbol, interval)
        signal = make_signal(candles)
        return jsonify({
            "symbol": symbol,
            "interval": interval,
            "candles": candles[-100:],
            "signal": signal,
        })
    except (requests.RequestException, ValueError, KeyError, RuntimeError) as exc:
        app.logger.exception("Errore nel recupero dati BingX")
        return jsonify({"error": f"Impossibile recuperare i dati BingX: {str(exc)}"}), 502


@app.get("/api/health")
def health():
    return jsonify({"status": "ok", "mode": "PUBLIC_DATA_ONLY_DEMO"})


if __name__ == "__main__":
    # Accessible from the Android device and, if configured, local network.
    # Debug is deliberately disabled.
    app.run(host="0.0.0.0", port=int(os.getenv("PORT", "5000")), debug=False)
