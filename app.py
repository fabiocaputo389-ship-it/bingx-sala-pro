import hashlib
import hmac
import os
import time
from urllib.parse import urlencode

from flask import Flask, jsonify, request, send_from_directory
import requests

app = Flask(__name__, static_folder=".", static_url_path="")

ENV_API_KEY = os.getenv("BINGX_API_KEY", "").strip()
ENV_API_SECRET = os.getenv("BINGX_API_SECRET", "").strip()
USE_DEMO = os.getenv("BINGX_DEMO", "false").lower() == "true"

BASE_URL = (
    "https://open-api-vst.bingx.com"
    if USE_DEMO
    else "https://open-api.bingx.com"
)


def get_credentials() -> tuple[str, str]:
    """Legge le credenziali inviate dalla Dashboard via header HTTP, con fallback alle env var."""
    ui_key = (request.headers.get("X-BX-APIKEY") or "").strip()
    ui_secret = (request.headers.get("X-BX-APISECRET") or "").strip()
    api_key = ui_key or ENV_API_KEY
    api_secret = ui_secret or ENV_API_SECRET
    return api_key, api_secret


def bingx_sign(secret: str, params: dict) -> tuple[str, str]:
    """Genera query string ordinata e firma HMAC-SHA256 richiesta da BingX OpenAPI."""
    clean_params = {k: v for k, v in params.items() if v is not None and v != ""}
    clean_params["timestamp"] = int(time.time() * 1000)
    clean_params.setdefault("recvWindow", 5000)
    sorted_items = sorted(clean_params.items(), key=lambda item: item[0])
    query_string = urlencode(sorted_items)
    signature = hmac.new(
        secret.encode("utf-8"),
        query_string.encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()
    return query_string, signature


def bingx_signed_request(method: str, path: str, extra_params: dict | None = None):
    """Esegue una richiesta firmata verso BingX Swap v2."""
    api_key, api_secret = get_credentials()
    if not api_key or not api_secret:
        return {
            "code": -1,
            "msg": "Inserisci API Key e API Secret sulla Dashboard prima di operare in Live.",
        }, 400

    query_string, signature = bingx_sign(api_secret, extra_params or {})
    url = f"{BASE_URL}{path}?{query_string}&signature={signature}"
    headers = {
        "X-BX-APIKEY": api_key,
        "Content-Type": "application/json",
    }

    try:
        resp = requests.request(method.upper(), url, headers=headers, timeout=12)
        try:
            data = resp.json()
        except ValueError:
            data = {"code": resp.status_code, "msg": resp.text}
        return data, resp.status_code
    except requests.RequestException as exc:
        return {"code": -2, "msg": f"Errore di rete verso BingX: {exc}"}, 502


def fetch_bingx_mark_or_last_price(symbol: str) -> float:
    """Recupera il prezzo corrente del contratto swap (es. BTC-USDT)."""
    url = f"{BASE_URL}/openApi/swap/v2/quote/price"
    resp = requests.get(url, params={"symbol": symbol}, timeout=10)
    payload = resp.json()
    data = payload.get("data")
    if isinstance(data, dict):
        return float(data.get("price") or data.get("lastPrice") or 0.0)
    if isinstance(data, list) and data:
        return float(data[0].get("price") or data[0].get("lastPrice") or 0.0)
    return 0.0


@app.after_request
def add_cors_headers(response):
    """Consente richieste anche se l'HTML viene aperto da origine locale diversa."""
    response.headers["Access-Control-Allow-Origin"] = "*"
    response.headers["Access-Control-Allow-Headers"] = "Content-Type, X-BX-APIKEY, X-BX-APISECRET"
    response.headers["Access-Control-Allow-Methods"] = "GET, POST, OPTIONS"
    return response


@app.route("/")
def index():
    return send_from_directory(".", "index.html")


@app.get("/api/bingx/health")
def bingx_health():
    api_key, api_secret = get_credentials()
    return jsonify({
        "ok": True,
        "mode": "DEMO_VST" if USE_DEMO else "LIVE",
        "baseUrl": BASE_URL,
        "keysProvided": bool(api_key and api_secret),
    })


@app.get("/api/bingx/ticker")
def bingx_ticker():
    symbol = request.args.get("symbol", "BTC-USDT").strip().upper()
    try:
        price = fetch_bingx_mark_or_last_price(symbol)
        return jsonify({"symbol": symbol, "price": price, "mode": "DEMO_VST" if USE_DEMO else "LIVE"})
    except Exception as exc:
        return jsonify({"code": -2, "symbol": symbol, "price": 0.0, "msg": str(exc)}), 502


@app.get("/api/bingx/account")
def bingx_account():
    data, status = bingx_signed_request("GET", "/openApi/swap/v2/user/balance")
    return jsonify(data), status


@app.get("/api/bingx/positions")
def bingx_positions():
    symbol = request.args.get("symbol", "").strip().upper()
    params = {"symbol": symbol} if symbol else {}
    data, status = bingx_signed_request("GET", "/openApi/swap/v2/user/positions", params)
    return jsonify(data), status


@app.post("/api/bingx/order")
def bingx_order():
    body = request.get_json(force=True, silent=True) or {}
    symbol = str(body.get("symbol", "BTC-USDT")).strip().upper()
    side = str(body.get("side", "BUY")).strip().upper()  # BUY | SELL
    position_side = str(body.get("positionSide", "LONG")).strip().upper()  # LONG | SHORT
    leverage = max(1, int(float(body.get("leverage", 1))))
    margin_usdt = float(body.get("marginUsdt", 0))

    if margin_usdt <= 0:
        return jsonify({"code": -1, "msg": "marginUsdt deve essere maggiore di 0"}), 400

    # 1. Imposta leva sul contratto
    bingx_signed_request(
        "POST",
        "/openApi/swap/v2/trade/leverage",
        {"symbol": symbol, "side": position_side, "leverage": leverage},
    )

    # 2. Legge prezzo corrente e calcola quantità stimata in coin
    try:
        price = fetch_bingx_mark_or_last_price(symbol)
    except Exception as exc:
        return jsonify({"code": -2, "msg": f"Errore lettura prezzo {symbol}: {exc}"}), 502

    if price <= 0:
        return jsonify({"code": -1, "msg": f"Prezzo non disponibile per {symbol}"}), 502

    quantity = round((margin_usdt * leverage) / price, 4)
    if quantity <= 0:
        return jsonify({"code": -1, "msg": "Quantità calcolata troppo piccola per il margine inserito"}), 400

    order_params = {
        "symbol": symbol,
        "side": side,
        "positionSide": position_side,
        "type": "MARKET",
        "quantity": quantity,
    }
    data, status = bingx_signed_request("POST", "/openApi/swap/v2/trade/order", order_params)
    return jsonify({
        "order": data,
        "quantity": quantity,
        "leverage": leverage,
        "referencePrice": price,
    }), status


@app.post("/api/bingx/close")
def bingx_close():
    body = request.get_json(force=True, silent=True) or {}
    symbol = str(body.get("symbol", "BTC-USDT")).strip().upper()
    position_side = str(body.get("positionSide", "LONG")).strip().upper()
    quantity = float(body.get("quantity", 0))

    if quantity <= 0:
        return jsonify({"code": -1, "msg": "quantity deve essere maggiore di 0"}), 400

    close_side = "SELL" if position_side == "LONG" else "BUY"
    data, status = bingx_signed_request(
        "POST",
        "/openApi/swap/v2/trade/order",
        {
            "symbol": symbol,
            "side": close_side,
            "positionSide": position_side,
            "type": "MARKET",
            "quantity": quantity,
        },
    )
    return jsonify(data), status


if __name__ == "__main__":
    port = int(os.getenv("PORT", "5000"))
    print(f"Hodlie BingX Bridge avviato su http://127.0.0.1:{port} ({'DEMO_VST' if USE_DEMO else 'LIVE'})")
    app.run(host="127.0.0.1", port=port, debug=False)
