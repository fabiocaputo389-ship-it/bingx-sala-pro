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
    ui_key = (request.headers.get("X-BX-APIKEY") or "").strip()
    ui_secret = (request.headers.get("X-BX-APISECRET") or "").strip()
    api_key = ui_key or ENV_API_KEY
    api_secret = ui_secret or ENV_API_SECRET
    return api_key, api_secret


def bingx_sign(secret: str, params: dict) -> tuple[str, str]:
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
    api_key, api_secret = get_credentials()
    if not api_key or not api_secret:
        return {
            "code": -1,
            "msg": "Inserisci API Key e API Secret sulla Dashboard prima di operare in Live.",
        }, 400

    query_string, signature = bingx_sign(api_secret, extra_params or {})
    url = f"{BASE_URL}{path}?{query_string}&signature={signature}"
    headers = {"X-BX-APIKEY": api_key}

    resp = requests.request(method.upper(), url, headers=headers, timeout=12)
    try:
        data = resp.json()
    except ValueError:
        data = {"code": resp.status_code, "msg": resp.text}
    return data, resp.status_code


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
    url = f"{BASE_URL}/openApi/swap/v2/quote/price"
    resp = requests.get(url, params={"symbol": symbol}, timeout=10)
    payload = resp.json()
    price = 0.0
    data = payload.get("data")
    if isinstance(data, dict):
        price = float(data.get("price") or data.get("lastPrice") or 0.0)
    elif isinstance(data, list) and data:
        price = float(data[0].get("price") or data[0].get("lastPrice") or 0.0)
    return jsonify({"symbol": symbol, "price": price, "raw": payload}), resp.status_code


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
    side = str(body.get("side", "BUY")).strip().upper()
    position_side = str(body.get("positionSide", "LONG")).strip().upper()
    leverage = int(float(body.get("leverage", 1)))
    margin_usdt = float(body.get("marginUsdt", 0))

    if margin_usdt <= 0:
        return jsonify({"code": -1, "msg": "marginUsdt deve essere maggiore di 0"}), 400

    bingx_signed_request(
        "POST",
        "/openApi/swap/v2/trade/leverage",
        {"symbol": symbol, "side": position_side, "leverage": max(1, leverage)},
    )

    t_resp = requests.get(f"{BASE_URL}/openApi/swap/v2/quote/price", params={"symbol": symbol}, timeout=10).json()
    t_data = t_resp.get("data") or {}
    price = float(t_data.get("price") or t_data.get("lastPrice") or 0.0)
    if price <= 0:
        return jsonify({"code": -1, "msg": f"Impossibile leggere il prezzo per {symbol}"}), 502

    quantity = round((margin_usdt * max(1, leverage)) / price, 4)
    order_params = {
        "symbol": symbol,
        "side": side,
        "positionSide": position_side,
        "type": "MARKET",
        "quantity": quantity,
    }
    data, status = bingx_signed_request("POST", "/openApi/swap/v2/trade/order", order_params)
    return jsonify({"order": data, "quantity": quantity, "referencePrice": price}), status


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
    app.run(host="127.0.0.1", port=5000, debug=False)
