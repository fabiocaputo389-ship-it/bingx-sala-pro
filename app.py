import hashlib
import hmac
import os
import time
from urllib.parse import urlencode

import requests
from flask import Flask, jsonify, request, send_from_directory
from flask_cors import CORS

app = Flask(__name__, static_folder=".")
CORS(app)

BINGX_BASE = os.environ.get("BINGX_BASE_URL", "https://open-api.bingx.com")
DEFAULT_API_KEY = os.environ.get("BINGX_API_KEY", "")
DEFAULT_API_SECRET = os.environ.get("BINGX_API_SECRET", "")


def get_keys():
    api_key = request.headers.get("X-BX-APIKEY") or DEFAULT_API_KEY
    api_secret = request.headers.get("X-BX-APISECRET") or DEFAULT_API_SECRET
    return api_key.strip(), api_secret.strip()


def sign_query(params: dict, secret: str) -> str:
    sorted_items = sorted((k, v) for k, v in params.items() if v is not None and v != "")
    query_str = urlencode(sorted_items)
    sig = hmac.new(secret.encode("utf-8"), query_str.encode("utf-8"), hashlib.sha256).hexdigest()
    return f"{query_str}&signature={sig}"


@app.route("/")
def index():
    return send_from_directory(".", "index.html")


@app.route("/api/bingx/ticker")
def bingx_ticker():
    symbol = request.args.get("symbol", "BTC-USDT")
    r = requests.get(f"{BINGX_BASE}/openApi/swap/v2/quote/ticker", params={"symbol": symbol}, timeout=10)
    data = r.json()
    price = None
    if isinstance(data, dict) and isinstance(data.get("data"), dict):
        price = data["data"].get("lastPrice")
    return jsonify({"code": data.get("code", 0), "price": price, "data": data.get("data")})


@app.route("/api/bingx/account")
def bingx_account():
    api_key, api_secret = get_keys()
    if not api_key or not api_secret:
        return jsonify({"code": -1, "msg": "API Key / Secret mancanti"}), 400
    params = {"timestamp": int(time.time() * 1000)}
    signed = sign_query(params, api_secret)
    url = f"{BINGX_BASE}/openApi/swap/v2/user/balance?{signed}"
    r = requests.get(url, headers={"X-BX-APIKEY": api_key}, timeout=10)
    return jsonify(r.json())


@app.route("/api/bingx/order", methods=["POST"])
def bingx_order():
    api_key, api_secret = get_keys()
    if not api_key or not api_secret:
        return jsonify({"code": -1, "msg": "API Key / Secret mancanti"}), 400

    body = request.get_json(force=True) or {}
    symbol = body.get("symbol", "BTC-USDT")
    side = body.get("side", "BUY")
    position_side = body.get("positionSide", "LONG")
    leverage = int(body.get("leverage", 1))
    margin_usdt = float(body.get("marginUsdt", 50))

    headers = {"X-BX-APIKEY": api_key}

    # 1. Imposta leva sul contratto
    lev_params = {
        "symbol": symbol,
        "side": position_side,
        "leverage": leverage,
        "timestamp": int(time.time() * 1000),
    }
    requests.post(
        f"{BINGX_BASE}/openApi/swap/v2/trade/leverage?{sign_query(lev_params, api_secret)}",
        headers=headers,
        timeout=10,
    )

    # 2. Recupera prezzo attuale per calcolare quantità contratti
    tk = requests.get(f"{BINGX_BASE}/openApi/swap/v2/quote/ticker", params={"symbol": symbol}, timeout=10).json()
    last_price = float((tk.get("data") or {}).get("lastPrice") or 0)
    if last_price <= 0:
        return jsonify({"code": -1, "msg": "Impossibile leggere il prezzo di mercato"}), 400

    qty = round((margin_usdt * leverage) / last_price, 4)
    if qty <= 0:
        return jsonify({"code": -1, "msg": "Quantità troppo piccola per il margine impostato"}), 400

    order_params = {
        "symbol": symbol,
        "side": side,
        "positionSide": position_side,
        "type": "MARKET",
        "quantity": qty,
        "timestamp": int(time.time() * 1000),
    }
    r = requests.post(
        f"{BINGX_BASE}/openApi/swap/v2/trade/order?{sign_query(order_params, api_secret)}",
        headers=headers,
        timeout=10,
    )
    return jsonify(r.json())


@app.route("/api/bingx/close", methods=["POST"])
def bingx_close():
    api_key, api_secret = get_keys()
    if not api_key or not api_secret:
        return jsonify({"code": -1, "msg": "API Key / Secret mancanti"}), 400

    body = request.get_json(force=True) or {}
    symbol = body.get("symbol", "BTC-USDT")
    position_side = body.get("positionSide", "LONG")
    qty = float(body.get("quantity", 0))
    if qty <= 0:
        return jsonify({"code": -1, "msg": "Quantità chiusura non valida"}), 400

    side = "SELL" if position_side == "LONG" else "BUY"
    order_params = {
        "symbol": symbol,
        "side": side,
        "positionSide": position_side,
        "type": "MARKET",
        "quantity": qty,
        "timestamp": int(time.time() * 1000),
    }
    r = requests.post(
        f"{BINGX_BASE}/openApi/swap/v2/trade/order?{sign_query(order_params, api_secret)}",
        headers={"X-BX-APIKEY": api_key},
        timeout=10,
    )
    return jsonify(r.json())


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=5050, debug=False)
