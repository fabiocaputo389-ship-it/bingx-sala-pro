import os
import hmac
import hashlib
import time
import json
import threading
from datetime import datetime, timezone
from urllib.parse import urlencode, quote
from flask import Flask, request, jsonify, render_template, Response
import requests

app = Flask(__name__, template_folder="templates")

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
STATE_FILE = os.path.join(BASE_DIR, "bingx_hft_state.json")

VST_BASE_URL = "https://open-api-vst.bingx.com"
LIVE_BASE_URL = "https://open-api.bingx.com"

MULTI_ASSET_CATALOG = [
    {"symbol": "BTC-USDT", "market": "CRYPTO", "category": "Cripto", "provider": "bingx", "lastPrice": "88450.00", "priceChangePercent": "2.15", "high24h": "89200.00", "low24h": "86100.00", "volume": "42810.50"},
    {"symbol": "ETH-USDT", "market": "CRYPTO", "category": "Cripto", "provider": "bingx", "lastPrice": "2485.40", "priceChangePercent": "3.42", "high24h": "2520.00", "low24h": "2390.00", "volume": "195420.00"},
    {"symbol": "SOL-USDT", "market": "CRYPTO", "category": "Cripto", "provider": "bingx", "lastPrice": "178.60", "priceChangePercent": "-1.18", "high24h": "184.20", "low24h": "174.90", "volume": "812300.00"},
    {"symbol": "XRP-USDT", "market": "CRYPTO", "category": "Cripto", "provider": "bingx", "lastPrice": "2.4120", "priceChangePercent": "4.85", "high24h": "2.4650", "low24h": "2.2800", "volume": "6401200.00"},
    {"symbol": "BNB-USDT", "market": "CRYPTO", "category": "Cripto", "provider": "bingx", "lastPrice": "612.30", "priceChangePercent": "0.94", "high24h": "619.00", "low24h": "601.50", "volume": "74120.00"},
    {"symbol": "DOGE-USDT", "market": "CRYPTO", "category": "Cripto", "provider": "bingx", "lastPrice": "0.2145", "priceChangePercent": "6.10", "high24h": "0.2210", "low24h": "0.1990", "volume": "2940100.00"},
    {"symbol": "ADA-USDT", "market": "CRYPTO", "category": "Cripto", "provider": "bingx", "lastPrice": "0.7820", "priceChangePercent": "-0.65", "high24h": "0.8010", "low24h": "0.7680", "volume": "518200.00"},
    {"symbol": "LINK-USDT", "market": "CRYPTO", "category": "Cripto", "provider": "bingx", "lastPrice": "18.92", "priceChangePercent": "1.77", "high24h": "19.35", "low24h": "18.40", "volume": "120400.00"},
    {"symbol": "AAPL", "market": "STOCKS", "category": "Azioni", "provider": "yahoo", "lastPrice": "228.50", "priceChangePercent": "0.82", "high24h": "230.10", "low24h": "226.00", "volume": "48200000"},
    {"symbol": "MSFT", "market": "STOCKS", "category": "Azioni", "provider": "yahoo", "lastPrice": "432.10", "priceChangePercent": "1.15", "high24h": "435.00", "low24h": "427.40", "volume": "21900000"},
    {"symbol": "NVDA", "market": "STOCKS", "category": "Azioni", "provider": "yahoo", "lastPrice": "138.40", "priceChangePercent": "2.64", "high24h": "140.20", "low24h": "134.80", "volume": "198000000"},
    {"symbol": "TSLA", "market": "STOCKS", "category": "Azioni", "provider": "yahoo", "lastPrice": "254.80", "priceChangePercent": "-1.45", "high24h": "259.50", "low24h": "252.10", "volume": "76400000"},
    {"symbol": "AMZN", "market": "STOCKS", "category": "Azioni", "provider": "yahoo", "lastPrice": "196.30", "priceChangePercent": "0.95", "high24h": "198.00", "low24h": "194.20", "volume": "34500000"},
    {"symbol": "RACE.MI", "market": "STOCKS", "category": "Azioni", "provider": "yahoo", "lastPrice": "418.00", "priceChangePercent": "0.55", "high24h": "421.50", "low24h": "414.20", "volume": "620000"},
    {"symbol": "ENEL.MI", "market": "STOCKS", "category": "Azioni", "provider": "yahoo", "lastPrice": "6.84", "priceChangePercent": "-0.32", "high24h": "6.91", "low24h": "6.79", "volume": "18400000"},
    {"symbol": "GC=F", "market": "COMMODITIES", "category": "Materie Prime", "provider": "yahoo", "lastPrice": "2745.00", "priceChangePercent": "0.68", "high24h": "2760.00", "low24h": "2722.00", "volume": "184000"},
    {"symbol": "CL=F", "market": "COMMODITIES", "category": "Materie Prime", "provider": "yahoo", "lastPrice": "69.80", "priceChangePercent": "-0.92", "high24h": "71.10", "low24h": "69.20", "volume": "312000"},
    {"symbol": "BZ=F", "market": "COMMODITIES", "category": "Materie Prime", "provider": "yahoo", "lastPrice": "73.40", "priceChangePercent": "-0.74", "high24h": "74.50", "low24h": "72.90", "volume": "245000"},
    {"symbol": "SI=F", "market": "COMMODITIES", "category": "Materie Prime", "provider": "yahoo", "lastPrice": "32.15", "priceChangePercent": "1.22", "high24h": "32.60", "low24h": "31.50", "volume": "92000"},
    {"symbol": "NG=F", "market": "COMMODITIES", "category": "Materie Prime", "provider": "yahoo", "lastPrice": "2.94", "priceChangePercent": "2.10", "high24h": "3.02", "low24h": "2.85", "volume": "154000"},
    {"symbol": "HG=F", "market": "COMMODITIES", "category": "Materie Prime", "provider": "yahoo", "lastPrice": "4.28", "priceChangePercent": "0.45", "high24h": "4.33", "low24h": "4.22", "volume": "78000"},
    {"symbol": "^GSPC", "market": "INDICES", "category": "Indici", "provider": "yahoo", "lastPrice": "5940.00", "priceChangePercent": "0.52", "high24h": "5962.00", "low24h": "5910.00", "volume": "0"},
    {"symbol": "^NDX", "market": "INDICES", "category": "Indici", "provider": "yahoo", "lastPrice": "20850.00", "priceChangePercent": "0.98", "high24h": "20940.00", "low24h": "20680.00", "volume": "0"},
    {"symbol": "EURUSD=X", "market": "FOREX", "category": "Forex", "provider": "yahoo", "lastPrice": "1.0840", "priceChangePercent": "0.18", "high24h": "1.0875", "low24h": "1.0810", "volume": "0"},
    {"symbol": "USDJPY=X", "market": "FOREX", "category": "Forex", "provider": "yahoo", "lastPrice": "153.20", "priceChangePercent": "-0.25", "high24h": "154.00", "low24h": "152.60", "volume": "0"},
]

STATE_LOCK = threading.RLock()


def _now_str():
    return datetime.now(timezone.utc).strftime("%H:%M:%S")


def _today_str():
    return datetime.now(timezone.utc).strftime("%Y-%m-%d")


def _month_str():
    return datetime.now(timezone.utc).strftime("%Y-%m")


def _default_state():
    return {
        "trading_mode": "VST",
        "timeframe": "15m",
        "market_filter": "ALL",
        "auto_trade_enabled": False,
        "ai_min_score": 75,
        "signal_filter_directions": ["LONG", "SHORT"],
        "credentials": {
            "vst_api_key": "",
            "vst_secret_key": "",
            "live_api_key": "",
            "live_secret_key": "",
        },
        "risk_settings": {
            "risk_per_trade_pct": 2.0,
            "max_concurrent_positions": 3,
            "daily_loss_limit_pct": 5.0,
            "default_leverage": 10,
            "max_leverage": 25,
            "break_even_enabled": True,
            "partial_close_enabled": True,
            "trailing_stop_enabled": True,
            "emergency_lock": False,
        },
        "trade_manager": {
            "current_account": "Account 1510",
            "order_type": "MARKET",
            "lot_calc_mode": "Cash Amount",
            "cash_amount_usd": 100.0,
            "risk_amount_usd": 100.0,
            "reward_multiplier": 1.5,
            "x_offset": 1.0,
            "y_offset": 50.0,
            "market_order_mode": True,
            "ui_scale": 1.0,
            "be_display_mode": "Profit/Loss",
        },
        "balance_info": {
            "balance_usdt": 10000.0,
            "available_usdt": 10000.0,
            "unrealized_pnl_usdt": 0.0,
            "equity_usdt": 10000.0,
            "daily_pnl_usdt": 0.0,
            "daily_pnl_pct": 0.0,
            "monthly_pnl_usdt": 0.0,
            "monthly_pnl_pct": 0.0,
            "api_connected": False,
            "api_error": "",
            "last_sync": "",
        },
        "pnl_tracking": {
            "day_key": _today_str(),
            "day_start_equity": 10000.0,
            "day_realized_pnl": 0.0,
            "month_key": _month_str(),
            "month_start_equity": 10000.0,
            "month_realized_pnl": 0.0,
        },
        "open_positions": {},
        "open_orders": {},
        "signals": {},
        "trade_logs": [],
        "managed_trades": {},
    }


def _save_state_unlocked(st):
    tmp_path = f"{STATE_FILE}.tmp"
    with open(tmp_path, "w", encoding="utf-8") as f:
        json.dump(st, f, indent=2)
    os.replace(tmp_path, STATE_FILE)


def load_state():
    with STATE_LOCK:
        if not os.path.exists(STATE_FILE):
            st = _default_state()
            _save_state_unlocked(st)
            return st
        try:
            with open(STATE_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
            base = _default_state()
            for k, v in data.items():
                if isinstance(v, dict) and isinstance(base.get(k), dict):
                    merged = dict(base[k])
                    merged.update(v)
                    base[k] = merged
                else:
                    base[k] = v
            base["auto_trade_enabled"] = bool(base.get("auto_trade_enabled", False))
            return base
        except Exception:
            st = _default_state()
            _save_state_unlocked(st)
            return st


def save_state(st):
    with STATE_LOCK:
        _save_state_unlocked(st)


def mutate_state(fn):
    """Esegue una modifica atomica su bingx_hft_state.json evitando sovrascritture."""
    with STATE_LOCK:
        st = load_state()
        result = fn(st)
        _save_state_unlocked(st)
        return st, result


def _active_creds(st):
    mode = (st.get("trading_mode") or "VST").upper()
    creds = st.get("credentials") or {}
    if mode == "LIVE":
        return mode, LIVE_BASE_URL, (creds.get("live_api_key") or "").strip(), (creds.get("live_secret_key") or "").strip()
    return "VST", VST_BASE_URL, (creds.get("vst_api_key") or "").strip(), (creds.get("vst_secret_key") or "").strip()


def _sign_params(params, secret_key):
    sorted_items = sorted((k, v) for k, v in params.items() if v is not None and v != "")
    query_str = urlencode(sorted_items)
    signature = hmac.new(secret_key.encode("utf-8"), query_str.encode("utf-8"), hashlib.sha256).hexdigest()
    return query_str, signature


def bingx_signed_request(method, path, params=None, base_url=None, api_key="", secret_key=""):
    if not api_key or not secret_key:
        return {"code": -1, "msg": "Chiavi API BingX non configurate per la modalità corrente", "data": None}
    req_params = dict(params or {})
    req_params["timestamp"] = int(time.time() * 1000)
    req_params.setdefault("recvWindow", 5000)
    query_str, sig = _sign_params(req_params, secret_key)
    url = f"{base_url}{path}?{query_str}&signature={sig}"
    headers = {"X-BX-APIKEY": api_key, "Content-Type": "application/json"}
    try:
        m = method.upper()
        if m == "GET":
            resp = requests.get(url, headers=headers, timeout=10)
        elif m == "POST":
            resp = requests.post(url, headers=headers, timeout=10)
        elif m == "DELETE":
            resp = requests.delete(url, headers=headers, timeout=10)
        else:
            return {"code": -1, "msg": f"Metodo HTTP non supportato: {method}", "data": None}
        return resp.json()
    except Exception as exc:
        return {"code": -1, "msg": f"Errore rete BingX: {exc}", "data": None}


def bingx_public_get(path, params=None):
    for base in (LIVE_BASE_URL, VST_BASE_URL):
        try:
            resp = requests.get(f"{base}{path}", params=params or {}, timeout=8)
            data = resp.json()
            if isinstance(data, dict) and data.get("code") == 0 and data.get("data") is not None:
                return data
        except Exception:
            continue
    return None


def _normalize_symbol_bx(sym):
    s = (sym or "BTC-USDT").upper().strip()
    if s.endswith("-USDT") or s.endswith("=F") or s.endswith("=X") or s.startswith("^") or "." in s:
        return s
    if "-" not in s and s.endswith("USDT"):
        return f"{s[:-4]}-USDT"
    return s


def _classify_market(sym):
    s = (sym or "").upper().strip()
    if s.endswith("-USDT") or s.endswith("USDT"):
        return ("CRYPTO", "Cripto", "bingx")
    if s.endswith("=F"):
        return ("COMMODITIES", "Materie Prime", "yahoo")
    if s.startswith("^"):
        return ("INDICES", "Indici", "yahoo")
    if s.endswith("=X"):
        return ("FOREX", "Forex", "yahoo")
    return ("STOCKS", "Azioni", "yahoo")


def _yahoo_interval_range(interval):
    tf_map = {
        "1m": ("1m", "1d"),
        "3m": ("5m", "5d"),
        "5m": ("5m", "5d"),
        "15m": ("15m", "5d"),
        "30m": ("30m", "1mo"),
        "1h": ("60m", "1mo"),
        "4h": ("60m", "3mo"),
        "1d": ("1d", "6mo"),
    }
    return tf_map.get(interval or "15m", ("15m", "5d"))


def _fetch_yahoo_candles(symbol, interval="15m", limit=80):
    yf_int, yf_rng = _yahoo_interval_range(interval)
    enc_sym = quote(symbol)
    for host in ("https://query1.finance.yahoo.com", "https://query2.finance.yahoo.com"):
        try:
            url = f"{host}/v8/finance/chart/{enc_sym}?interval={yf_int}&range={yf_rng}"
            resp = requests.get(url, headers={"User-Agent": "Mozilla/5.0"}, timeout=8)
            data = resp.json()
            res_list = ((data or {}).get("chart") or {}).get("result") or []
            if not res_list:
                continue
            item = res_list[0]
            ts_list = item.get("timestamp") or []
            q_list = ((item.get("indicators") or {}).get("quote") or [])
            if not ts_list or not q_list:
                continue
            q0 = q_list[0]
            opens = q0.get("open") or []
            highs = q0.get("high") or []
            lows = q0.get("low") or []
            closes = q0.get("close") or []
            vols = q0.get("volume") or []
            candles = []
            for idx, t in enumerate(ts_list):
                try:
                    c_val = closes[idx]
                    o_val = opens[idx]
                    h_val = highs[idx]
                    l_val = lows[idx]
                    if c_val is None or o_val is None or h_val is None or l_val is None:
                        continue
                    v_val = vols[idx] if idx < len(vols) and vols[idx] is not None else 0
                    candles.append({
                        "time": int(t) * 1000,
                        "open": float(o_val),
                        "high": float(h_val),
                        "low": float(l_val),
                        "close": float(c_val),
                        "volume": float(v_val),
                    })
                except Exception:
                    continue
            if candles:
                return candles[-limit:]
        except Exception:
            continue
    return []


def _fetch_all_markets(market_filter="ALL"):
    flt = (market_filter or "ALL").upper().strip()
    catalog_map = {x["symbol"]: dict(x) for x in MULTI_ASSET_CATALOG}

    raw = bingx_public_get("/openApi/swap/v2/quote/ticker")
    tickers = raw.get("data") if isinstance(raw, dict) else None
    crypto_items = []
    if isinstance(tickers, list) and tickers:
        seen = set()
        for t in tickers:
            if not isinstance(t, dict):
                continue
            sym = _normalize_symbol_bx(t.get("symbol") or "")
            if not sym.endswith("-USDT") or sym in seen:
                continue
            seen.add(sym)
            last_px = t.get("lastPrice") or t.get("price") or "0"
            chg = t.get("priceChangePercent") or "0"
            high_24 = t.get("highPrice") or t.get("high24h") or last_px
            low_24 = t.get("lowPrice") or t.get("low24h") or last_px
            vol = t.get("volume") or "0"
            crypto_items.append({
                "symbol": sym,
                "market": "CRYPTO",
                "category": "Cripto",
                "provider": "bingx",
                "lastPrice": str(last_px),
                "priceChangePercent": str(chg),
                "high24h": str(high_24),
                "low24h": str(low_24),
                "volume": str(vol),
            })
        priority = ["BTC-USDT", "ETH-USDT", "SOL-USDT", "XRP-USDT", "BNB-USDT", "DOGE-USDT", "ADA-USDT", "LINK-USDT", "AVAX-USDT", "SUI-USDT"]
        prio_map = {s: i for i, s in enumerate(priority)}
        crypto_items.sort(key=lambda x: (prio_map.get(x["symbol"], 999), -float(x.get("volume") or 0)))
        crypto_items = crypto_items[:35]
    else:
        crypto_items = [x for x in MULTI_ASSET_CATALOG if x["market"] == "CRYPTO"]

    non_crypto = [x for x in MULTI_ASSET_CATALOG if x["market"] != "CRYPTO"]
    combined = crypto_items + non_crypto

    if flt and flt != "ALL":
        combined = [x for x in combined if (x.get("market") or "").upper() == flt]

    return combined if combined else list(catalog_map.values())


def _generate_synthetic_candles(symbol, interval="15m", limit=80):
    base_px = 88450.0
    for m in MULTI_ASSET_CATALOG:
        if m["symbol"].upper() == (symbol or "").upper():
            base_px = float(m["lastPrice"])
            break
    step_map = {"1m": 60, "3m": 180, "5m": 300, "15m": 900, "30m": 1800, "1h": 3600, "4h": 14400, "1d": 86400}
    sec = step_map.get(interval, 900)
    now_ms = int(time.time() * 1000)
    candles = []
    px = base_px * 0.992
    for i in range(limit):
        ts = now_ms - (limit - i) * sec * 1000
        wave = ((i % 7) - 3) * 0.0014 + (0.0004 if i > limit * 0.4 else -0.0002)
        op = px
        cl = max(1e-6, op * (1.0 + wave))
        hi = max(op, cl) * (1.0 + 0.0012)
        lo = min(op, cl) * (1.0 - 0.0012)
        candles.append({
            "time": ts,
            "open": round(op, 6),
            "high": round(hi, 6),
            "low": round(lo, 6),
            "close": round(cl, 6),
            "volume": round(100.0 + (i % 15) * 12.5, 2),
        })
        px = cl
    return candles


def _fetch_candles(symbol, interval="15m", limit=80):
    sym = _normalize_symbol_bx(symbol)
    mkt, _, provider = _classify_market(sym)
    if provider == "yahoo" or mkt != "CRYPTO":
        yf_candles = _fetch_yahoo_candles(sym, interval=interval, limit=limit)
        if yf_candles:
            return yf_candles[-limit:]
        return _generate_synthetic_candles(sym, interval=interval, limit=limit)

    raw = bingx_public_get("/openApi/swap/v3/quote/klines", {"symbol": sym, "interval": interval, "limit": limit})
    if not raw or not isinstance(raw.get("data"), list) or not raw["data"]:
        raw = bingx_public_get("/openApi/swap/v2/quote/klines", {"symbol": sym, "interval": interval, "limit": limit})
    rows = raw.get("data") if isinstance(raw, dict) else None
    candles = []
    if isinstance(rows, list) and rows:
        for r in rows:
            if isinstance(r, dict):
                candles.append({
                    "time": r.get("time") or r.get("t") or 0,
                    "open": float(r.get("open") or r.get("o") or 0),
                    "high": float(r.get("high") or r.get("h") or 0),
                    "low": float(r.get("low") or r.get("l") or 0),
                    "close": float(r.get("close") or r.get("c") or 0),
                    "volume": float(r.get("volume") or r.get("v") or 0),
                })
            elif isinstance(r, (list, tuple)) and len(r) >= 5:
                candles.append({
                    "time": r[0],
                    "open": float(r[1]),
                    "high": float(r[2]),
                    "low": float(r[3]),
                    "close": float(r[4]),
                    "volume": float(r[5]) if len(r) > 5 else 0.0,
                })
        candles = [c for c in candles if c["close"] > 0]
        candles.sort(key=lambda x: x["time"])
    if not candles:
        candles = _generate_synthetic_candles(sym, interval=interval, limit=limit)
    return candles[-limit:]


def _calc_ema(values, period):
    if not values:
        return []
    k = 2.0 / (period + 1.0)
    ema_vals = [float(values[0])]
    for v in values[1:]:
        ema_vals.append(float(v) * k + ema_vals[-1] * (1.0 - k))
    return ema_vals


def _calc_rsi(closes, period=14):
    if len(closes) <= period:
        return 50.0
    gains = []
    losses = []
    for i in range(1, len(closes)):
        diff = float(closes[i]) - float(closes[i - 1])
        gains.append(max(diff, 0.0))
        losses.append(max(-diff, 0.0))
    avg_g = sum(gains[-period:]) / period
    avg_l = sum(losses[-period:]) / period
    if avg_l == 0:
        return 100.0 if avg_g > 0 else 50.0
    rs = avg_g / avg_l
    return round(100.0 - (100.0 / (1.0 + rs)), 2)


def _calc_atr(candles, period=14):
    if len(candles) < 2:
        return 0.0
    trs = []
    for i in range(1, len(candles)):
        h = float(candles[i]["high"])
        l = float(candles[i]["low"])
        prev_c = float(candles[i - 1]["close"])
        tr = max(h - l, abs(h - prev_c), abs(l - prev_c))
        trs.append(tr)
    return sum(trs[-period:]) / min(len(trs), period)


def _compute_signal_for_symbol(st, symbol, interval="15m"):
    sym = _normalize_symbol_bx(symbol)
    mkt_code, mkt_label, _ = _classify_market(sym)
    candles = _fetch_candles(sym, interval=interval, limit=80)
    closes = [c["close"] for c in candles]
    price = float(closes[-1])
    ema9_series = _calc_ema(closes, 9)
    ema21_series = _calc_ema(closes, 21)
    ema9 = float(ema9_series[-1])
    ema21 = float(ema21_series[-1])
    rsi = _calc_rsi(closes, 14)
    atr = _calc_atr(candles, 14)
    if atr <= 0:
        atr = price * 0.004

    tm = st.get("trade_manager") or {}
    rr_mult = float(tm.get("reward_multiplier") or 1.5)
    risk_cfg = st.get("risk_settings") or {}
    bal_info = st.get("balance_info") or {}
    equity = float(bal_info.get("equity_usdt") or bal_info.get("balance_usdt") or 10000.0)

    lot_mode = tm.get("lot_calc_mode") or "Cash Amount"
    if lot_mode == "Cash Amount":
        notional_usd = float(tm.get("cash_amount_usd") or 100.0)
    elif lot_mode == "Risk Balance":
        notional_usd = float(bal_info.get("balance_usdt") or equity) * (float(risk_cfg.get("risk_per_trade_pct") or 2.0) / 100.0) * 5.0
    elif lot_mode == "Risk Equity":
        notional_usd = equity * (float(risk_cfg.get("risk_per_trade_pct") or 2.0) / 100.0) * 5.0
    else:
        notional_usd = float(tm.get("risk_amount_usd") or 100.0)

    leverage = int(risk_cfg.get("default_leverage") or 10)
    max_lev = int(risk_cfg.get("max_leverage") or 25)
    if equity < 2500:
        leverage = min(max_lev, max(5, leverage + 5))
    elif equity > 25000:
        leverage = max(3, min(leverage, 8))

    bull_score = 50
    bear_score = 50
    if ema9 > ema21:
        bull_score += 22
    else:
        bear_score += 22
    if price > ema21:
        bull_score += 12
    else:
        bear_score += 12
    if 48 <= rsi <= 72:
        bull_score += 12
    elif rsi > 78:
        bull_score -= 10
    if 28 <= rsi <= 52:
        bear_score += 12
    elif rsi < 22:
        bear_score -= 10

    bull_score = max(10, min(98, bull_score))
    bear_score = max(10, min(98, bear_score))

    if bull_score >= bear_score + 12 and bull_score >= 65:
        action = "LONG"
        score = bull_score
        sl = max(1e-6, price - atr * 1.2)
        risk_dist = max(1e-6, price - sl)
        tp1 = price + risk_dist * 1.0
        tp2 = price + risk_dist * rr_mult
        reason = f"[{mkt_label}] Trend rialzista EMA9>EMA21 • RSI {rsi}"
    elif bear_score >= bull_score + 12 and bear_score >= 65:
        action = "SHORT"
        score = bear_score
        sl = price + atr * 1.2
        risk_dist = max(1e-6, sl - price)
        tp1 = max(1e-6, price - risk_dist * 1.0)
        tp2 = max(1e-6, price - risk_dist * rr_mult)
        reason = f"[{mkt_label}] Trend ribassista EMA9<EMA21 • RSI {rsi}"
    else:
        action = "WAIT"
        score = max(bull_score, bear_score)
        sl = max(1e-6, price - atr * 1.2)
        risk_dist = max(1e-6, price - sl)
        tp1 = price + risk_dist * 1.0
        tp2 = price + risk_dist * rr_mult
        reason = f"[{mkt_label}] Consolidamento / assenza direzionalità • RSI {rsi}"

    qty = round(max(0.001, notional_usd / max(1e-6, price)), 4)
    decimals = 6 if price < 0.01 else (4 if price < 10 else (2 if price < 500 else 1))

    return {
        "symbol": sym,
        "market": mkt_code,
        "category": mkt_label,
        "timeframe": interval,
        "action": action,
        "ai_score": score,
        "price": round(price, decimals),
        "reason": reason,
        "indicators": {
            "ema9": round(ema9, decimals),
            "ema21": round(ema21, decimals),
            "rsi": rsi,
            "atr": round(atr, decimals),
        },
        "levels": {
            "entry": round(price, decimals),
            "sl": round(sl, decimals),
            "tp1": round(tp1, decimals),
            "tp2": round(tp2, decimals),
            "rr": f"1:{rr_mult:.2f}",
        },
        "recommended": {
            "qty": qty,
            "leverage": leverage,
            "notional_usd": round(notional_usd, 2),
        },
        "updated_at": _now_str(),
    }


def _sync_account_from_bingx(st):
    mode, base_url, api_key, secret_key = _active_creds(st)
    b_info = dict(st.get("balance_info") or {})
    if not api_key or not secret_key:
        b_info["api_connected"] = False
        b_info["api_error"] = f"Inserisci API Key e Secret {mode} in Impostazioni e Rischio"
        b_info["last_sync"] = _now_str()
        st["balance_info"] = b_info
        return

    bal_res = bingx_signed_request("GET", "/openApi/swap/v2/user/balance", {}, base_url, api_key, secret_key)
    if not isinstance(bal_res, dict) or bal_res.get("code") != 0:
        b_info["api_connected"] = False
        b_info["api_error"] = (bal_res or {}).get("msg") or "Errore connessione saldo BingX"
        b_info["last_sync"] = _now_str()
        st["balance_info"] = b_info
        return

    data_bal = bal_res.get("data")
    usdt_item = None
    if isinstance(data_bal, dict):
        usdt_item = data_bal
    elif isinstance(data_bal, list):
        for item in data_bal:
            if isinstance(item, dict) and str(item.get("asset") or "").upper() == "USDT":
                usdt_item = item
                break

    balance_usdt = float((usdt_item or {}).get("balance") or (usdt_item or {}).get("walletBalance") or 0.0)
    avail_usdt = float((usdt_item or {}).get("availableMargin") or (usdt_item or {}).get("availableBalance") or balance_usdt)
    un_pnl = float((usdt_item or {}).get("unrealizedProfit") or 0.0)
    equity_usdt = float((usdt_item or {}).get("equity") or (balance_usdt + un_pnl))

    pos_res = bingx_signed_request("GET", "/openApi/swap/v2/user/positions", {}, base_url, api_key, secret_key)
    open_pos = dict(st.get("open_positions") or {})
    for k, val in list(open_pos.items()):
        if not val.get("simulated"):
            open_pos.pop(k, None)

    calc_un_pnl = 0.0
    if isinstance(pos_res, dict) and pos_res.get("code") == 0 and isinstance(pos_res.get("data"), list):
        for p in pos_res["data"]:
            if not isinstance(p, dict):
                continue
            amt = abs(float(p.get("positionAmt") or p.get("size") or 0.0))
            if amt <= 0:
                continue
            sym = _normalize_symbol_bx(p.get("symbol") or "")
            raw_side = str(p.get("positionSide") or p.get("side") or "LONG").upper()
            side = "SHORT" if "SHORT" in raw_side or "SELL" in raw_side else "LONG"
            entry_px = float(p.get("avgPrice") or p.get("entryPrice") or 0.0)
            mark_px = float(p.get("markPrice") or entry_px)
            lev = int(float(p.get("leverage") or 10))
            p_pnl = float(p.get("unrealizedProfit") or 0.0)
            calc_un_pnl += p_pnl
            key = f"{sym}_{side}"
            prev = open_pos.get(key) or {}
            open_pos[key] = {
                "symbol": sym,
                "market": "CRYPTO",
                "side": side,
                "leverage": lev,
                "size": amt,
                "entry_price": entry_px,
                "mark_price": mark_px,
                "unrealized_pnl": p_pnl,
                "sl_price": prev.get("sl_price"),
                "tp_price": prev.get("tp_price"),
                "simulated": False,
            }

    if abs(calc_un_pnl) > 0 and abs(un_pnl) == 0:
        un_pnl = calc_un_pnl
        equity_usdt = balance_usdt + un_pnl

    pnl_trk = dict(st.get("pnl_tracking") or {})
    t_key = _today_str()
    m_key = _month_str()
    if pnl_trk.get("day_key") != t_key:
        pnl_trk["day_key"] = t_key
        pnl_trk["day_start_equity"] = equity_usdt if equity_usdt > 0 else 10000.0
        pnl_trk["day_realized_pnl"] = 0.0
    if pnl_trk.get("month_key") != m_key:
        pnl_trk["month_key"] = m_key
        pnl_trk["month_start_equity"] = equity_usdt if equity_usdt > 0 else 10000.0
        pnl_trk["month_realized_pnl"] = 0.0

    day_start = float(pnl_trk.get("day_start_equity") or equity_usdt or 10000.0)
    mon_start = float(pnl_trk.get("month_start_equity") or equity_usdt or 10000.0)
    day_pnl_u = (equity_usdt - day_start) + float(pnl_trk.get("day_realized_pnl") or 0.0)
    mon_pnl_u = (equity_usdt - mon_start) + float(pnl_trk.get("month_realized_pnl") or 0.0)
    day_pnl_p = (day_pnl_u / day_start * 100.0) if day_start > 0 else 0.0
    mon_pnl_p = (mon_pnl_u / mon_start * 100.0) if mon_start > 0 else 0.0

    st["pnl_tracking"] = pnl_trk
    st["open_positions"] = open_pos
    b_info.update({
        "balance_usdt": balance_usdt,
        "available_usdt": avail_usdt,
        "unrealized_pnl_usdt": un_pnl,
        "equity_usdt": equity_usdt,
        "daily_pnl_usdt": day_pnl_u,
        "daily_pnl_pct": day_pnl_p,
        "monthly_pnl_usdt": mon_pnl_u,
        "monthly_pnl_pct": mon_pnl_p,
        "api_connected": True,
        "api_error": "",
        "last_sync": _now_str(),
    })
    st["balance_info"] = b_info


def _append_log(st, side, symbol, qty, reason, response):
    logs = list(st.get("trade_logs") or [])
    logs.insert(0, {
        "time": _now_str(),
        "mode": st.get("trading_mode") or "VST",
        "side": side,
        "symbol": symbol,
        "qty": qty,
        "reason": reason,
        "response": response if isinstance(response, dict) else {"msg": str(response)},
    })
    st["trade_logs"] = logs[:120]


def _execute_order_internal(st, payload):
    risk_cfg = st.get("risk_settings") or {}
    if risk_cfg.get("emergency_lock"):
        return {"status": "error", "msg": "Blocco di Emergenza attivo: esecuzione ordini bloccata"}

    symbol = _normalize_symbol_bx(payload.get("symbol") or "BTC-USDT")
    mkt_code, mkt_label, _ = _classify_market(symbol)
    raw_side = str(payload.get("side") or "BUY").upper()
    side = "SELL" if raw_side in ("SELL", "SHORT") else "BUY"
    pos_side = "SHORT" if side == "SELL" else "LONG"
    order_type = str(payload.get("order_type") or "MARKET").upper()
    if order_type not in ("MARKET", "LIMIT", "STOP", "STOP_MARKET"):
        order_type = "MARKET"

    sig = (st.get("signals") or {}).get(symbol)
    if not sig:
        sig = _compute_signal_for_symbol(st, symbol, interval=payload.get("interval") or st.get("timeframe") or "15m")

    qty = float(payload.get("quantity") or payload.get("qty") or (sig.get("recommended") or {}).get("qty") or 0.01)
    leverage = int(float(payload.get("leverage") or (sig.get("recommended") or {}).get("leverage") or risk_cfg.get("default_leverage") or 10))
    sl_price = float(payload.get("sl") or 0.0)
    tp_price = float(payload.get("tp") or 0.0)
    entry_price = float(payload.get("entry") or sig.get("price") or 0.0)

    if mkt_code != "CRYPTO":
        pos_key = f"{symbol}_{pos_side}"
        st.setdefault("open_positions", {})[pos_key] = {
            "symbol": symbol,
            "market": mkt_code,
            "category": mkt_label,
            "side": pos_side,
            "leverage": leverage,
            "size": qty,
            "entry_price": entry_price,
            "mark_price": entry_price,
            "unrealized_pnl": 0.0,
            "sl_price": sl_price if sl_price > 0 else None,
            "tp_price": tp_price if tp_price > 0 else None,
            "simulated": True,
        }
        sim_res = {"code": 0, "msg": f"Ordine {mkt_label} registrato nel Trade Manager"}
        _append_log(st, side, symbol, qty, payload.get("reason") or f"Ordine {mkt_label} ({order_type})", sim_res)
        return {"status": "ok", "msg": sim_res["msg"], "response": sim_res}

    mode, base_url, api_key, secret_key = _active_creds(st)
    if not api_key or not secret_key:
        resp = {"code": -1, "msg": f"Chiavi {mode} mancanti: configura API Key e Secret in Impostazioni e Rischio"}
        _append_log(st, side, symbol, qty, payload.get("reason") or "Ordine manuale", resp)
        return {"status": "error", "msg": resp["msg"], "response": resp}

    bingx_signed_request(
        "POST",
        "/openApi/swap/v2/trade/leverage",
        {"symbol": symbol, "side": pos_side, "leverage": leverage},
        base_url,
        api_key,
        secret_key,
    )

    order_params = {
        "symbol": symbol,
        "side": side,
        "positionSide": pos_side,
        "type": order_type,
        "quantity": qty,
    }
    if order_type in ("LIMIT", "STOP", "STOP_MARKET") and entry_price > 0:
        order_params["price"] = entry_price

    if sl_price > 0:
        order_params["stopLoss"] = json.dumps({"type": "MARK_PRICE", "stopPrice": sl_price, "workingType": "MARK_PRICE"})
    if tp_price > 0:
        order_params["takeProfit"] = json.dumps({"type": "MARK_PRICE", "stopPrice": tp_price, "workingType": "MARK_PRICE"})

    bx_res = bingx_signed_request("POST", "/openApi/swap/v2/trade/order", order_params, base_url, api_key, secret_key)
    ok = isinstance(bx_res, dict) and bx_res.get("code") == 0
    _append_log(st, side, symbol, qty, payload.get("reason") or f"Ordine {order_type}", bx_res)

    if ok:
        pos_key = f"{symbol}_{pos_side}"
        cur_pos = dict((st.get("open_positions") or {}).get(pos_key) or {
            "symbol": symbol,
            "market": "CRYPTO",
            "side": pos_side,
            "leverage": leverage,
            "size": qty,
            "entry_price": entry_price,
            "mark_price": entry_price,
            "unrealized_pnl": 0.0,
            "simulated": False,
        })
        if sl_price > 0:
            cur_pos["sl_price"] = sl_price
        if tp_price > 0:
            cur_pos["tp_price"] = tp_price
        st.setdefault("open_positions", {})[pos_key] = cur_pos
        _sync_account_from_bingx(st)
        return {"status": "ok", "msg": bx_res.get("msg") or "Ordine inviato a BingX", "response": bx_res}

    return {"status": "error", "msg": (bx_res or {}).get("msg") or "Errore esecuzione ordine BingX", "response": bx_res}


def _close_single_position(st, symbol, side, quantity=None):
    sym = _normalize_symbol_bx(symbol)
    raw_side = str(side or "LONG").upper()
    pos_side = "SHORT" if "SHORT" in raw_side or "SELL" in raw_side else "LONG"
    close_side = "BUY" if pos_side == "SHORT" else "SELL"

    pos_key = f"{sym}_{pos_side}"
    pos_obj = (st.get("open_positions") or {}).get(pos_key) or {}
    qty = float(quantity or pos_obj.get("size") or 0.0)
    if qty <= 0:
        return {"status": "error", "msg": f"Nessuna quantità aperta per {sym} {pos_side}"}

    if pos_obj.get("simulated") or pos_obj.get("market") != "CRYPTO":
        st.get("open_positions", {}).pop(pos_key, None)
        sim_res = {"code": 0, "msg": f"Chiusa posizione monitorata {sym} {pos_side}"}
        _append_log(st, f"CLOSE_{pos_side}", sym, qty, "Chiusura posizione", sim_res)
        return {"status": "ok", "msg": sim_res["msg"], "response": sim_res}

    mode, base_url, api_key, secret_key = _active_creds(st)
    bx_res = bingx_signed_request(
        "POST",
        "/openApi/swap/v2/trade/order",
        {
            "symbol": sym,
            "side": close_side,
            "positionSide": pos_side,
            "type": "MARKET",
            "quantity": qty,
        },
        base_url,
        api_key,
        secret_key,
    )
    ok = isinstance(bx_res, dict) and bx_res.get("code") == 0
    _append_log(st, f"CLOSE_{pos_side}", sym, qty, "Chiusura posizione", bx_res)
    if ok:
        st.get("open_positions", {}).pop(pos_key, None)
        _sync_account_from_bingx(st)
        return {"status": "ok", "msg": f"Chiusa {sym} {pos_side}", "response": bx_res}
    return {"status": "error", "msg": (bx_res or {}).get("msg") or f"Errore chiusura {sym}", "response": bx_res}


def _background_engine():
    while True:
        time.sleep(5)
        try:
            def _tick(st):
                _sync_account_from_bingx(st)
                risk_cfg = st.get("risk_settings") or {}
                pos_list = list((st.get("open_positions") or {}).values())

                for p in pos_list:
                    side = p.get("side")
                    entry = float(p.get("entry_price") or 0.0)
                    mark = float(p.get("mark_price") or 0.0)
                    sl = float(p.get("sl_price") or 0.0)
                    if entry <= 0 or mark <= 0:
                        continue
                    if risk_cfg.get("break_even_enabled"):
                        if side == "LONG" and mark >= entry * 1.008 and (sl <= 0 or sl < entry):
                            p["sl_price"] = entry
                        elif side == "SHORT" and mark <= entry * 0.992 and (sl <= 0 or sl > entry):
                            p["sl_price"] = entry
                    if risk_cfg.get("trailing_stop_enabled"):
                        if side == "LONG" and mark > entry * 1.012:
                            trail_sl = mark * 0.995
                            if sl <= 0 or trail_sl > sl:
                                p["sl_price"] = round(trail_sl, 6)
                        elif side == "SHORT" and mark < entry * 0.988:
                            trail_sl = mark * 1.005
                            if sl <= 0 or trail_sl < sl:
                                p["sl_price"] = round(trail_sl, 6)

                tf = st.get("timeframe") or "15m"
                scan_cursor = int(st.get("market_scan_cursor") or 0)
                scan_pool = _fetch_all_markets("ALL")[:40]
                if scan_pool:
                    batch_size = 8
                    batch = [scan_pool[(scan_cursor + i) % len(scan_pool)] for i in range(min(batch_size, len(scan_pool)))]
                    signals_map = dict(st.get("signals") or {})
                    for m in batch:
                        m_sym = m.get("symbol")
                        if m_sym:
                            signals_map[m_sym] = _compute_signal_for_symbol(st, m_sym, interval=tf)
                    st["signals"] = signals_map
                    st["market_scan_cursor"] = (scan_cursor + len(batch)) % len(scan_pool)

                # Esegue ordini automatici SOLO se l'utente ha attivato auto_trade_enabled
                if bool(st.get("auto_trade_enabled")) and not risk_cfg.get("emergency_lock"):
                    max_pos = int(risk_cfg.get("max_concurrent_positions") or 3)
                    min_score = float(st.get("ai_min_score") if st.get("ai_min_score") is not None else 75)
                    allowed_dirs = [str(d).upper() for d in (st.get("signal_filter_directions") or ["LONG", "SHORT"])]

                    for sym, sig in list((st.get("signals") or {}).items()):
                        if len(st.get("open_positions") or {}) >= max_pos:
                            break
                        if (sig.get("market") or "CRYPTO") != "CRYPTO":
                            continue
                        act = str(sig.get("action") or "WAIT").upper()
                        score = float(sig.get("ai_score") or 0)
                        if act not in allowed_dirs or act == "WAIT" or score < min_score:
                            continue
                        pos_key = f"{sym}_{act}"
                        if pos_key in (st.get("open_positions") or {}):
                            continue
                        _execute_order_internal(st, {
                            "symbol": sym,
                            "side": "BUY" if act == "LONG" else "SELL",
                            "order_type": "MARKET",
                            "interval": tf,
                            "entry": (sig.get("levels") or {}).get("entry") or sig.get("price"),
                            "sl": (sig.get("levels") or {}).get("sl") or 0,
                            "tp": (sig.get("levels") or {}).get("tp2") or 0,
                            "leverage": (sig.get("recommended") or {}).get("leverage"),
                            "reason": f"Auto AI ({act} punteggio {score} >= {min_score})",
                        })

            mutate_state(_tick)
        except Exception:
            continue


ENGINE_THREAD = threading.Thread(target=_background_engine, daemon=True)
ENGINE_THREAD.start()


@app.route("/")
def index():
    return render_template("index.html")


@app.route("/manifest.json")
def manifest():
    data = {
        "name": "Vaultex • Multi-Mercato Cripto, Azioni, Materie Prime",
        "short_name": "Vaultex",
        "start_url": "/",
        "display": "standalone",
        "background_color": "#070a10",
        "theme_color": "#070a10",
        "icons": [],
    }
    return Response(json.dumps(data), mimetype="application/manifest+json")


@app.route("/sw.js")
def service_worker():
    js = "self.addEventListener('install', e => self.skipWaiting()); self.addEventListener('activate', e => self.clients.claim());"
    return Response(js, mimetype="application/javascript")


@app.route("/api/markets", methods=["GET"])
def api_markets():
    mkt = request.args.get("market") or "ALL"
    markets = _fetch_all_markets(mkt)
    return jsonify({"status": "ok", "market": mkt.upper(), "markets": markets})


@app.route("/api/status", methods=["GET", "POST"])
def api_status():
    if request.method == "POST":
        body = request.get_json(silent=True) or {}

        def _apply_post(st):
            if "trading_mode" in body and str(body["trading_mode"]).upper() in ("VST", "LIVE"):
                st["trading_mode"] = str(body["trading_mode"]).upper()
            if "timeframe" in body and body["timeframe"]:
                st["timeframe"] = str(body["timeframe"])
            if "market_filter" in body and body["market_filter"]:
                st["market_filter"] = str(body["market_filter"]).upper()
            if "auto_trade_enabled" in body:
                prev_val = bool(st.get("auto_trade_enabled", False))
                new_val = bool(body["auto_trade_enabled"])
                st["auto_trade_enabled"] = new_val
                if new_val:
                    st.setdefault("risk_settings", {})["emergency_lock"] = False
                if prev_val != new_val:
                    _append_log(
                        st,
                        "AUTO_TRADE",
                        "SYSTEM",
                        "",
                        "Cambio stato Trading Automatico AI",
                        {"code": 0, "msg": "AUTO-TRADE ATTIVO" if new_val else "AUTO-TRADE DISATTIVO"},
                    )
            if "ai_min_score" in body:
                try:
                    st["ai_min_score"] = max(0, min(100, int(float(body["ai_min_score"]))))
                except Exception:
                    pass
            if "signal_filter_directions" in body and isinstance(body["signal_filter_directions"], list):
                st["signal_filter_directions"] = [str(x).upper() for x in body["signal_filter_directions"] if x]
            if isinstance(body.get("risk_settings"), dict):
                st.setdefault("risk_settings", {}).update(body["risk_settings"])
            if isinstance(body.get("trade_manager"), dict):
                st.setdefault("trade_manager", {}).update(body["trade_manager"])
            _sync_account_from_bingx(st)

        st, _ = mutate_state(_apply_post)
    else:
        def _apply_get(st):
            _sync_account_from_bingx(st)

        st, _ = mutate_state(_apply_get)

    safe_st = dict(st)
    safe_st["status"] = "ok"
    safe_st["auto_trade_enabled"] = bool(st.get("auto_trade_enabled", False))
    safe_st.pop("credentials", None)
    return jsonify(safe_st)


@app.route("/api/keys", methods=["GET", "POST"])
def api_keys():
    if request.method == "POST":
        body = request.get_json(silent=True) or {}

        def _save_keys(st):
            creds = dict(st.get("credentials") or {})
            for field in ("vst_api_key", "vst_secret_key", "live_api_key", "live_secret_key"):
                if field in body:
                    val = str(body[field] or "").strip()
                    # Se un campo arriva vuoto ma era già impostato, preserva il valore esistente
                    if val != "" or not creds.get(field):
                        creds[field] = val
            st["credentials"] = creds
            _sync_account_from_bingx(st)
            return (st.get("balance_info") or {}).get("api_connected"), (st.get("balance_info") or {}).get("api_error")

        _, (connected, api_err) = mutate_state(_save_keys)
        msg = "Chiavi salvate e sincronizzate" if connected else (api_err or "Chiavi salvate")
        return jsonify({"status": "ok", "connected": bool(connected), "msg": msg})

    st = load_state()
    creds = st.get("credentials") or {}

    def _mask(k):
        if not k:
            return "Non impostata"
        return f"{k[:4]}...{k[-4:]}" if len(k) > 8 else "****"

    return jsonify({
        "status": "ok",
        "masked_vst_api": _mask(creds.get("vst_api_key") or ""),
        "masked_live_api": _mask(creds.get("live_api_key") or ""),
    })


@app.route("/api/klines", methods=["GET"])
def api_klines():
    symbol = _normalize_symbol_bx(request.args.get("symbol") or "BTC-USDT")
    interval = request.args.get("interval") or "15m"
    limit = max(20, min(200, int(request.args.get("limit") or 70)))
    candles = _fetch_candles(symbol, interval=interval, limit=limit)
    closes = [c["close"] for c in candles]
    ema9 = [round(x, 6) for x in _calc_ema(closes, 9)]
    ema21 = [round(x, 6) for x in _calc_ema(closes, 21)]
    last_px = closes[-1] if closes else 0
    mkt_code, mkt_label, _ = _classify_market(symbol)
    return jsonify({
        "status": "ok",
        "symbol": symbol,
        "market": mkt_code,
        "category": mkt_label,
        "interval": interval,
        "candles": candles,
        "ema9": ema9,
        "ema21": ema21,
        "lastPrice": last_px,
    })


@app.route("/api/analyze", methods=["GET"])
def api_analyze():
    symbol = _normalize_symbol_bx(request.args.get("symbol") or "BTC-USDT")
    req_tf = request.args.get("interval")

    def _run_analyze(st):
        tf = req_tf or st.get("timeframe") or "15m"
        sig = _compute_signal_for_symbol(st, symbol, interval=tf)
        st.setdefault("signals", {})[symbol] = sig
        return sig

    _, sig = mutate_state(_run_analyze)
    return jsonify({"status": "ok", "data": sig})


@app.route("/api/execute_order", methods=["POST"])
def api_execute_order():
    body = request.get_json(silent=True) or {}
    _, res = mutate_state(lambda st: _execute_order_internal(st, body))
    return jsonify(res)


@app.route("/api/move_be", methods=["POST"])
def api_move_be():
    body = request.get_json(silent=True) or {}
    sym = _normalize_symbol_bx(body.get("symbol") or "BTC-USDT")

    def _move(st):
        updated = 0
        for _, p in (st.get("open_positions") or {}).items():
            if p.get("symbol") == sym and float(p.get("entry_price") or 0) > 0:
                p["sl_price"] = float(p["entry_price"])
                updated += 1
        return updated

    _, updated = mutate_state(_move)
    return jsonify({"status": "ok", "msg": f"Break Even impostato su {updated} posizione/i di {sym}"})


@app.route("/api/adjust_sltp", methods=["POST"])
def api_adjust_sltp():
    body = request.get_json(silent=True) or {}
    sym = _normalize_symbol_bx(body.get("symbol") or "BTC-USDT")
    sl = float(body.get("sl") or 0)
    tp = float(body.get("tp") or 0)

    def _adj(st):
        updated = 0
        for _, p in (st.get("open_positions") or {}).items():
            if p.get("symbol") == sym:
                if sl > 0:
                    p["sl_price"] = sl
                if tp > 0:
                    p["tp_price"] = tp
                updated += 1
        return updated

    _, updated = mutate_state(_adj)
    return jsonify({"status": "ok", "msg": f"SL/TP aggiornati su {updated} posizione/i di {sym}"})


@app.route("/api/close_filtered", methods=["POST"])
def api_close_filtered():
    body = request.get_json(silent=True) or {}
    flt = str(body.get("filter") or "ALL").upper()

    def _close_flt(st):
        closed = 0
        for _, p in list((st.get("open_positions") or {}).items()):
            pnl = float(p.get("unrealized_pnl") or 0)
            match = (flt == "ALL") or (flt == "PROFIT" and pnl > 0) or (flt in ("LOSS", "STOP") and pnl < 0)
            if match:
                r = _close_single_position(st, p.get("symbol"), p.get("side"), p.get("size"))
                if r.get("status") == "ok":
                    closed += 1
        return closed

    _, closed = mutate_state(_close_flt)
    return jsonify({"status": "ok", "msg": f"Chiuse {closed} posizioni (filtro: {flt})"})


@app.route("/api/close_orders", methods=["POST"])
def api_close_orders():
    st = load_state()
    mode, base_url, api_key, secret_key = _active_creds(st)
    if not api_key or not secret_key:
        return jsonify({"status": "error", "msg": f"Chiavi {mode} mancanti"})
    res = bingx_signed_request("DELETE", "/openApi/swap/v2/trade/allOpenOrders", {}, base_url, api_key, secret_key)

    def _clear_ord(s):
        s["open_orders"] = {}
        _append_log(s, "CANCEL_ORDERS", "ALL", "", "Chiusura ordini aperti", res)

    mutate_state(_clear_ord)
    return jsonify({"status": "ok", "msg": (res or {}).get("msg") or "Ordini aperti gestiti"})


@app.route("/api/close_position", methods=["POST"])
def api_close_position():
    body = request.get_json(silent=True) or {}
    _, res = mutate_state(lambda st: _close_single_position(st, body.get("symbol"), body.get("side"), body.get("quantity")))
    return jsonify(res)


@app.route("/api/close_all_positions", methods=["POST"])
def api_close_all_positions():
    def _close_all(st):
        closed = 0
        for _, p in list((st.get("open_positions") or {}).items()):
            r = _close_single_position(st, p.get("symbol"), p.get("side"), p.get("size"))
            if r.get("status") == "ok":
                closed += 1
        return closed

    _, closed = mutate_state(_close_all)
    return jsonify({"status": "ok", "msg": f"Chiuse {closed} posizioni aperte"})


if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5000))
    app.run(host="0.0.0.0", port=port, debug=False)
