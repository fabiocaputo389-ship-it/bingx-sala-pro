import os
import time
from flask import Flask, jsonify, render_template, request

app = Flask(__name__)

# Stato globale dell'interruttore Trading Automatico AI (parte sempre disattivato)
AUTO_TRADE_ENABLED = False

# Configurazione rischio (usata solo per il calcolo dei livelli SL/TP sul simbolo attivo)
DEFAULT_SL_PCT = 0.015   # 1.5%
DEFAULT_TP1_PCT = 0.022  # 2.2%
DEFAULT_TP2_PCT = 0.035  # 3.5%

# Prezzi/dati di fallback (sostituisci fetch_market_snapshot con la chiamata reale a BingX Swap v2)
MOCK_MARKETS = {
    "1000PEPEUSDT": {"price": 0.0034704, "rsi": 73.8, "ema9_gt_ema21": True},
    "DOGEUSDT": {"price": 0.38420, "rsi": 58.4, "ema9_gt_ema21": True},
    "GALAUSDT": {"price": 0.03615, "rsi": 64.2, "ema9_gt_ema21": False},
    "HMSTRUSDT": {"price": 0.00412, "rsi": 61.0, "ema9_gt_ema21": False},
    "LINKUSDT": {"price": 18.420, "rsi": 54.7, "ema9_gt_ema21": True},
    "LUNCUSDT": {"price": 0.0001045, "rsi": 59.1, "ema9_gt_ema21": True},
    "SOLUSDT": {"price": 218.50, "rsi": 56.3, "ema9_gt_ema21": True},
    "ADAUSDT": {"price": 0.7820, "rsi": 62.8, "ema9_gt_ema21": False},
}


def normalize_symbol(symbol: str) -> str:
    """Normalizza formati tipo '1000PEPE-USDT' -> '1000PEPEUSDT'."""
    if not symbol:
        return "1000PEPEUSDT"
    return symbol.replace("-", "").replace("/", "").upper().strip()


def format_price(value: float, reference_price: float) -> float:
    """Adatta i decimali in base all'ordine di grandezza del prezzo reale."""
    if reference_price < 0.001:
        decimals = 7
    elif reference_price < 1:
        decimals = 5
    elif reference_price < 50:
        decimals = 3
    else:
        decimals = 1
    return round(float(value), decimals)


def fetch_market_snapshot(symbol: str) -> dict:
    """
    Recupera prezzo mark/ultimo e indicatori per il simbolo richiesto.
    Collega qui il tuo endpoint BingX Swap v2 (/openApi/swap/v2/quote/price o ticker).
    """
    clean_symbol = normalize_symbol(symbol)
    base = MOCK_MARKETS.get(clean_symbol, MOCK_MARKETS["1000PEPEUSDT"]).copy()
    base["symbol"] = clean_symbol
    base["timestamp"] = int(time.time())
    return base


def compute_signal_and_levels(snapshot: dict, side: str = "LONG") -> dict:
    """
    Calcola segnale e livelli SL/TP proporzionati al prezzo reale del simbolo selezionato.
    """
    price = float(snapshot["price"])
    rsi = float(snapshot["rsi"])
    ema_bull = bool(snapshot["ema9_gt_ema21"])

    direction = side.upper() if side and side.upper() in ("LONG", "SHORT") else (
        "LONG" if ema_bull else "SHORT"
    )

    if direction == "LONG":
        sl = price * (1.0 - DEFAULT_SL_PCT)
        tp1 = price * (1.0 + DEFAULT_TP1_PCT)
        tp2 = price * (1.0 + DEFAULT_TP2_PCT)
    else:
        sl = price * (1.0 + DEFAULT_SL_PCT)
        tp1 = price * (1.0 - DEFAULT_TP1_PCT)
        tp2 = price * (1.0 - DEFAULT_TP2_PCT)

    trend_label = (
        f"{'Trend rialzista EMA9>EMA21' if ema_bull else 'Trend ribassista EMA9<EMA21'} "
        f"• RSI {rsi:.1f} | SL {format_price(sl, price)} | "
        f"TP1 {format_price(tp1, price)} | TP2 {format_price(tp2, price)} (1:1.50)"
    )

    return {
        "direction": direction,
        "rsi": rsi,
        "overbought": rsi >= 70.0,
        "oversold": rsi <= 30.0,
        "sl": format_price(sl, price),
        "tp1": format_price(tp1, price),
        "tp2": format_price(tp2, price),
        "summary": trend_label,
    }


def execute_auto_trade_if_enabled(order_payload: dict) -> dict:
    """
    Invia ordini su BingX SOLO se AUTO_TRADE_ENABLED è True.
    """
    global AUTO_TRADE_ENABLED
    if not AUTO_TRADE_ENABLED:
        return {
            "executed": False,
            "reason": "Trading Automatico AI disattivato dall'utente",
        }

    # TODO: Inserisci qui la chiamata autenticata (HMAC-SHA256) a BingX Swap v2
    _api_key = os.getenv("BINGX_API_KEY", "")
    _api_secret = os.getenv("BINGX_API_SECRET", "")
    return {
        "executed": True,
        "order": order_payload,
    }


@app.route("/")
def index():
    return render_template("index.html")


@app.route("/api/auto-trade", methods=["GET", "POST"])
def api_auto_trade():
    global AUTO_TRADE_ENABLED
    if request.method == "POST":
        payload = request.get_json(silent=True) or {}
        AUTO_TRADE_ENABLED = bool(payload.get("enabled", False))
    return jsonify({"enabled": AUTO_TRADE_ENABLED})


@app.route("/api/live-ticker")
def api_live_ticker():
    raw_symbol = request.args.get("symbol", "1000PEPEUSDT")
    requested_side = request.args.get("side", "")
    snapshot = fetch_market_snapshot(raw_symbol)
    signal = compute_signal_and_levels(snapshot, side=requested_side)

    positions_and_signals = []
    for sym, data in MOCK_MARKETS.items():
        s_snap = {"symbol": sym, **data}
        s_sig = compute_signal_and_levels(s_snap)
        # Esempio di dimensione in USDT (evita quantità sfasate rispetto al prezzo)
        notional_usdt = round(100.0 / max(data["price"], 1e-8), 4) if data["price"] >= 1 else round(500.0, 2)
        positions_and_signals.append({
            "symbol": sym,
            "side": s_sig["direction"],
            "size": notional_usdt,
            "mark_price": data["price"],
            "rsi": data["rsi"],
            "sl": s_sig["sl"],
            "tp": s_sig["tp2"],
        })

    return jsonify({
        "symbol": snapshot["symbol"],
        "price": snapshot["price"],
        "signal": signal,
        "auto_trade_enabled": AUTO_TRADE_ENABLED,
        "rows": positions_and_signals,
    })


@app.route("/api/execute-signal", methods=["POST"])
def api_execute_signal():
    payload = request.get_json(silent=True) or {}
    symbol = normalize_symbol(payload.get("symbol", "1000PEPEUSDT"))
    side = str(payload.get("side", "LONG")).upper()
    snapshot = fetch_market_snapshot(symbol)
    signal = compute_signal_and_levels(snapshot, side=side)

    result = execute_auto_trade_if_enabled({
        "symbol": symbol,
        "side": side,
        "price": snapshot["price"],
        "sl": signal["sl"],
        "tp": signal["tp2"],
    })
    return jsonify(result), (200 if result.get("executed") else 409)


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=5000, debug=True)
