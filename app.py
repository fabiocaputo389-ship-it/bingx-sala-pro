import os
import time
import hmac
import hashlib
import urllib.parse
import requests
from dotenv import load_dotenv
from flask import Flask, request, jsonify, send_from_directory

load_dotenv()

app = Flask(__name__, static_folder=".", static_url_path="")

BINGX_BASE_URL = os.getenv("BINGX_BASE_URL", "https://open-api.bingx.com").rstrip("/")
BINGX_API_KEY = os.getenv("BINGX_API_KEY", "").strip()
BINGX_SECRET_KEY = os.getenv("BINGX_SECRET_KEY", "").strip()
PORT = int(os.getenv("PORT", "5050"))


def bingx_sign(params: dict, secret: str) -> str:
    ordered = sorted(params.items(), key=lambda x: x[0])
    query = urllib.parse.urlencode(ordered)
    return hmac.new(
        secret.encode("utf-8"),
        query.encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()


def get_override_creds():
    key = request.headers.get("X-Bingx-Api-Key", "").strip()
    sec = request.headers.get("X-Bingx-Secret-Key", "").strip()
    return (key or None), (sec or None)


def bingx_request(
    method: str,
    path: str,
    params: dict | None = None,
    signed: bool = True,
    api_key: str | None = None,
    secret_key: str | None = None,
):
    key = (api_key or BINGX_API_KEY).strip()
    sec = (secret_key or BINGX_SECRET_KEY).strip()

    if signed and (not key or not sec):
        raise ValueError(
            "Credenziali BingX mancanti: imposta BINGX_API_KEY e BINGX_SECRET_KEY in .env oppure passa gli header API."
        )

    p = {k: v for k, v in (params or {}).items() if v is not None and v != ""}
    headers = {}
    if key:
        headers["X-BX-APIKEY"] = key

    if signed:
        p["timestamp"] = int(time.time() * 1000)
        p["recvWindow"] = int(os.getenv("BINGX_RECV_WINDOW", "10000"))
        p["signature"] = bingx_sign(p, sec)

    query = urllib.parse.urlencode(p)
    url = f"{BINGX_BASE_URL}{path}" + (f"?{query}" if query else "")
    resp = requests.request(method.upper(), url, headers=headers, timeout=15)
    resp.raise_for_status()
    return resp.json()


def normalize_symbol(raw_symbol: str) -> str:
    s = (raw_symbol or "BTC-USDT").strip().upper().replace("/", "")
    if "-" not in s:
        if s.endswith("USDT"):
            s = f"{s[:-4]}-USDT"
        elif s.endswith("USDC"):
            s = f"{s[:-4]}-USDC"
    return s


@app.get("/")
def serve_index():
    return send_from_directory(".", "index.html")


@app.get("/api/bingx/health")
def api_health():
    ov_key, ov_sec = get_override_creds()
    has_keys = bool((ov_key and ov_sec) or (BINGX_API_KEY and BINGX_SECRET_KEY))
    return jsonify({
        "ok": True,
        "has_keys": has_keys,
        "env_configured": bool(BINGX_API_KEY and BINGX_SECRET_KEY),
        "base_url": BINGX_BASE_URL,
        "port": PORT,
    })


@app.get("/api/bingx/ticker")
def api_ticker():
    symbol = normalize_symbol(request.args.get("symbol", "BTC-USDT"))
    try:
        data = bingx_request("GET", "/openApi/swap/v2/quote/ticker", {"symbol": symbol}, signed=False)
        return jsonify(data)
    except Exception as e:
        return jsonify({"code": -1, "msg": str(e)}), 500


@app.get("/api/bingx/contracts")
def api_contracts():
    try:
        data = bingx_request("GET", "/openApi/swap/v2/quote/contracts", {}, signed=False)
        return jsonify(data)
    except Exception as e:
        return jsonify({"code": -1, "msg": str(e)}), 500


@app.get("/api/bingx/balance")
def api_balance():
    ov_key, ov_sec = get_override_creds()
    try:
        data = bingx_request(
            "GET",
            "/openApi/swap/v2/user/balance",
            {},
            signed=True,
            api_key=ov_key,
            secret_key=ov_sec,
        )
        return jsonify(data)
    except Exception as e:
        return jsonify({"code": -1, "msg": str(e)}), 500


@app.get("/api/bingx/positions")
def api_positions():
    ov_key, ov_sec = get_override_creds()
    symbol_arg = request.args.get("symbol", "").strip()
    params = {"symbol": normalize_symbol(symbol_arg)} if symbol_arg else {}
    try:
        data = bingx_request(
            "GET",
            "/openApi/swap/v2/user/positions",
            params,
            signed=True,
            api_key=ov_key,
            secret_key=ov_sec,
        )
        return jsonify(data)
    except Exception as e:
        return jsonify({"code": -1, "msg": str(e)}), 500


@app.get("/api/bingx/allOrders")
def api_all_orders():
    ov_key, ov_sec = get_override_creds()
    symbol = normalize_symbol(request.args.get("symbol", "BTC-USDT"))
    limit = int(request.args.get("limit", "25"))
    try:
        data = bingx_request(
            "GET",
            "/openApi/swap/v2/trade/allOrders",
            {"symbol": symbol, "limit": limit},
            signed=True,
            api_key=ov_key,
            secret_key=ov_sec,
        )
        return jsonify(data)
    except Exception as e:
        return jsonify({"code": -1, "msg": str(e)}), 500


@app.post("/api/bingx/leverage")
def api_set_leverage():
    ov_key, ov_sec = get_override_creds()
    body = request.get_json(force=True) or {}
    symbol = normalize_symbol(str(body.get("symbol", "BTC-USDT")))
    side = str(body.get("side", "LONG")).strip().upper()
    leverage = max(1, int(float(body.get("leverage", 1))))
    try:
        data = bingx_request(
            "POST",
            "/openApi/swap/v2/trade/leverage",
            {"symbol": symbol, "side": side, "leverage": leverage},
            signed=True,
            api_key=ov_key,
            secret_key=ov_sec,
        )
        return jsonify(data)
    except Exception as e:
        return jsonify({"code": -1, "msg": str(e)}), 500


@app.post("/api/bingx/order")
def api_order():
    ov_key, ov_sec = get_override_creds()
    body = request.get_json(force=True) or {}
    symbol = normalize_symbol(str(body.get("symbol", "BTC-USDT")))
    side = str(body.get("side", "BUY")).strip().upper()
    position_side = str(body.get("positionSide", "LONG")).strip().upper()
    order_type = str(body.get("type", "MARKET")).strip().upper()
    quantity = body.get("quantity")
    leverage = body.get("leverage")
    reduce_only = body.get("reduceOnly")

    if quantity is None or float(quantity) <= 0:
        return jsonify({"code": -1, "msg": "Quantità ordine non valida."}), 400

    try:
        if leverage is not None and float(leverage) >= 1 and not reduce_only:
            bingx_request(
                "POST",
                "/openApi/swap/v2/trade/leverage",
                {
                    "symbol": symbol,
                    "side": position_side,
                    "leverage": max(1, int(round(float(leverage)))),
                },
                signed=True,
                api_key=ov_key,
                secret_key=ov_sec,
            )

        order_params = {
            "symbol": symbol,
            "side": side,
            "positionSide": position_side,
            "type": order_type,
            "quantity": float(quantity),
        }
        if reduce_only:
            order_params["reduceOnly"] = "true"

        res = bingx_request(
            "POST",
            "/openApi/swap/v2/trade/order",
            order_params,
            signed=True,
            api_key=ov_key,
            secret_key=ov_sec,
        )
        return jsonify(res)
    except Exception as e:
        return jsonify({"code": -1, "msg": str(e)}), 500


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=PORT, debug=False)
