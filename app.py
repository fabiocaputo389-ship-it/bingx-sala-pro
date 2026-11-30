import hashlib
import hmac
import os
import time
from urllib.parse import urlencode

from flask import Flask, jsonify, request, send_from_directory
import requests

app = Flask(__name__, static_folder=".", static_url_path="")

BINGX_BASE_URL = os.getenv("BINGX_BASE_URL", "https://open-api.bingx.com")

# Credenziali in memoria di sessione (sovrascrivibili dalla dashboard via /api/bingx/credentials)
RUNTIME_CREDS = {
    "api_key": os.getenv("BINGX_API_KEY", "").strip(),
    "api_secret": os.getenv("BINGX_API_SECRET", "").strip(),
}


def get_creds(req):
    hdr_key = (req.headers.get("X-BingX-Api-Key") or "").strip()
    hdr_sec = (req.headers.get("X-BingX-Api-Secret") or "").strip()
    return (
        hdr_key or RUNTIME_CREDS["api_key"],
        hdr_sec or RUNTIME_CREDS["api_secret"],
    )


def bingx_signed_request(method: str, path: str, params: dict, api_key: str, api_secret: str):
    if not api_key or not api_secret:
        raise ValueError("API Key o API Secret BingX mancanti. Inseriscili nella sezione Chiavi API.")

    clean_params = {k: v for k, v in params.items() if v is not None and v != ""}
    clean_params["timestamp"] = int(time.time() * 1000)

    # Ordine deterministico dei parametri per firma HMAC-SHA256
    sorted_items = sorted(clean_params.items(), key=lambda item: item[0])
    query_string = urlencode(sorted_items)
    signature = hmac.new(
        api_secret.encode("utf-8"),
        query_string.encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()

    url = f"{BINGX_BASE_URL}{path}?{query_string}&signature={signature}"
    headers = {"X-BX-APIKEY": api_key}

    if method.upper() == "POST":
        resp = requests.post(url, headers=headers, timeout=10)
    elif method.upper() == "DELETE":
        resp = requests.delete(url, headers=headers, timeout=10)
    else:
        resp = requests.get(url, headers=headers, timeout=10)

    resp.raise_for_status()
    return resp.json()


@app.route("/")
def index():
    return send_from_directory(".", "hodlie_bingx.html")


@app.route("/api/bingx/credentials", methods=["POST"])
def set_credentials():
    data = request.get_json(silent=True) or {}
    api_key = (data.get("api_key") or "").strip()
    api_secret = (data.get("api_secret") or "").strip()
    if api_key:
        RUNTIME_CREDS["api_key"] = api_key
    if api_secret:
        RUNTIME_CREDS["api_secret"] = api_secret
    return jsonify({
        "ok": True,
        "hasKey": bool(RUNTIME_CREDS["api_key"]),
        "hasSecret": bool(RUNTIME_CREDS["api_secret"]),
    })


@app.route("/api/bingx/ticker", methods=["GET"])
def live_ticker():
    symbol = (request.args.get("symbol") or "BTC-USDT").strip().upper()
    resp = requests.get(
        f"{BINGX_BASE_URL}/openApi/swap/v2/quote/price",
        params={"symbol": symbol},
        timeout=8,
    )
    resp.raise_for_status()
    return jsonify(resp.json())


@app.route("/api/bingx/account", methods=["GET"])
def account_snapshot():
    api_key, api_secret = get_creds(request)
    try:
        balance = bingx_signed_request("GET", "/openApi/swap/v2/user/balance", {}, api_key, api_secret)
        positions = bingx_signed_request("GET", "/openApi/swap/v2/user/positions", {}, api_key, api_secret)
        income = bingx_signed_request(
            "GET",
            "/openApi/swap/v2/user/income",
            {"incomeType": "REALIZED_PNL", "limit": 20},
            api_key,
            api_secret,
        )
        return jsonify({"ok": True, "balance": balance, "positions": positions, "income": income})
    except Exception as exc:
        return jsonify({"ok": False, "error": str(exc)}), 400


@app.route("/api/bingx/order", methods=["POST"])
def place_order():
    api_key, api_secret = get_creds(request)
    data = request.get_json(silent=True) or {}
    symbol = (data.get("symbol") or "BTC-USDT").strip().upper()
    side = (data.get("side") or "BUY").strip().upper()  # BUY | SELL
    position_side = (data.get("positionSide") or "LONG").strip().upper()  # LONG | SHORT
    leverage = int(float(data.get("leverage") or 1))
    margin_usdt = float(data.get("marginUsdt") or 10)

    try:
        # Imposta leva e invia ordine market su BingX Swap V2
        bingx_signed_request(
            "POST",
            "/openApi/swap/v2/trade/leverage",
            {"symbol": symbol, "side": position_side, "leverage": leverage},
            api_key,
            api_secret,
        )

        ticker = requests.get(
            f"{BINGX_BASE_URL}/openApi/swap/v2/quote/price",
            params={"symbol": symbol},
            timeout=8,
        ).json()
        last_price = float(
            (ticker.get("data") or {}).get("price")
            or (ticker.get("data") or [{}])[0].get("price")
            or 0
        )
        if last_price <= 0:
            raise ValueError(f"Impossibile leggere il prezzo live per {symbol}")

        qty = round((margin_usdt * leverage) / last_price, 4)
        order_res = bingx_signed_request(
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
        return jsonify({"ok": True, "quantity": qty, "price": last_price, "order": order_res})
    except Exception as exc:
        return jsonify({"ok": False, "error": str(exc)}), 400


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=5000, debug=True)
