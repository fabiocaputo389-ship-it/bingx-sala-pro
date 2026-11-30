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

BINGX_BASE = os.environ.get("BINGX_BASE_URL", "https://open-api.bingx.com").rstrip("/")


def read_userland_keys():
    """Legge le API key/secret dalle variabili d'ambiente del terminale UserLAnd."""
    env_key = (os.environ.get("BINGX_API_KEY") or "").strip()
    env_secret = (
        os.environ.get("BINGX_SECRET_KEY")
        or os.environ.get("BINGX_API_SECRET")
        or ""
    ).strip()

    hdr_key = (request.headers.get("X-BX-APIKEY") or "").strip()
    hdr_secret = (request.headers.get("X-BX-APISECRET") or "").strip()

    api_key = hdr_key or env_key
    api_secret = hdr_secret or env_secret
    source = "userland_env" if (env_key and env_secret and not hdr_key) else (
        "header+userland_env" if (hdr_key or hdr_secret) else "missing"
    )
    return api_key, api_secret, source


def sign_query(params: dict, secret: str) -> str:
    sorted_items = sorted((k, v) for k, v in params.items() if v is not None and v != "")
    query_str = urlencode(sorted_items)
    sig = hmac.new(secret.encode("utf-8"), query_str.encode("utf-8"), hashlib.sha256).hexdigest()
    return f"{query_str}&signature={sig}"


def mask_value(val: str) -> str:
    if not val:
        return "NON IMPOSTATA"
    if len(val) <= 10:
        return "***"
    return f"{val[:6]}...{val[-5:]}"


@app.route("/")
def index():
    return send_from_directory(".", "index.html")


@app.route("/api/bingx/env-status")
def bingx_env_status():
    """Restituisce lo stato delle chiavi lette dall'ambiente UserLAnd (mascherate)."""
    env_key = (os.environ.get("BINGX_API_KEY") or "").strip()
    env_secret = (
        os.environ.get("BINGX_SECRET_KEY")
        or os.environ.get("BINGX_API_SECRET")
        or ""
    ).strip()
    return jsonify({
        "ok": True,
        "hasEnvKey": bool(env_key),
        "hasEnvSecret": bool(env_secret),
        "maskedKey": mask_value(env_key),
        "maskedSecret": mask_value(env_secret),
        "secretVarName": "BINGX_SECRET_KEY" if os.environ.get("BINGX_SECRET_KEY") else (
            "BINGX_API_SECRET" if os.environ.get("BINGX_API_SECRET") else "BINGX_SECRET_KEY"
        ),
    })


@app.route("/api/bingx/ticker")
def bingx_ticker():
    symbol = request.args.get("symbol", "BTC-USDT")
    try:
        r = requests.get(f"{BINGX_BASE}/openApi/swap/v2/quote/ticker", params={"symbol": symbol}, timeout=10)
        data = r.json()
        price = None
        if isinstance(data, dict) and isinstance(data.get("data"), dict):
            price = data["data"].get("lastPrice")
        return jsonify({"code": data.get("code", 0), "price": price, "data": data.get("data")})
    except Exception as e:
        return jsonify({"code": -1, "msg": str(e)}), 502


@app.route("/api/bingx/account")
def bingx_account():
    api_key, api_secret, source = read_userland_keys()
    if not api_key or not api_secret:
        return jsonify({"code": -1, "msg": "API Key / Secret mancanti (UserLAnd env o header)", "source": source}), 400
    params = {"timestamp": int(time.time() * 1000)}
    signed = sign_query(params, api_secret)
    url = f"{BINGX_BASE}/openApi/swap/v2/user/balance?{signed}"
    try:
        r = requests.get(url, headers={"X-BX-APIKEY": api_key}, timeout=10)
        payload = r.json()
        if isinstance(payload, dict):
            payload["keySource"] = source
        return jsonify(payload)
    except Exception as e:
        return jsonify({"code": -1, "msg": str(e), "keySource": source}), 502


@app.route("/api/bingx/positions")
def bingx_positions():
    api_key, api_secret, source = read_userland_keys()
    if not api_key or not api_secret:
        return jsonify({"code": -1, "msg": "API Key / Secret mancanti", "source": source}), 400
    params = {"timestamp": int(time.time() * 1000)}
    signed = sign_query(params, api_secret)
    url = f"{BINGX_BASE}/openApi/swap/v2/user/positions?{signed}"
    try:
        r = requests.get(url, headers={"X-BX-APIKEY": api_key}, timeout=10)
        payload = r.json()
        if isinstance(payload, dict):
            payload["keySource"] = source
        return jsonify(payload)
    except Exception as e:
        return jsonify({"code": -1, "msg": str(e), "keySource": source}), 502


@app.route("/api/bingx/order", methods=["POST"])
def bingx_order():
    api_key, api_secret, source = read_userland_keys()
    if not api_key or not api_secret:
        return jsonify({"code": -1, "msg": "API Key / Secret mancanti", "source": source}), 400

    body = request.get_json(force=True) or {}
    symbol = body.get("symbol", "BTC-USDT")
    side = body.get("side", "BUY")
    position_side = body.get("positionSide", "LONG")
    leverage = max(1, int(body.get("leverage", 1)))
    margin_usdt = float(body.get("marginUsdt", 50))

    headers = {"X-BX-APIKEY": api_key}

    lev_params = {
        "symbol": symbol,
        "side": position_side,
        "leverage": leverage,
        "timestamp": int(time.time() * 1000),
    }
    try:
        requests.post(
            f"{BINGX_BASE}/openApi/swap/v2/trade/leverage?{sign_query(lev_params, api_secret)}",
            headers=headers,
            timeout=10,
        )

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
        payload = r.json()
        if isinstance(payload, dict):
            payload["keySource"] = source
        return jsonify(payload)
    except Exception as e:
        return jsonify({"code": -1, "msg": str(e), "keySource": source}), 502


@app.route("/api/bingx/close", methods=["POST"])
def bingx_close():
    api_key, api_secret, source = read_userland_keys()
    if not api_key or not api_secret:
        return jsonify({"code": -1, "msg": "API Key / Secret mancanti", "source": source}), 400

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
    try:
        r = requests.post(
            f"{BINGX_BASE}/openApi/swap/v2/trade/order?{sign_query(order_params, api_secret)}",
            headers={"X-BX-APIKEY": api_key},
            timeout=10,
        )
        payload = r.json()
        if isinstance(payload, dict):
            payload["keySource"] = source
        return jsonify(payload)
    except Exception as e:
        return jsonify({"code": -1, "msg": str(e), "keySource": source}), 502


if __name__ == "__main__":
    host = os.environ.get("FLASK_HOST", "0.0.0.0")
    port = int(os.environ.get("FLASK_PORT", "5050"))
    app.run(host=host, port=port, debug=False)
