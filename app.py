import hashlib
import hmac
import os
import time
from urllib.parse import urlencode
from flask import Flask, jsonify, request, send_from_directory
from dotenv import load_dotenv
import requests

load_dotenv()

app = Flask(__name__, static_folder=".", static_url_path="")

BINGX_BASE_URL = os.getenv("BINGX_BASE_URL", "https://open-api.bingx.com").rstrip("/")
DEFAULT_API_KEY = os.getenv("BINGX_API_KEY", "").strip()
DEFAULT_API_SECRET = os.getenv("BINGX_API_SECRET", "").strip()


def get_creds():
    api_key = request.headers.get("X-BX-APIKEY", DEFAULT_API_KEY).strip()
    api_secret = request.headers.get("X-BX-APISECRET", DEFAULT_API_SECRET).strip()
    return api_key, api_secret


def sign_params(params: dict) -> str:
    clean = {k: str(v) for k, v in params.items() if v is not None and str(v) != ""}
    clean["timestamp"] = str(int(time.time() * 1000))
    ordered = sorted(clean.items(), key=lambda x: x[0])
    query_string = urlencode(ordered)
    signature = hmac.new(
        DEFAULT_API_SECRET.encode("utf-8"),
        query_string.encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()
    return f"{query_string}&signature={signature}"


def bingx_signed_request(method: str, path: str, params: dict = None, api_key: str = "", api_secret: str = ""):
    if not api_key or not api_secret:
        return 401, {"code": 401, "msg": "Chiave API o Secret BingX mancanti"}

    clean = {k: str(v) for k, v in (params or {}).items() if v is not None and str(v) != ""}
    clean["timestamp"] = str(int(time.time() * 1000))
    ordered = sorted(clean.items(), key=lambda x: x[0])
    query_string = urlencode(ordered)
    signature = hmac.new(api_secret.encode("utf-8"), query_string.encode("utf-8"), hashlib.sha256).hexdigest()
    url = f"{BINGX_BASE_URL}{path}?{query_string}&signature={signature}"

    headers = {"X-BX-APIKEY": api_key}
    resp = requests.request(method, url, headers=headers, timeout=10)
    try:
        data = resp.json()
    except ValueError:
        data = {"code": resp.status_code, "msg": resp.text}
    return resp.status_code, data


@app.route("/")
def serve_index():
    if os.path.exists("index.html"):
        return send_from_directory(".", "index.html")
    if os.path.exists("templates/index.html"):
        return send_from_directory("templates", "index.html")
    return "index.html non trovato", 404


@app.route("/api/bingx/ticker")
def bingx_ticker():
    symbol = request.args.get("symbol", "BTC-USDT")
    try:
        r = requests.get(f"{BINGX_BASE_URL}/openApi/swap/v2/quote/price", params={"symbol": symbol}, timeout=8)
        data = r.json()
        price = float(data.get("data", {}).get("price") or data.get("data", {}).get("lastPrice") or 0)
        return jsonify({**data, "symbol": symbol, "price": price}), r.status_code
    except Exception as exc:
        return jsonify({"code": -1, "msg": str(exc)}), 502


@app.route("/api/bingx/account")
def bingx_account():
    api_key, api_secret = get_creds()
    status, data = bingx_signed_request("GET", "/openApi/swap/v2/user/balance", {}, api_key, api_secret)
    return jsonify(data), status


@app.route("/api/bingx/order", methods=["POST"])
def bingx_order():
    api_key, api_secret = get_creds()
    body = request.get_json(silent=True) or {}
    symbol = body.get("symbol", "BTC-USDT")
    side = body.get("side", "BUY")
    position_side = body.get("positionSide", "LONG")
    leverage = max(1, min(20, int(float(body.get("leverage", 1)))))
    margin_usdt = float(body.get("marginUsdt", 100))

    bingx_signed_request(
        "POST",
        "/openApi/swap/v2/trade/leverage",
        {"symbol": symbol, "side": position_side, "leverage": leverage},
        api_key,
        api_secret,
    )

    try:
        tk = requests.get(f"{BINGX_BASE_URL}/openApi/swap/v2/quote/price", params={"symbol": symbol}, timeout=8).json()
        mark_price = float(tk.get("data", {}).get("price") or 0)
    except Exception:
        mark_price = 0.0

    notional = max(5.0, margin_usdt * leverage)
    qty = round(notional / mark_price, 4) if mark_price > 0 else 0.001

    status, data = bingx_signed_request(
        "POST",
        "/openApi/swap/v2/trade/order",
        {
            "symbol": symbol,
            "side": side,
            "positionSide": position_side,
            "type": "MARKET",
            "quantity": qty,
        },
        api_key,
        api_secret,
    )
    return jsonify({**data, "computedQuantity": qty, "leverage": leverage}), status


@app.route("/api/bingx/close", methods=["POST"])
def bingx_close():
    api_key, api_secret = get_creds()
    body = request.get_json(silent=True) or {}
    symbol = body.get("symbol", "BTC-USDT")
    position_side = body.get("positionSide", "LONG")
    qty = max(0.0001, float(body.get("quantity", 0.001)))
    close_side = "BUY" if position_side == "SHORT" else "SELL"

    status, data = bingx_signed_request(
        "POST",
        "/openApi/swap/v2/trade/order",
        {
            "symbol": symbol,
            "side": close_side,
            "positionSide": position_side,
            "type": "MARKET",
            "quantity": qty,
        },
        api_key,
        api_secret,
    )
    return jsonify(data), status


if __name__ == "__main__":
    port = int(os.getenv("PORT", "5000"))
    app.run(host="0.0.0.0", port=port, debug=True)
