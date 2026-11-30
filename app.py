import hashlib
import hmac
import json
import os
import time
from urllib.parse import urlencode
import urllib.error
import urllib.request

from flask import Flask, jsonify, request, send_from_directory

app = Flask(__name__, static_folder=".", static_url_path="")

BINGX_BASE_URL = os.getenv("BINGX_BASE_URL", "https://open-api.bingx.com").rstrip("/")
DEFAULT_API_KEY = os.getenv("BINGX_API_KEY", "").strip()
DEFAULT_SECRET_KEY = os.getenv("BINGX_SECRET_KEY", "").strip()


def resolve_credentials():
    api_key = request.headers.get("X-Bingx-Api-Key", "").strip() or DEFAULT_API_KEY
    secret_key = request.headers.get("X-Bingx-Secret-Key", "").strip() or DEFAULT_SECRET_KEY
    return api_key, secret_key


def sign_query(params: dict, secret_key: str) -> str:
    clean_params = {k: v for k, v in params.items() if v is not None and v != ""}
    if "timestamp" not in clean_params:
        clean_params["timestamp"] = str(int(time.time() * 1000))
    # Ordine deterministico dei parametri per la firma HMAC-SHA256
    sorted_items = sorted(clean_params.items(), key=lambda item: item[0])
    query_string = urlencode(sorted_items)
    signature = hmac.new(
        secret_key.encode("utf-8"),
        query_string.encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()
    return f"{query_string}&signature={signature}"


def bingx_request(method: str, path: str, params: dict = None, signed: bool = True):
    params = dict(params or {})
    headers = {
        "User-Agent": "HodlieHumanoidFleet/9.0",
        "Accept": "application/json",
    }

    if signed:
        api_key, secret_key = resolve_credentials()
        if not api_key or not secret_key:
            return {
                "code": 401,
                "msg": "Chiavi API/Secret BingX mancanti (imposta BINGX_API_KEY e BINGX_SECRET_KEY o passale negli header).",
                "data": None,
            }, 401
        headers["X-BX-APIKEY"] = api_key
        signed_qs = sign_query(params, secret_key)
        url = f"{BINGX_BASE_URL}{path}?{signed_qs}"
    else:
        qs = urlencode({k: v for k, v in params.items() if v is not None and v != ""})
        url = f"{BINGX_BASE_URL}{path}" + (f"?{qs}" if qs else "")

    req = urllib.request.Request(url=url, method=method.upper(), headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=12) as resp:
            raw_body = resp.read().decode("utf-8")
            parsed = json.loads(raw_body) if raw_body else {}
            return parsed, resp.status
    except urllib.error.HTTPError as http_err:
        err_body = http_err.read().decode("utf-8", errors="replace")
        try:
            parsed_err = json.loads(err_body)
        except Exception:
            parsed_err = {"code": http_err.code, "msg": err_body or http_err.reason, "data": None}
        return parsed_err, http_err.code
    except Exception as exc:
        return {"code": 502, "msg": f"Errore rete verso BingX: {exc}", "data": None}, 502


@app.route("/")
def serve_index():
    return send_from_directory(".", "index.html")


@app.get("/api/bingx/health")
def bingx_health():
    api_key, secret_key = resolve_credentials()
    return jsonify({
        "code": 0,
        "msg": "ok",
        "has_keys": bool(api_key and secret_key),
        "base_url": BINGX_BASE_URL,
    })


@app.get("/api/bingx/ticker")
def bingx_ticker():
    symbol = (request.args.get("symbol") or "BTC-USDT").strip().upper()
    payload, status = bingx_request(
        "GET",
        "/openApi/swap/v2/quote/ticker",
        params={"symbol": symbol},
        signed=False,
    )
    return jsonify(payload), status


@app.get("/api/bingx/balance")
def bingx_balance():
    payload, status = bingx_request(
        "GET",
        "/openApi/swap/v2/user/balance",
        params={},
        signed=True,
    )
    return jsonify(payload), status


@app.get("/api/bingx/positions")
def bingx_positions():
    params = {}
    symbol = request.args.get("symbol", "").strip().upper()
    if symbol:
        params["symbol"] = symbol
    payload, status = bingx_request(
        "GET",
        "/openApi/swap/v2/user/positions",
        params=params,
        signed=True,
    )
    return jsonify(payload), status


@app.post("/api/bingx/order")
def bingx_order():
    body = request.get_json(silent=True) or {}
    symbol = str(body.get("symbol") or "BTC-USDT").strip().upper()
    side = str(body.get("side") or "BUY").strip().upper()
    position_side = str(body.get("positionSide") or ("SHORT" if side == "SELL" else "LONG")).strip().upper()
    order_type = str(body.get("type") or "MARKET").strip().upper()
    quantity = body.get("quantity")

    if quantity is None or float(quantity) <= 0:
        return jsonify({"code": 400, "msg": "Parametro 'quantity' non valido o <= 0.", "data": None}), 400

    # Se viene richiesta una leva, imposta prima il leverage su BingX
    leverage = body.get("leverage")
    if leverage is not None:
        try:
            lev_int = max(1, int(round(float(leverage))))
            bingx_request(
                "POST",
                "/openApi/swap/v2/trade/leverage",
                params={
                    "symbol": symbol,
                    "side": position_side,
                    "leverage": lev_int,
                },
                signed=True,
            )
        except Exception:
            pass

    order_params = {
        "symbol": symbol,
        "side": side,
        "positionSide": position_side,
        "type": order_type,
        "quantity": quantity,
    }
    if body.get("reduceOnly") is not None:
        order_params["reduceOnly"] = "true" if bool(body.get("reduceOnly")) else "false"
    if body.get("price") is not None and order_type == "LIMIT":
        order_params["price"] = body.get("price")

    payload, status = bingx_request(
        "POST",
        "/openApi/swap/v2/trade/order",
        params=order_params,
        signed=True,
    )
    return jsonify(payload), status


if __name__ == "__main__":
    port = int(os.getenv("PORT", "5000"))
    app.run(host="0.0.0.0", port=port, debug=True)
