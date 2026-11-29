import hashlib
import hmac
import json
import math
import os
import threading
import time
from datetime import datetime
from urllib.parse import urlencode
from zoneinfo import ZoneInfo

import requests
from flask import Flask, jsonify, render_template, request, send_from_directory

app = Flask(__name__)

BINGX_LIVE_URL = "https://open-api.bingx.com"
BINGX_VST_URL = "https://open-api-vst.bingx.com"
KEYS_FILE = "bingx_pro_keys.json"
MIN_START_MARGIN_USDT = 2.0
TZ_ROME = ZoneInfo("Europe/Rome")
ALLOWED_TIMEFRAMES = {"1m", "3m", "5m", "15m", "30m", "1h", "2h", "4h", "6h", "12h", "1d"}

HIGHER_TIMEFRAME_MAP = {
    "1m": "5m",
    "3m": "15m",
    "5m": "15m",
    "15m": "1h",
    "30m": "2h",
    "1h": "4h",
    "2h": "6h",
    "4h": "1d",
    "6h": "1d",
    "12h": "1d",
    "1d": "1d",
}

TF_PROFILES = {
    "1m":  {"rsi_long": 56.0, "rsi_short": 44.0, "vol_min": 1.10, "sl_atr": 1.4, "tp1_atr": 1.2, "tp2_atr": 2.2, "tp3_atr": 3.2, "max_drift_atr": 0.50},
    "3m":  {"rsi_long": 55.5, "rsi_short": 44.5, "vol_min": 1.05, "sl_atr": 1.5, "tp1_atr": 1.3, "tp2_atr": 2.4, "tp3_atr": 3.4, "max_drift_atr": 0.55},
    "5m":  {"rsi_long": 55.0, "rsi_short": 45.0, "vol_min": 1.00, "sl_atr": 1.5, "tp1_atr": 1.3, "tp2_atr": 2.5, "tp3_atr": 3.5, "max_drift_atr": 0.60},
    "15m": {"rsi_long": 54.0, "rsi_short": 46.0, "vol_min": 0.95, "sl_atr": 1.6, "tp1_atr": 1.4, "tp2_atr": 2.6, "tp3_atr": 3.8, "max_drift_atr": 0.65},
    "30m": {"rsi_long": 53.5, "rsi_short": 46.5, "vol_min": 0.90, "sl_atr": 1.7, "tp1_atr": 1.5, "tp2_atr": 2.8, "tp3_atr": 4.0, "max_drift_atr": 0.70},
    "1h":  {"rsi_long": 53.0, "rsi_short": 47.0, "vol_min": 0.85, "sl_atr": 1.8, "tp1_atr": 1.6, "tp2_atr": 3.0, "tp3_atr": 4.2, "max_drift_atr": 0.75},
    "2h":  {"rsi_long": 53.0, "rsi_short": 47.0, "vol_min": 0.85, "sl_atr": 1.8, "tp1_atr": 1.6, "tp2_atr": 3.0, "tp3_atr": 4.5, "max_drift_atr": 0.80},
    "4h":  {"rsi_long": 52.5, "rsi_short": 47.5, "vol_min": 0.80, "sl_atr": 2.0, "tp1_atr": 1.8, "tp2_atr": 3.2, "tp3_atr": 4.8, "max_drift_atr": 0.85},
    "6h":  {"rsi_long": 52.5, "rsi_short": 47.5, "vol_min": 0.80, "sl_atr": 2.0, "tp1_atr": 1.8, "tp2_atr": 3.2, "tp3_atr": 4.8, "max_drift_atr": 0.85},
    "12h": {"rsi_long": 52.0, "rsi_short": 48.0, "vol_min": 0.75, "sl_atr": 2.2, "tp1_atr": 2.0, "tp2_atr": 3.5, "tp3_atr": 5.0, "max_drift_atr": 0.90},
    "1d":  {"rsi_long": 52.0, "rsi_short": 48.0, "vol_min": 0.75, "sl_atr": 2.2, "tp1_atr": 2.0, "tp2_atr": 3.5, "tp3_atr": 5.0, "max_drift_atr": 0.95},
}

STATE_LOCK = threading.RLock()
SERVER_START_TS = time.time()

DEFAULT_STATE = {
    "trading_mode": "VST",
    "live_api_key": "",
    "live_secret_key": "",
    "vst_api_key": "",
    "vst_secret_key": "",
    "monitor_enabled": True,
    "auto_trade_enabled": False,
    "timeframe": "15m",
    "scan_interval_sec": 6,
    "scanner_limit": 20,
    "custom_leverage": None,
    "trade_manager": {
        "order_type": "MARKET",         # MARKET | LIMIT | STOP
        "lot_calc_mode": "Risk Balance", # None | Cash Amount | Risk Balance | Risk Equity
        "cash_amount_usd": 100.0,
        "reward_multiplier": 2.0,
        "market_order_mode": True,
        "be_display_mode": "Profit/Loss",
    },
    "risk_settings": {
        "auto_lot_enabled": True,
        "risk_per_trade_pct": 2.0,
        "max_concurrent_positions": 3,
        "duplicate_cooldown_sec": 90,
        "max_slippage_pct": 0.35,
        "volatility_sl_enabled": True,
        "multi_tp_enabled": True,
        "partial_close_enabled": True,
        "partial_close_pct": 50.0,
        "break_even_enabled": True,
        "break_even_trigger_pct": 0.8,
        "trailing_stop_enabled": True,
        "trailing_distance_pct": 0.6,
        "emergency_lock": False,
    },
    "daily_reset_ts_ms": int(time.time() * 1000),
    "monthly_reset_ts_ms": int(time.time() * 1000),
    "last_run": "--:--:--",
    "balance_info": {
        "asset": "USDT",
        "balance_usdt": 0.0,
        "available_usdt": 0.0,
        "unrealized_pnl_usdt": 0.0,
        "equity_usdt": 0.0,
        "daily_pnl_usdt": 0.0,
        "daily_pnl_pct": 0.0,
        "monthly_pnl_usdt": 0.0,
        "monthly_pnl_pct": 0.0,
        "last_sync": "--:--:--",
        "api_connected": False,
        "api_error": "",
    },
    "signals": {},
    "open_positions": {},
    "open_orders": [],
    "position_runtime": {},
    "recent_orders_map": {},
    "trade_logs": [],
    "signal_alerts": [],
}

STATE = json.loads(json.dumps(DEFAULT_STATE))
MARKETS_CACHE = {"ts": 0.0, "data": [], "specs": {}}


def now_rome_str() -> str:
    return datetime.now(TZ_ROME).strftime("%H:%M:%S")


def get_day_start_rome_ms() -> int:
    now_rome = datetime.now(TZ_ROME)
    start_dt = datetime(now_rome.year, now_rome.month, now_rome.day, 0, 0, 0, tzinfo=TZ_ROME)
    return int(start_dt.timestamp() * 1000)


def get_month_start_rome_ms() -> int:
    now_rome = datetime.now(TZ_ROME)
    start_dt = datetime(now_rome.year, now_rome.month, 1, 0, 0, 0, tzinfo=TZ_ROME)
    return int(start_dt.timestamp() * 1000)


def compute_period_pct(pnl_usdt: float, current_balance: float) -> float:
    if abs(pnl_usdt) < 1e-9:
        return 0.0
    base = max(current_balance - pnl_usdt, current_balance, MIN_START_MARGIN_USDT)
    return round((pnl_usdt / base) * 100.0, 2) if base > 0 else 0.0


def resolve_active_timeframe(req_tf: str | None = None) -> str:
    if req_tf and str(req_tf).strip() in ALLOWED_TIMEFRAMES:
        return str(req_tf).strip()
    with STATE_LOCK:
        tf = str(STATE.get("timeframe") or "15m").strip()
    return tf if tf in ALLOWED_TIMEFRAMES else "15m"


def get_active_credentials():
    with STATE_LOCK:
        mode = str(STATE.get("trading_mode") or "VST").upper()
        if mode == "LIVE":
            return BINGX_LIVE_URL, STATE.get("live_api_key", ""), STATE.get("live_secret_key", ""), "LIVE"
        return BINGX_VST_URL, STATE.get("vst_api_key", ""), STATE.get("vst_secret_key", ""), "VST"


def load_persisted_keys():
    if os.path.exists(KEYS_FILE):
        try:
            with open(KEYS_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
                with STATE_LOCK:
                    STATE["live_api_key"] = str(data.get("live_api_key") or "").strip()
                    STATE["live_secret_key"] = str(data.get("live_secret_key") or "").strip()
                    STATE["vst_api_key"] = str(data.get("vst_api_key") or "").strip()
                    STATE["vst_secret_key"] = str(data.get("vst_secret_key") or "").strip()
                    if data.get("trading_mode") in {"LIVE", "VST"}:
                        STATE["trading_mode"] = data["trading_mode"]
        except Exception:
            pass

    for env_key, state_field in [
        ("BINGX_LIVE_API_KEY", "live_api_key"),
        ("BINGX_LIVE_SECRET_KEY", "live_secret_key"),
        ("BINGX_VST_API_KEY", "vst_api_key"),
        ("BINGX_VST_SECRET_KEY", "vst_secret_key"),
    ]:
        if os.environ.get(env_key):
            STATE[state_field] = os.environ[env_key].strip()


def save_persisted_keys():
    with STATE_LOCK:
        payload = {
            "trading_mode": STATE["trading_mode"],
            "live_api_key": STATE["live_api_key"],
            "live_secret_key": STATE["live_secret_key"],
            "vst_api_key": STATE["vst_api_key"],
            "vst_secret_key": STATE["vst_secret_key"],
        }
    with open(KEYS_FILE, "w", encoding="utf-8") as f:
        json.dump(payload, f, indent=2)


def mask_secret(val: str) -> str:
    if not val:
        return "--"
    if len(val) <= 8:
        return "*" * len(val)
    return f"{val[:4]}...{val[-4:]}"


def sign_params(params: dict, secret_key: str) -> str:
    sorted_items = sorted((k, v) for k, v in params.items() if v is not None and v != "")
    query = urlencode(sorted_items)
    signature = hmac.new(
        secret_key.encode("utf-8"),
        query.encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()
    return f"{query}&signature={signature}"


def bingx_request(method: str, path: str, params: dict = None, signed: bool = False):
    params = dict(params or {})
    base_url, api_key, secret_key, mode = get_active_credentials()
    target_base = base_url if signed else BINGX_LIVE_URL
    headers = {"X-BX-APIKEY": api_key if signed else ""}

    if signed:
        if not api_key or not secret_key:
            return {"code": -1, "msg": f"Chiavi API {mode} non configurate"}
        params["timestamp"] = int(time.time() * 1000)
        params.setdefault("recvWindow", 10000)
        query_with_sig = sign_params(params, secret_key)
        url = f"{target_base}{path}?{query_with_sig}"
        try:
            resp = requests.request(method.upper(), url, headers=headers, timeout=10)
            return resp.json()
        except Exception as exc:
            return {"code": -2, "msg": str(exc)}
    else:
        url = f"{target_base}{path}"
        try:
            resp = requests.request(method.upper(), url, params=params, headers=headers, timeout=10)
            return resp.json()
        except Exception as exc:
            return {"code": -2, "msg": str(exc)}


def fetch_bingx_markets(force: bool = False):
    now = time.time()
    if not force and MARKETS_CACHE["data"] and (now - MARKETS_CACHE["ts"]) < 2.0:
        return MARKETS_CACHE["data"]

    contracts_res = bingx_request("GET", "/openApi/swap/v2/quote/contracts", signed=False)
    ticker_res = bingx_request("GET", "/openApi/swap/v2/quote/ticker", signed=False)

    specs_map = {}
    if isinstance(contracts_res, dict) and contracts_res.get("code") == 0:
        for item in contracts_res.get("data") or []:
            sym = str(item.get("symbol") or "").upper()
            try:
                max_lev = int(float(item.get("maxLongLeverage") or item.get("maxLeverage") or 20))
            except Exception:
                max_lev = 20
            try:
                qty_prec = int(float(item.get("quantityPrecision") if item.get("quantityPrecision") is not None else 3))
            except Exception:
                qty_prec = 3
            try:
                price_prec = int(float(item.get("pricePrecision") if item.get("pricePrecision") is not None else 4))
            except Exception:
                price_prec = 4
            try:
                min_qty = float(item.get("minQty") or item.get("tradeMinQuantity") or 0.0)
            except Exception:
                min_qty = 0.0

            specs_map[sym] = {
                "maxLeverage": max(1, max_lev),
                "quantityPrecision": max(0, min(8, qty_prec)),
                "pricePrecision": max(0, min(8, price_prec)),
                "minQty": max(0.0, min_qty),
            }

    ticker_list = []
    if isinstance(ticker_res, dict) and ticker_res.get("code") == 0:
        raw_data = ticker_res.get("data")
        if isinstance(raw_data, list):
            ticker_list = raw_data
        elif isinstance(raw_data, dict):
            ticker_list = [raw_data]

    markets = []
    for t in ticker_list:
        sym = str(t.get("symbol") or "").upper()
        if not sym.endswith("-USDT"):
            continue
        try:
            last_price = float(t.get("lastPrice") or t.get("close") or 0.0)
        except Exception:
            last_price = 0.0
        if last_price <= 0:
            continue

        try:
            chg_pct = float(t.get("priceChangePercent") or 0.0)
        except Exception:
            chg_pct = 0.0
        try:
            high_24h = float(t.get("highPrice") or last_price)
            low_24h = float(t.get("lowPrice") or last_price)
            vol_24h = float(t.get("quoteVolume") or t.get("volume") or 0.0)
        except Exception:
            high_24h, low_24h, vol_24h = last_price, last_price, 0.0

        spec = specs_map.get(sym, {"maxLeverage": 20, "quantityPrecision": 3, "pricePrecision": 4, "minQty": 0.0})
        markets.append({
            "symbol": sym,
            "base": sym.split("-")[0],
            "lastPrice": last_price,
            "priceChangePercent": chg_pct,
            "high24h": high_24h,
            "low24h": low_24h,
            "volume24h": vol_24h,
            "maxLeverage": spec["maxLeverage"],
            "quantityPrecision": spec["quantityPrecision"],
            "pricePrecision": spec["pricePrecision"],
            "minQty": spec["minQty"],
        })

    markets.sort(key=lambda x: x["volume24h"], reverse=True)
    if markets:
        MARKETS_CACHE["ts"] = now
        MARKETS_CACHE["data"] = markets
        MARKETS_CACHE["specs"] = specs_map
    return markets


def fetch_orderbook(symbol: str, limit: int = 10):
    sym = symbol.upper().strip()
    if not sym.endswith("-USDT") and "-" not in sym:
        sym = f"{sym}-USDT"
    res = bingx_request("GET", "/openApi/swap/v2/quote/depth", params={"symbol": sym, "limit": limit}, signed=False)
    bids, asks = [], []
    if isinstance(res, dict) and res.get("code") == 0:
        data = res.get("data") or {}
        for b in (data.get("bids") or [])[:limit]:
            try:
                bids.append({"price": float(b[0]), "qty": float(b[1])})
            except Exception:
                pass
        for a in (data.get("asks") or [])[:limit]:
            try:
                asks.append({"price": float(a[0]), "qty": float(a[1])})
            except Exception:
                pass
    return {"symbol": sym, "bids": bids, "asks": asks}


def get_contract_spec(symbol: str) -> dict:
    sym = symbol.upper().strip()
    if not sym.endswith("-USDT") and "-" not in sym:
        sym = f"{sym}-USDT"
    if not MARKETS_CACHE["specs"]:
        fetch_bingx_markets(force=False)
    return MARKETS_CACHE["specs"].get(
        sym,
        {"maxLeverage": 20, "quantityPrecision": 3, "pricePrecision": 4, "minQty": 0.0},
    )


def round_step_down(value: float, decimals: int) -> float:
    if value <= 0:
        return 0.0
    factor = 10 ** max(0, int(decimals))
    return math.floor(value * factor) / factor


def fetch_klines(symbol: str, interval: str = "15m", limit: int = 120):
    tf = resolve_active_timeframe(interval)
    res = bingx_request(
        "GET",
        "/openApi/swap/v2/quote/klines",
        params={"symbol": symbol.upper(), "interval": tf, "limit": limit},
        signed=False,
    )
    if not isinstance(res, dict) or res.get("code") != 0:
        return []
    rows = res.get("data") or []
    candles = []
    for r in rows:
        try:
            if isinstance(r, dict):
                ts = int(r.get("time") or 0)
                o = float(r.get("open"))
                h = float(r.get("high"))
                l = float(r.get("low"))
                c = float(r.get("close"))
                v = float(r.get("volume") or 0.0)
            else:
                ts = int(r[0]) if len(r) > 0 else 0
                o = float(r[1])
                h = float(r[2])
                l = float(r[3])
                c = float(r[4])
                v = float(r[5]) if len(r) > 5 else 0.0
            if o > 0 and h > 0 and l > 0 and c > 0:
                candles.append({"time": ts, "open": o, "high": h, "low": l, "close": c, "volume": v})
        except Exception:
            continue
    candles.sort(key=lambda x: x["time"])
    return candles


def compute_ema_series(values, period: int):
    if not values:
        return []
    k = 2.0 / (period + 1)
    out = [values[0]]
    for v in values[1:]:
        out.append(v * k + out[-1] * (1 - k))
    return out


def compute_rsi(closes, period: int = 14):
    if len(closes) <= period:
        return 50.0
    gains, losses = [], []
    for i in range(1, len(closes)):
        diff = closes[i] - closes[i - 1]
        gains.append(max(0.0, diff))
        losses.append(max(0.0, -diff))
    avg_gain = sum(gains[-period:]) / period
    avg_loss = sum(losses[-period:]) / period
    if avg_loss == 0.0:
        return 85.0 if avg_gain > 0.0 else 50.0
    rs = avg_gain / avg_loss
    return 100.0 - (100.0 / (1.0 + rs))


def compute_atr(candles, period: int = 14):
    if len(candles) < 2:
        return (candles[-1]["high"] - candles[-1]["low"]) if candles else 0.0
    trs = []
    for i in range(1, len(candles)):
        h = candles[i]["high"]
        l = candles[i]["low"]
        prev_c = candles[i - 1]["close"]
        trs.append(max(h - l, abs(h - prev_c), abs(l - prev_c)))
    return sum(trs[-period:]) / min(period, len(trs))


def compute_dynamic_leverage(capital_usdt: float, max_lev: int = 20) -> int:
    with STATE_LOCK:
        custom_lev = STATE.get("custom_leverage")
    if custom_lev is not None and int(custom_lev) > 0:
        return max(1, min(int(max_lev or 125), int(custom_lev)))
    if capital_usdt <= 5.0:
        target = 20
    elif capital_usdt <= 25.0:
        target = 15
    elif capital_usdt <= 100.0:
        target = 10
    else:
        target = 5
    return max(1, min(int(max_lev or 20), target))


def compute_auto_margin(balance_usdt: float, available_usdt: float, equity_usdt: float = 0.0, risk_pct: float = 2.0, sl_dist_pct: float = 1.0) -> float:
    with STATE_LOCK:
        tm = dict(STATE.get("trade_manager") or {})
        auto_lot = bool(STATE.get("risk_settings", {}).get("auto_lot_enabled", True))

    lot_mode = str(tm.get("lot_calc_mode") or "Risk Balance")
    if lot_mode == "None":
        return MIN_START_MARGIN_USDT
    if lot_mode == "Cash Amount":
        cash_u = max(MIN_START_MARGIN_USDT, float(tm.get("cash_amount_usd") or 100.0))
        funds = available_usdt if available_usdt > 0 else (balance_usdt if balance_usdt > 0 else cash_u)
        return round(min(funds if funds > 0 else cash_u, cash_u), 4)

    base_capital = equity_usdt if (lot_mode == "Risk Equity" and equity_usdt > 0) else (available_usdt if available_usdt > 0 else balance_usdt)
    if base_capital <= 2.5:
        return MIN_START_MARGIN_USDT
    if not auto_lot:
        return round(max(MIN_START_MARGIN_USDT, min(base_capital * 0.20, 10.0)), 4)

    risk_usdt = base_capital * (max(0.5, min(10.0, float(risk_pct or 2.0))) / 100.0)
    safe_sl = max(0.25, float(sl_dist_pct or 1.0))
    margin = (risk_usdt / (safe_sl / 100.0)) * 0.25
    return round(max(MIN_START_MARGIN_USDT, min(base_capital * 0.35, margin)), 4)


def compute_order_qty(margin_usdt: float, price: float, leverage: int, spec: dict) -> float:
    if price <= 0:
        return 0.001
    notional = max(MIN_START_MARGIN_USDT, margin_usdt) * max(1, int(leverage))
    raw_qty = notional / price
    qty_prec = int(spec.get("quantityPrecision", 3))
    min_qty = float(spec.get("minQty") or 0.0)
    qty = round_step_down(raw_qty, qty_prec)
    if min_qty > 0 and qty < min_qty:
        qty = round_step_down(min_qty, qty_prec)
    if qty <= 0:
        qty = max(0.001, 1.0 / (10 ** max(1, min(4, qty_prec))))
    return qty


def get_htf_bias(symbol: str, base_tf: str) -> str:
    htf = HIGHER_TIMEFRAME_MAP.get(base_tf, "1h")
    if htf == base_tf:
        return "BOTH"
    htf_candles = fetch_klines(symbol, interval=htf, limit=60)
    if len(htf_candles) < 25:
        return "BOTH"
    closed = htf_candles[:-1]
    closes = [c["close"] for c in closed]
    ema9 = compute_ema_series(closes, 9)[-1]
    ema21 = compute_ema_series(closes, 21)[-1]
    rsi = compute_rsi(closes, 14)
    if ema9 > ema21 and rsi >= 51.0:
        return "LONG"
    if ema9 < ema21 and rsi <= 49.0:
        return "SHORT"
    return "WAIT"


def analyze_symbol(symbol: str, interval: str = None):
    sym = symbol.upper().strip()
    if not sym.endswith("-USDT") and "-" not in sym:
        sym = f"{sym}-USDT"

    tf = resolve_active_timeframe(interval)
    prof = TF_PROFILES.get(tf, TF_PROFILES["15m"])
    htf = HIGHER_TIMEFRAME_MAP.get(tf, "1h")

    markets = fetch_bingx_markets(force=False)
    mkt_obj = next((m for m in markets if m["symbol"] == sym), None)
    candles = fetch_klines(sym, interval=tf, limit=120)
    if len(candles) < 26:
        return None

    live_price = float(mkt_obj["lastPrice"]) if mkt_obj else float(candles[-1]["close"])
    if live_price <= 0:
        return None

    spec = get_contract_spec(sym)
    price_prec = int(spec["pricePrecision"])
    max_lev = int(spec["maxLeverage"])

    closed = candles[:-1]
    closes = [c["close"] for c in closed]
    vols = [c["volume"] for c in closed]

    ema9_arr = compute_ema_series(closes, 9)
    ema21_arr = compute_ema_series(closes, 21)
    ema9 = ema9_arr[-1]
    ema21 = ema21_arr[-1]
    prev_ema9 = ema9_arr[-2]
    prev_ema21 = ema21_arr[-2]

    rsi = compute_rsi(closes, 14)
    atr = compute_atr(closed, 14)

    avg_vol = (sum(vols[-20:]) / max(1, len(vols[-20:]))) if vols else 0.0
    curr_vol = vols[-1] if vols else 0.0
    vol_ratio = round(curr_vol / avg_vol, 2) if avg_vol > 0 else 0.0

    last_c = closed[-1]
    step = atr if atr > 0 else max(live_price * 0.0015, abs(last_c["high"] - last_c["low"]))
    drift_atr = abs(live_price - last_c["close"]) / step if step > 0 else 0.0
    htf_bias = get_htf_bias(sym, tf)

    cross_bull = prev_ema9 <= prev_ema21 and ema9 > ema21
    cross_bear = prev_ema9 >= prev_ema21 and ema9 < ema21

    long_cond = (
        ema9 > ema21
        and prof["rsi_long"] <= rsi <= 74.0
        and last_c["close"] > last_c["open"]
        and vol_ratio >= prof["vol_min"]
        and htf_bias in {"BOTH", "LONG"}
        and drift_atr <= prof["max_drift_atr"]
    )
    short_cond = (
        ema9 < ema21
        and 26.0 <= rsi <= prof["rsi_short"]
        and last_c["close"] < last_c["open"]
        and vol_ratio >= prof["vol_min"]
        and htf_bias in {"BOTH", "SHORT"}
        and drift_atr <= prof["max_drift_atr"]
    )

    if long_cond:
        action = "LONG"
    elif short_cond:
        action = "SHORT"
    else:
        action = "WAIT"

    bias_dir = "SHORT" if (ema9 < ema21 and rsi < 50) else "LONG"
    calc_dir = action if action in {"LONG", "SHORT"} else bias_dir

    score = 50
    if (ema9 > ema21 and calc_dir == "LONG") or (ema9 < ema21 and calc_dir == "SHORT"):
        score += 14
    if cross_bull or cross_bear:
        score += 8
    if (rsi >= prof["rsi_long"] and calc_dir == "LONG") or (rsi <= prof["rsi_short"] and calc_dir == "SHORT"):
        score += 10
    if vol_ratio >= prof["vol_min"]:
        score += 8
    if htf_bias == calc_dir:
        score += 8
    if action == "WAIT":
        score = min(score, 74)
    ai_score = min(98, max(35, score))

    with STATE_LOCK:
        bal_usdt = float(STATE["balance_info"].get("balance_usdt") or 0.0)
        avail_usdt = float(STATE["balance_info"].get("available_usdt") or 0.0)
        eq_usdt = float(STATE["balance_info"].get("equity_usdt") or 0.0)
        risk_cfg = dict(STATE.get("risk_settings") or {})
        tm_cfg = dict(STATE.get("trade_manager") or {})

    decimals = max(2, min(8, price_prec))
    sl_mult = prof["sl_atr"] if risk_cfg.get("volatility_sl_enabled", True) else 1.2
    rew_mult = max(0.5, float(tm_cfg.get("reward_multiplier") or 2.0))
    sl_step = step * sl_mult

    if calc_dir == "LONG":
        sl_p = round(live_price - sl_step, decimals)
        tp1_p = round(live_price + sl_step * 1.0, decimals)
        tp2_p = round(live_price + sl_step * rew_mult, decimals)
        tp3_p = round(live_price + sl_step * (rew_mult * 1.4), decimals)
    else:
        sl_p = round(live_price + sl_step, decimals)
        tp1_p = round(live_price - sl_step * 1.0, decimals)
        tp2_p = round(live_price - sl_step * rew_mult, decimals)
        tp3_p = round(live_price - sl_step * (rew_mult * 1.4), decimals)

    sl_dist_pct = (abs(live_price - sl_p) / live_price) * 100.0 if live_price > 0 else 1.0
    margin_usdt = compute_auto_margin(
        bal_usdt,
        avail_usdt,
        equity_usdt=eq_usdt,
        risk_pct=float(risk_cfg.get("risk_per_trade_pct", 2.0)),
        sl_dist_pct=sl_dist_pct,
    )
    lev = compute_dynamic_leverage(margin_usdt, max_lev)
    qty = compute_order_qty(margin_usdt, live_price, lev, spec)

    return {
        "symbol": sym,
        "timeframe": tf,
        "htf": htf,
        "htf_bias": htf_bias,
        "price": round(live_price, decimals),
        "action": action,
        "bias_dir": bias_dir,
        "ai_score": ai_score,
        "indicators": {
            "ema9": round(ema9, decimals),
            "ema21": round(ema21, decimals),
            "rsi": round(rsi, 1),
            "atr": round(atr, decimals),
            "vol_ratio": vol_ratio,
        },
        "levels": {
            "entry": round(live_price, decimals),
            "sl": sl_p,
            "tp1": tp1_p,
            "tp2": tp2_p,
            "tp3": tp3_p,
            "rr": f"1:{round(rew_mult, 2)}",
        },
        "recommended": {
            "leverage": lev,
            "qty": qty,
            "margin_usdt": margin_usdt,
        },
        "reason": f"{action} [{tf}] • EMA9 {'>' if ema9 > ema21 else '<'} EMA21 • RSI {rsi:.1f} • ATR {round(atr, decimals)} • HTF({htf})={htf_bias}",
    }


def sync_account_and_positions():
    _, api_key, secret_key, mode = get_active_credentials()
    if not api_key or not secret_key:
        with STATE_LOCK:
            STATE["open_positions"] = {}
            STATE["open_orders"] = []
            STATE["balance_info"]["api_connected"] = False
            STATE["balance_info"]["api_error"] = f"Inserisci API Key e Secret Key ({mode})"
            STATE["balance_info"]["last_sync"] = now_rome_str()
        return

    bal_res = bingx_request("GET", "/openApi/swap/v2/user/balance", signed=True)
    pos_res = bingx_request("GET", "/openApi/swap/v2/user/positions", signed=True)
    inc_res = bingx_request("GET", "/openApi/swap/v2/user/income", params={"limit": 100}, signed=True)
    ord_res = bingx_request("GET", "/openApi/swap/v2/trade/openOrders", signed=True)

    api_ok = isinstance(bal_res, dict) and bal_res.get("code") == 0
    api_err = "" if api_ok else str((bal_res or {}).get("msg") or f"Errore connessione {mode}")

    balance_usdt, available_usdt, unrealized_pnl = 0.0, 0.0, 0.0
    if api_ok:
        b_data = bal_res.get("data")
        items = [b_data.get("balance") or b_data] if isinstance(b_data, dict) else (b_data if isinstance(b_data, list) else [])
        for it in items:
            if not isinstance(it, dict):
                continue
            asset = str(it.get("asset") or "USDT").upper()
            if asset in {"USDT", "VST"}:
                try:
                    balance_usdt = float(it.get("balance") or it.get("walletBalance") or 0.0)
                    available_usdt = float(it.get("availableMargin") or it.get("availableBalance") or balance_usdt)
                    unrealized_pnl = float(it.get("unrealizedProfit") or it.get("crossUnPnl") or 0.0)
                except Exception:
                    pass
                break

    open_pos_map = {}
    calc_unpnl = 0.0
    if isinstance(pos_res, dict) and pos_res.get("code") == 0:
        for p in pos_res.get("data") or []:
            try:
                amt = float(p.get("positionAmt") or 0.0)
                if abs(amt) <= 0:
                    continue
                sym = str(p.get("symbol") or "").upper()
                pos_side = str(p.get("positionSide") or "").upper()
                if pos_side not in {"LONG", "SHORT"}:
                    pos_side = "LONG" if amt > 0 else "SHORT"
                entry_p = float(p.get("avgPrice") or p.get("entryPrice") or 0.0)
                mark_p = float(p.get("markPrice") or entry_p)
                un_pnl = float(p.get("unrealizedProfit") or 0.0)
                lev = int(float(p.get("leverage") or 1))
                calc_unpnl += un_pnl
                open_pos_map[sym] = {
                    "symbol": sym,
                    "side": pos_side,
                    "size": abs(amt),
                    "entry_price": entry_p,
                    "mark_price": mark_p,
                    "sl_price": float(p.get("stopLossPrice") or 0.0),
                    "tp_price": float(p.get("takeProfitPrice") or 0.0),
                    "leverage": lev,
                    "unrealized_pnl": un_pnl,
                }
            except Exception:
                continue

    if open_pos_map:
        unrealized_pnl = calc_unpnl

    open_orders_list = []
    if isinstance(ord_res, dict) and ord_res.get("code") == 0:
        raw_ords = ord_res.get("data")
        if isinstance(raw_ords, dict):
            raw_ords = raw_ords.get("orders") or []
        for o in raw_ords or []:
            if isinstance(o, dict):
                open_orders_list.append({
                    "orderId": str(o.get("orderId") or ""),
                    "symbol": str(o.get("symbol") or "").upper(),
                    "side": str(o.get("side") or "").upper(),
                    "positionSide": str(o.get("positionSide") or "").upper(),
                    "type": str(o.get("type") or "").upper(),
                    "price": float(o.get("price") or o.get("stopPrice") or 0.0),
                    "origQty": float(o.get("origQty") or 0.0),
                })

    with STATE_LOCK:
        eff_day = max(get_day_start_rome_ms(), int(STATE.get("daily_reset_ts_ms") or 0))
        eff_mon = max(get_month_start_rome_ms(), int(STATE.get("monthly_reset_ts_ms") or 0))

    daily_usdt, monthly_usdt = 0.0, 0.0
    if isinstance(inc_res, dict) and inc_res.get("code") == 0:
        for row in inc_res.get("data") or []:
            try:
                val = float(row.get("income") or 0.0)
                itype = str(row.get("incomeType") or "").upper()
                if itype in {"REALIZED_PNL", "COMMISSION", "FUNDING_FEE"}:
                    ts_ms = int(row.get("time") or 0)
                    if ts_ms >= eff_mon:
                        monthly_usdt += val
                    if ts_ms >= eff_day:
                        daily_usdt += val
            except Exception:
                continue

    equity = balance_usdt + unrealized_pnl
    with STATE_LOCK:
        if api_ok or (isinstance(pos_res, dict) and pos_res.get("code") == 0):
            STATE["open_positions"] = open_pos_map
        if isinstance(ord_res, dict) and ord_res.get("code") == 0:
            STATE["open_orders"] = open_orders_list
        if api_ok:
            STATE["balance_info"] = {
                "asset": "VST" if mode == "VST" else "USDT",
                "balance_usdt": round(balance_usdt, 4),
                "available_usdt": round(available_usdt, 4),
                "unrealized_pnl_usdt": round(unrealized_pnl, 4),
                "equity_usdt": round(equity, 4),
                "daily_pnl_usdt": round(daily_usdt, 4),
                "daily_pnl_pct": compute_period_pct(daily_usdt, balance_usdt),
                "monthly_pnl_usdt": round(monthly_usdt, 4),
                "monthly_pnl_pct": compute_period_pct(monthly_usdt, balance_usdt),
                "last_sync": now_rome_str(),
                "api_connected": True,
                "api_error": "",
            }
        else:
            STATE["balance_info"]["last_sync"] = now_rome_str()
            STATE["balance_info"]["api_connected"] = False
            STATE["balance_info"]["api_error"] = api_err


def get_live_price(symbol: str) -> float:
    res = bingx_request("GET", "/openApi/swap/v2/quote/ticker", params={"symbol": symbol}, signed=False)
    if isinstance(res, dict) and res.get("code") == 0:
        raw = res.get("data")
        item = raw[0] if isinstance(raw, list) and raw else (raw if isinstance(raw, dict) else {})
        try:
            px = float(item.get("lastPrice") or item.get("close") or 0.0)
            if px > 0:
                return px
        except Exception:
            pass
    mkt = next((m for m in fetch_bingx_markets(force=False) if m["symbol"] == symbol), None)
    return float(mkt["lastPrice"]) if mkt else 0.0


def place_bingx_order(
    symbol: str,
    side: str,
    quantity: float,
    sl: float = 0.0,
    tp: float = 0.0,
    leverage: int = 20,
    expected_price: float = 0.0,
    order_type: str = "MARKET",
    limit_price: float = 0.0,
    stop_price: float = 0.0,
):
    sym = symbol.upper().strip()
    if not sym.endswith("-USDT") and "-" not in sym:
        sym = f"{sym}-USDT"

    side_u = str(side or "BUY").upper()
    is_sell = side_u in {"SELL", "SHORT"}
    bx_side = "SELL" if is_sell else "BUY"
    pos_side = "SHORT" if is_sell else "LONG"
    otype = str(order_type or "MARKET").upper()
    if otype not in {"MARKET", "LIMIT", "STOP"}:
        otype = "MARKET"

    with STATE_LOCK:
        risk_cfg = dict(STATE.get("risk_settings") or {})
        recent_map = dict(STATE.get("recent_orders_map") or {})
        open_pos = dict(STATE.get("open_positions") or {})
        mode = STATE.get("trading_mode", "VST")

    if risk_cfg.get("emergency_lock"):
        return False, {"code": -10, "msg": "Emergency Lock attivo: sbloccalo in Risk Manager per inviare ordini"}

    max_pos = max(1, int(risk_cfg.get("max_concurrent_positions", 3)))
    if sym not in open_pos and len(open_pos) >= max_pos:
        return False, {"code": -11, "msg": f"Limite massimo di {max_pos} posizioni contemporanee raggiunto"}

    cooldown = max(5, int(risk_cfg.get("duplicate_cooldown_sec", 90)))
    dedup_key = f"{mode}:{sym}:{pos_side}:{otype}"
    if (time.time() - float(recent_map.get(dedup_key) or 0.0)) < cooldown:
        return False, {"code": -12, "msg": f"Protezione ordini duplicati attiva su {sym} ({pos_side})"}

    max_slip = max(0.05, float(risk_cfg.get("max_slippage_pct", 0.35)))
    if otype == "MARKET" and expected_price and expected_price > 0:
        cur_px = get_live_price(sym)
        if cur_px > 0:
            slip_pct = abs(cur_px - float(expected_price)) / float(expected_price) * 100.0
            if slip_pct > max_slip:
                return False, {"code": -13, "msg": f"Slippage {slip_pct:.2f}% oltre il massimo {max_slip:.2f}%"}

    spec = get_contract_spec(sym)
    qty_prec = int(spec.get("quantityPrecision", 3))
    price_prec = int(spec.get("pricePrecision", 4))
    min_qty = float(spec.get("minQty") or 0.0)

    clean_qty = round_step_down(float(quantity or 0.0), qty_prec)
    if min_qty > 0 and clean_qty < min_qty:
        clean_qty = round_step_down(min_qty, qty_prec)
    if clean_qty <= 0:
        return False, {"code": -3, "msg": f"Quantità non valida per {sym}"}

    lev_to_set = max(1, min(int(spec.get("maxLeverage", 125)), int(leverage or 20)))
    bingx_request(
        "POST",
        "/openApi/swap/v2/trade/leverage",
        params={"symbol": sym, "side": pos_side, "leverage": lev_to_set},
        signed=True,
    )

    order_params = {
        "symbol": sym,
        "side": bx_side,
        "positionSide": pos_side,
        "type": otype,
        "quantity": clean_qty,
    }
    if otype == "LIMIT":
        lp = float(limit_price or expected_price or get_live_price(sym))
        order_params["price"] = round(lp, price_prec)
    elif otype == "STOP":
        sp = float(stop_price or expected_price or get_live_price(sym))
        order_params["stopPrice"] = round(sp, price_prec)

    if sl and float(sl) > 0:
        order_params["stopLoss"] = json.dumps({"type": "MARK_PRICE", "stopPrice": round(float(sl), price_prec)})
    if tp and float(tp) > 0:
        order_params["takeProfit"] = json.dumps({"type": "MARK_PRICE", "stopPrice": round(float(tp), price_prec)})

    res = bingx_request("POST", "/openApi/swap/v2/trade/order", params=order_params, signed=True)
    ok = isinstance(res, dict) and res.get("code") == 0
    if ok:
        with STATE_LOCK:
            STATE["recent_orders_map"][dedup_key] = time.time()
            STATE["position_runtime"][sym] = {
                "entry_price": float(expected_price or 0.0),
                "be_done": False,
                "partial_done": False,
                "best_price": float(expected_price or 0.0),
            }
    return ok, res


def set_position_sl_tp(symbol: str, position_side: str, sl: float = 0.0, tp: float = 0.0):
    sym = symbol.upper().strip()
    if not sym.endswith("-USDT") and "-" not in sym:
        sym = f"{sym}-USDT"
    pos_side = "SHORT" if str(position_side or "").upper() in {"SHORT", "SELL"} else "LONG"
    price_prec = int(get_contract_spec(sym).get("pricePrecision", 4))

    results = []
    if sl and float(sl) > 0:
        r_sl = bingx_request(
            "POST",
            "/openApi/swap/v2/trade/order",
            params={
                "symbol": sym,
                "side": "SELL" if pos_side == "LONG" else "BUY",
                "positionSide": pos_side,
                "type": "STOP_MARKET",
                "stopPrice": round(float(sl), price_prec),
                "closePosition": "true",
            },
            signed=True,
        )
        results.append(r_sl)
    if tp and float(tp) > 0:
        r_tp = bingx_request(
            "POST",
            "/openApi/swap/v2/trade/order",
            params={
                "symbol": sym,
                "side": "SELL" if pos_side == "LONG" else "BUY",
                "positionSide": pos_side,
                "type": "TAKE_PROFIT_MARKET",
                "stopPrice": round(float(tp), price_prec),
                "closePosition": "true",
            },
            signed=True,
        )
        results.append(r_tp)
    ok = any(isinstance(r, dict) and r.get("code") == 0 for r in results) if results else False
    return ok, (results[-1] if results else {"code": -1, "msg": "Nessun valore SL/TP fornito"})


def close_bingx_position(symbol: str, side: str, quantity: float):
    sym = symbol.upper().strip()
    if not sym.endswith("-USDT") and "-" not in sym:
        sym = f"{sym}-USDT"

    spec = get_contract_spec(sym)
    clean_qty = round_step_down(float(quantity or 0.0), int(spec.get("quantityPrecision", 3)))
    if clean_qty <= 0:
        return False, {"code": -3, "msg": "Quantità di chiusura non valida"}

    s_u = str(side or "").upper()
    pos_side = "LONG" if s_u in {"LONG", "BUY"} else "SHORT"
    close_side = "SELL" if pos_side == "LONG" else "BUY"

    res = bingx_request(
        "POST",
        "/openApi/swap/v2/trade/order",
        params={
            "symbol": sym,
            "side": close_side,
            "positionSide": pos_side,
            "type": "MARKET",
            "quantity": clean_qty,
        },
        signed=True,
    )
    return (isinstance(res, dict) and res.get("code") == 0), res


def run_risk_manager(tf: str):
    with STATE_LOCK:
        open_pos = dict(STATE.get("open_positions") or {})
        risk_cfg = dict(STATE.get("risk_settings") or {})
        runtime_map = dict(STATE.get("position_runtime") or {})
        mode = STATE.get("trading_mode", "VST")

    for sym, pos in open_pos.items():
        side = pos.get("side")
        size = float(pos.get("size") or 0.0)
        entry = float(pos.get("entry_price") or 0.0)
        mark = float(pos.get("mark_price") or entry)
        if size <= 0 or entry <= 0 or mark <= 0:
            continue

        rt = dict(runtime_map.get(sym) or {"entry_price": entry, "be_done": False, "partial_done": False, "best_price": mark})
        gain_pct = ((mark - entry) / entry * 100.0) if side == "LONG" else ((entry - mark) / entry * 100.0)
        rt["best_price"] = max(float(rt.get("best_price") or mark), mark) if side == "LONG" else min(float(rt.get("best_price") or mark), mark)

        be_trig = max(0.1, float(risk_cfg.get("break_even_trigger_pct", 0.8)))
        if risk_cfg.get("break_even_enabled", True) and not rt.get("be_done") and gain_pct >= be_trig:
            rt["be_done"] = True
            set_position_sl_tp(sym, side, sl=entry, tp=0.0)
            with STATE_LOCK:
                STATE["trade_logs"].insert(0, {
                    "time": now_rome_str(),
                    "mode": mode,
                    "symbol": sym,
                    "timeframe": tf,
                    "side": f"BE_{side}",
                    "qty": size,
                    "reason": f"Break Even attivo (+{gain_pct:.2f}%) -> SL @ {entry}",
                    "response": {"code": 0, "msg": "BE_ACTIVE"},
                })
                STATE["trade_logs"] = STATE["trade_logs"][:120]

        part_pct = max(10.0, min(80.0, float(risk_cfg.get("partial_close_pct", 50.0))))
        if risk_cfg.get("partial_close_enabled", True) and not rt.get("partial_done") and gain_pct >= (be_trig * 1.5):
            part_qty = round_step_down(size * (part_pct / 100.0), get_contract_spec(sym).get("quantityPrecision", 3))
            if 0 < part_qty < size:
                ok, api_resp = close_bingx_position(sym, side, part_qty)
                if ok:
                    rt["partial_done"] = True
                    with STATE_LOCK:
                        STATE["trade_logs"].insert(0, {
                            "time": now_rome_str(),
                            "mode": mode,
                            "symbol": sym,
                            "timeframe": tf,
                            "side": f"PARTIAL_{side}",
                            "qty": part_qty,
                            "pnl": pos.get("unrealized_pnl"),
                            "reason": f"Chiusura parziale {part_pct:.0f}% (+{gain_pct:.2f}%)",
                            "response": api_resp,
                        })
                        STATE["trade_logs"] = STATE["trade_logs"][:120]

        trail_dist = max(0.1, float(risk_cfg.get("trailing_distance_pct", 0.6)))
        if risk_cfg.get("trailing_stop_enabled", True) and rt.get("be_done"):
            best_px = float(rt.get("best_price") or mark)
            retrace_pct = ((best_px - mark) / best_px * 100.0) if side == "LONG" else ((mark - best_px) / best_px * 100.0)
            if retrace_pct >= trail_dist and gain_pct > 0.05:
                ok, api_resp = close_bingx_position(sym, side, size)
                if ok:
                    with STATE_LOCK:
                        STATE["trade_logs"].insert(0, {
                            "time": now_rome_str(),
                            "mode": mode,
                            "symbol": sym,
                            "timeframe": tf,
                            "side": f"TRAIL_CLOSE_{side}",
                            "qty": size,
                            "pnl": pos.get("unrealized_pnl"),
                            "reason": f"Trailing Stop (ritracciamento {retrace_pct:.2f}%)",
                            "response": api_resp,
                        })
                        STATE["trade_logs"] = STATE["trade_logs"][:120]

        with STATE_LOCK:
            STATE["position_runtime"][sym] = rt


def monitor_worker():
    while True:
        try:
            with STATE_LOCK:
                enabled = bool(STATE["monitor_enabled"])
                tf = resolve_active_timeframe()
                auto_trade = bool(STATE["auto_trade_enabled"])
                scan_lim = max(5, min(40, int(STATE.get("scanner_limit", 20))))
                emergency = bool(STATE.get("risk_settings", {}).get("emergency_lock", False))
                mode = STATE.get("trading_mode", "VST")

            if enabled:
                sync_account_and_positions()
                run_risk_manager(tf)
                markets = fetch_bingx_markets(force=False)
                pool = [m["symbol"] for m in markets[:scan_lim]]

                new_sigs = {}
                for sym in pool:
                    an = analyze_symbol(sym, interval=tf)
                    if an:
                        new_sigs[sym] = an

                with STATE_LOCK:
                    if new_sigs:
                        STATE["signals"] = new_sigs
                    STATE["last_run"] = now_rome_str()

                _, api_key, secret_key, _ = get_active_credentials()
                if auto_trade and not emergency and api_key and secret_key and new_sigs:
                    with STATE_LOCK:
                        open_pos = dict(STATE["open_positions"])
                        max_pos = max(1, int(STATE.get("risk_settings", {}).get("max_concurrent_positions", 3)))

                    if len(open_pos) < max_pos:
                        candidates = [s for s in new_sigs.values() if s.get("action") in {"LONG", "SHORT"}]
                        candidates.sort(key=lambda x: x["ai_score"], reverse=True)
                        for cand in candidates:
                            c_sym = cand["symbol"]
                            act = cand["action"]
                            side_to_exec = "BUY" if act == "LONG" else "SELL"
                            if c_sym in open_pos:
                                continue
                            qty = float(cand["recommended"]["qty"] or 0.0)
                            lev = int(cand["recommended"]["leverage"] or 20)
                            margin_u = float(cand["recommended"]["margin_usdt"] or MIN_START_MARGIN_USDT)
                            lv = cand["levels"]
                            if qty > 0:
                                ok, api_resp = place_bingx_order(
                                    c_sym, side_to_exec, qty, lv["sl"], lv["tp2"], lev, expected_price=float(lv["entry"] or 0.0)
                                )
                                with STATE_LOCK:
                                    STATE["trade_logs"].insert(0, {
                                        "time": now_rome_str(),
                                        "mode": mode,
                                        "symbol": c_sym,
                                        "timeframe": tf,
                                        "side": side_to_exec,
                                        "qty": qty,
                                        "margin_usdt": margin_u,
                                        "leverage": lev,
                                        "sl": lv["sl"],
                                        "tp": lv["tp2"],
                                        "reason": f"AUTO-{mode} {act} [{tf}] AI:{cand['ai_score']}",
                                        "response": api_resp,
                                    })
                                    STATE["trade_logs"] = STATE["trade_logs"][:120]
                                if ok:
                                    sync_account_and_positions()
                                    break
        except Exception as exc:
            print(f"[monitor_worker error] {exc}")

        with STATE_LOCK:
            scan_sec = max(5, min(120, int(STATE.get("scan_interval_sec") or 6)))
        time.sleep(scan_sec)


@app.route("/")
def index():
    return render_template("index.html")


@app.route("/manifest.json")
def manifest():
    return send_from_directory("static", "manifest.json", mimetype="application/manifest+json")


@app.route("/sw.js")
def service_worker():
    return send_from_directory("static", "sw.js", mimetype="application/javascript")


@app.route("/api/keys", methods=["GET", "POST"])
def api_keys():
    if request.method == "GET":
        with STATE_LOCK:
            return jsonify({
                "status": "ok",
                "trading_mode": STATE["trading_mode"],
                "has_live": bool(STATE["live_api_key"] and STATE["live_secret_key"]),
                "has_vst": bool(STATE["vst_api_key"] and STATE["vst_secret_key"]),
                "masked_live_api": mask_secret(STATE["live_api_key"]),
                "masked_live_secret": mask_secret(STATE["live_secret_key"]),
                "masked_vst_api": mask_secret(STATE["vst_api_key"]),
                "masked_vst_secret": mask_secret(STATE["vst_secret_key"]),
            })

    data = request.get_json(silent=True) or {}
    with STATE_LOCK:
        if data.get("trading_mode") in {"LIVE", "VST"}:
            STATE["trading_mode"] = data["trading_mode"]
        if data.get("live_api_key"):
            STATE["live_api_key"] = str(data["live_api_key"]).strip()
        if data.get("live_secret_key"):
            STATE["live_secret_key"] = str(data["live_secret_key"]).strip()
        if data.get("vst_api_key"):
            STATE["vst_api_key"] = str(data["vst_api_key"]).strip()
        if data.get("vst_secret_key"):
            STATE["vst_secret_key"] = str(data["vst_secret_key"]).strip()
    save_persisted_keys()
    sync_account_and_positions()
    with STATE_LOCK:
        bal = dict(STATE["balance_info"])
        mode = STATE["trading_mode"]
    msg = f"Configurazione {mode} salvata e connessa!" if bal.get("api_connected") else f"Chiavi salvate ({bal.get('api_error') or 'verifica chiavi'})"
    return jsonify({"status": "ok", "msg": msg, "balance_info": bal})


@app.route("/api/markets", methods=["GET"])
def api_markets():
    force = request.args.get("force") in {"1", "true", "True"}
    return jsonify({"status": "ok", "markets": fetch_bingx_markets(force=force)})


@app.route("/api/orderbook", methods=["GET"])
def api_orderbook():
    symbol = str(request.args.get("symbol") or "BTC-USDT").strip()
    limit = max(5, min(25, int(request.args.get("limit") or 10)))
    return jsonify({"status": "ok", "data": fetch_orderbook(symbol, limit=limit)})


@app.route("/api/tick", methods=["GET"])
def api_tick():
    symbol = str(request.args.get("symbol") or "BTC-USDT").strip().upper()
    if not symbol.endswith("-USDT") and "-" not in symbol:
        symbol = f"{symbol}-USDT"
    return jsonify({"status": "ok", "symbol": symbol, "lastPrice": get_live_price(symbol), "ts": int(time.time() * 1000)})


@app.route("/api/klines", methods=["GET"])
def api_klines():
    symbol = str(request.args.get("symbol") or "BTC-USDT").strip().upper()
    if not symbol.endswith("-USDT") and "-" not in symbol:
        symbol = f"{symbol}-USDT"
    tf = resolve_active_timeframe(request.args.get("interval") or request.args.get("timeframe"))
    limit = max(30, min(150, int(request.args.get("limit") or 80)))

    candles = fetch_klines(symbol, interval=tf, limit=limit)
    live_price = get_live_price(symbol)
    if candles and live_price > 0:
        last_c = dict(candles[-1])
        last_c["close"] = live_price
        last_c["high"] = max(float(last_c["high"]), live_price)
        last_c["low"] = min(float(last_c["low"]), live_price)
        candles[-1] = last_c

    closes = [c["close"] for c in candles]
    ema9_s = compute_ema_series(closes, 9)
    ema21_s = compute_ema_series(closes, 21)

    return jsonify({
        "status": "ok",
        "symbol": symbol,
        "timeframe": tf,
        "lastPrice": live_price,
        "candles": candles,
        "ema9": ema9_s,
        "ema21": ema21_s,
    })


@app.route("/api/analyze", methods=["GET"])
def api_analyze():
    symbol = str(request.args.get("symbol") or "BTC-USDT").strip()
    tf = resolve_active_timeframe(request.args.get("interval") or request.args.get("timeframe"))
    with STATE_LOCK:
        STATE["timeframe"] = tf
    res = analyze_symbol(symbol, interval=tf)
    if not res:
        return jsonify({"status": "error", "msg": f"Impossibile analizzare {symbol}"}), 404
    with STATE_LOCK:
        STATE["signals"][res["symbol"]] = res
        if res["action"] in {"LONG", "SHORT"}:
            STATE["signal_alerts"].insert(0, {
                "time": now_rome_str(),
                "symbol": res["symbol"],
                "timeframe": tf,
                "action": res["action"],
                "ai_score": res["ai_score"],
                "price": res["price"],
                "sl": res["levels"]["sl"],
                "tp2": res["levels"]["tp2"],
            })
            STATE["signal_alerts"] = STATE["signal_alerts"][:50]
    return jsonify({"status": "ok", "data": res})


@app.route("/api/execute_order", methods=["POST"])
def api_execute_order():
    data = request.get_json(silent=True) or {}
    symbol = str(data.get("symbol") or "").strip().upper()
    side = str(data.get("side") or "BUY").strip().upper()
    tf = resolve_active_timeframe(data.get("interval") or data.get("timeframe"))
    entry = float(data.get("entry") or 0.0)
    sl = float(data.get("sl") or 0.0)
    tp = float(data.get("tp") or 0.0)
    otype = str(data.get("order_type") or "").strip().upper()
    limit_price = float(data.get("limit_price") or 0.0)
    stop_price = float(data.get("stop_price") or 0.0)

    sync_account_and_positions()
    with STATE_LOCK:
        bal_usdt = float(STATE["balance_info"].get("balance_usdt") or 0.0)
        avail_usdt = float(STATE["balance_info"].get("available_usdt") or 0.0)
        eq_usdt = float(STATE["balance_info"].get("equity_usdt") or 0.0)
        custom_lev = STATE.get("custom_leverage")
        risk_cfg = dict(STATE.get("risk_settings") or {})
        tm_cfg = dict(STATE.get("trade_manager") or {})
        mode = STATE.get("trading_mode", "VST")

    if not otype:
        otype = str(tm_cfg.get("order_type") or "MARKET").upper()

    spec = get_contract_spec(symbol)
    lev = int(data.get("leverage") or custom_lev or compute_dynamic_leverage(max(MIN_START_MARGIN_USDT, avail_usdt or bal_usdt), spec["maxLeverage"]))
    margin_usdt = compute_auto_margin(bal_usdt, avail_usdt, equity_usdt=eq_usdt, risk_pct=float(risk_cfg.get("risk_per_trade_pct", 2.0)))

    req_qty = float(data.get("quantity") or 0.0)
    if req_qty > 0 and not risk_cfg.get("auto_lot_enabled", True):
        qty = round_step_down(req_qty, spec["quantityPrecision"])
    else:
        px = limit_price if limit_price > 0 else (stop_price if stop_price > 0 else (entry if entry > 0 else get_live_price(symbol)))
        qty = compute_order_qty(margin_usdt, px, lev, spec)

    ok, api_resp = place_bingx_order(
        symbol, side, qty, sl=sl, tp=tp, leverage=lev,
        expected_price=entry, order_type=otype, limit_price=limit_price, stop_price=stop_price
    )
    with STATE_LOCK:
        STATE["trade_logs"].insert(0, {
            "time": now_rome_str(),
            "mode": mode,
            "symbol": symbol,
            "timeframe": tf,
            "side": f"{otype}_{side}",
            "qty": qty,
            "margin_usdt": margin_u if "margin_u" in locals() else margin_usdt,
            "leverage": lev,
            "sl": sl,
            "tp": tp,
            "reason": f"TRADE-MGR {otype} {mode} [{tf}]",
            "response": api_resp,
        })
        STATE["trade_logs"] = STATE["trade_logs"][:120]

    sync_account_and_positions()
    if ok:
        return jsonify({"status": "ok", "success": True, "msg": f"Ordine {mode} {otype} {side} {symbol} inviato (leva {lev}x, qty {qty})"})
    return jsonify({"status": "error", "success": False, "msg": api_resp.get("msg") if isinstance(api_resp, dict) else "Errore ordine"}), 400


@app.route("/api/move_be", methods=["POST"])
def api_move_be():
    data = request.get_json(silent=True) or {}
    symbol = str(data.get("symbol") or "BTC-USDT").strip().upper()
    if not symbol.endswith("-USDT") and "-" not in symbol:
        symbol = f"{symbol}-USDT"
    sync_account_and_positions()
    with STATE_LOCK:
        pos = STATE["open_positions"].get(symbol)
        mode = STATE.get("trading_mode", "VST")
    if not pos:
        return jsonify({"status": "error", "msg": f"Nessuna posizione aperta su {symbol}"}), 404

    entry_p = float(pos.get("entry_price") or 0.0)
    ok, api_resp = set_position_sl_tp(symbol, pos.get("side") or "LONG", sl=entry_p, tp=0.0)
    with STATE_LOCK:
        STATE["trade_logs"].insert(0, {
            "time": now_rome_str(),
            "mode": mode,
            "symbol": symbol,
            "side": "MOVE_SL_BE",
            "qty": pos.get("size"),
            "reason": f"Move SL to Break Even @ {entry_p}",
            "response": api_resp,
        })
        STATE["trade_logs"] = STATE["trade_logs"][:120]
    return jsonify({"status": "ok" if ok else "error", "msg": f"SL impostato a Break Even ({entry_p}) su {symbol}" if ok else str(api_resp.get("msg"))})


@app.route("/api/adjust_sltp", methods=["POST"])
def api_adjust_sltp():
    data = request.get_json(silent=True) or {}
    symbol = str(data.get("symbol") or "BTC-USDT").strip().upper()
    if not symbol.endswith("-USDT") and "-" not in symbol:
        symbol = f"{symbol}-USDT"
    sl = float(data.get("sl") or 0.0)
    tp = float(data.get("tp") or 0.0)
    sync_account_and_positions()
    with STATE_LOCK:
        pos = STATE["open_positions"].get(symbol)
        mode = STATE.get("trading_mode", "VST")
    if not pos:
        return jsonify({"status": "error", "msg": f"Nessuna posizione aperta su {symbol}"}), 404

    ok, api_resp = set_position_sl_tp(symbol, pos.get("side") or "LONG", sl=sl, tp=tp)
    with STATE_LOCK:
        STATE["trade_logs"].insert(0, {
            "time": now_rome_str(),
            "mode": mode,
            "symbol": symbol,
            "side": "ADJUST_SL_TP",
            "sl": sl,
            "tp": tp,
            "reason": f"Aggiornato SL={sl} / TP={tp}",
            "response": api_resp,
        })
        STATE["trade_logs"] = STATE["trade_logs"][:120]
    return jsonify({"status": "ok" if ok else "error", "msg": f"SL/TP aggiornati su {symbol}" if ok else str(api_resp.get("msg"))})


@app.route("/api/close_filtered", methods=["POST"])
def api_close_filtered():
    data = request.get_json(silent=True) or {}
    mode_filter = str(data.get("filter") or "ALL").upper()  # ALL | PROFIT | LOSS | STOP
    sync_account_and_positions()
    with STATE_LOCK:
        open_pos = dict(STATE.get("open_positions") or {})
        mode = STATE.get("trading_mode", "VST")

    selected = []
    for sym, p in open_pos.items():
        pnl = float(p.get("unrealized_pnl") or 0.0)
        if mode_filter == "ALL":
            selected.append((sym, p))
        elif mode_filter == "PROFIT" and pnl > 0:
            selected.append((sym, p))
        elif mode_filter == "LOSS" and pnl < 0:
            selected.append((sym, p))
        elif mode_filter == "STOP" and pnl <= 0:
            selected.append((sym, p))

    closed_cnt = 0
    for sym, p in selected:
        ok, api_resp = close_bingx_position(sym, p.get("side") or "LONG", float(p.get("size") or 0.0))
        if ok:
            closed_cnt += 1
        with STATE_LOCK:
            STATE["trade_logs"].insert(0, {
                "time": now_rome_str(),
                "mode": mode,
                "symbol": sym,
                "side": f"CLOSE_{mode_filter}_{p.get('side')}",
                "qty": p.get("size"),
                "pnl": p.get("unrealized_pnl"),
                "reason": f"Close Trades ({mode_filter})",
                "response": api_resp,
            })
            STATE["trade_logs"] = STATE["trade_logs"][:120]

    sync_account_and_positions()
    return jsonify({"status": "ok", "msg": f"Close Trades ({mode_filter}): chiuse {closed_cnt} posizioni."})


@app.route("/api/close_orders", methods=["POST"])
def api_close_orders():
    data = request.get_json(silent=True) or {}
    symbol = str(data.get("symbol") or "").strip().upper()
    params = {"symbol": symbol} if symbol else {}
    res = bingx_request("DELETE", "/openApi/swap/v2/trade/allOpenOrders", params=params, signed=True)
    ok = isinstance(res, dict) and res.get("code") == 0
    sync_account_and_positions()
    return jsonify({"status": "ok" if ok else "error", "msg": "Ordini pendenti cancellati." if ok else str((res or {}).get("msg") or "Errore cancellazione ordini")})


@app.route("/api/close_position", methods=["POST"])
def api_close_position():
    data = request.get_json(silent=True) or {}
    symbol = str(data.get("symbol") or "").strip().upper()
    side = str(data.get("side") or "LONG").strip().upper()
    qty = float(data.get("quantity") or 0.0)
    tf = resolve_active_timeframe()

    with STATE_LOCK:
        pos_obj = STATE["open_positions"].get(symbol) or {}
        pnl = pos_obj.get("unrealized_pnl")
        mode = STATE.get("trading_mode", "VST")

    ok, api_resp = close_bingx_position(symbol, side, qty)
    with STATE_LOCK:
        STATE["trade_logs"].insert(0, {
            "time": now_rome_str(),
            "mode": mode,
            "symbol": symbol,
            "timeframe": tf,
            "side": f"CLOSE_{side}",
            "qty": qty,
            "pnl": pnl,
            "reason": "CHIUSURA MANUALE",
            "response": api_resp,
        })
        STATE["trade_logs"] = STATE["trade_logs"][:120]

    sync_account_and_positions()
    if ok:
        return jsonify({"status": "ok", "success": True, "msg": f"Posizione {symbol} chiusa"})
    return jsonify({"status": "error", "success": False, "msg": api_resp.get("msg") if isinstance(api_resp, dict) else "Errore chiusura"}), 400


@app.route("/api/close_all_positions", methods=["POST"])
def api_close_all_positions():
    sync_account_and_positions()
    with STATE_LOCK:
        open_pos = dict(STATE.get("open_positions") or {})
        tf = resolve_active_timeframe()
        mode = STATE.get("trading_mode", "VST")

    if not open_pos:
        return jsonify({"status": "ok", "msg": "Nessuna posizione aperta da chiudere"})

    closed, errors = [], []
    for sym, p in open_pos.items():
        ok, resp = close_bingx_position(sym, p.get("side") or "LONG", float(p.get("size") or 0.0))
        with STATE_LOCK:
            STATE["trade_logs"].insert(0, {
                "time": now_rome_str(),
                "mode": mode,
                "symbol": sym,
                "timeframe": tf,
                "side": f"EMERGENCY_{p.get('side')}",
                "qty": p.get("size"),
                "pnl": p.get("unrealized_pnl"),
                "reason": "CHIUSURA EMERGENZA TOTALE",
                "response": resp,
            })
            STATE["trade_logs"] = STATE["trade_logs"][:120]
        if ok:
            closed.append(sym)
        else:
            errors.append(sym)

    sync_account_and_positions()
    return jsonify({"status": "ok", "msg": f"Chiuse {len(closed)} posizioni in emergenza." + (f" Errori su: {', '.join(errors)}" if errors else "")})


@app.route("/api/status", methods=["GET", "POST"])
def api_status():
    if request.method == "POST":
        data = request.get_json(silent=True) or {}
        with STATE_LOCK:
            if data.get("trading_mode") in {"LIVE", "VST"}:
                STATE["trading_mode"] = data["trading_mode"]
                save_persisted_keys()
            if "monitor_enabled" in data:
                STATE["monitor_enabled"] = bool(data["monitor_enabled"])
            if "auto_trade_enabled" in data:
                STATE["auto_trade_enabled"] = bool(data["auto_trade_enabled"])
            if "timeframe" in data:
                STATE["timeframe"] = resolve_active_timeframe(data["timeframe"])
            if "scanner_limit" in data:
                STATE["scanner_limit"] = max(5, min(40, int(data["scanner_limit"] or 20)))
            if "custom_leverage" in data:
                val = data.get("custom_leverage")
                STATE["custom_leverage"] = None if (val is None or val == "") else max(1, min(125, int(float(val))))
            if isinstance(data.get("trade_manager"), dict):
                tm = dict(STATE.get("trade_manager") or {})
                for k, v in data["trade_manager"].items():
                    if k in tm:
                        tm[k] = v
                STATE["trade_manager"] = tm
            if isinstance(data.get("risk_settings"), dict):
                rc = dict(STATE.get("risk_settings") or {})
                for k, v in data["risk_settings"].items():
                    if k in rc:
                        rc[k] = v
                STATE["risk_settings"] = rc
            if data.get("reset_daily"):
                STATE["daily_reset_ts_ms"] = int(time.time() * 1000)
                STATE["balance_info"]["daily_pnl_usdt"] = 0.0
                STATE["balance_info"]["daily_pnl_pct"] = 0.0
            if data.get("reset_monthly"):
                STATE["monthly_reset_ts_ms"] = int(time.time() * 1000)
                STATE["balance_info"]["monthly_pnl_usdt"] = 0.0
                STATE["balance_info"]["monthly_pnl_pct"] = 0.0

    sync_account_and_positions()
    with STATE_LOCK:
        cur_tf = resolve_active_timeframe()
        mode = STATE["trading_mode"]
        return jsonify({
            "status": "ok",
            "trading_mode": mode,
            "monitor_enabled": STATE["monitor_enabled"],
            "auto_trade_enabled": STATE["auto_trade_enabled"],
            "timeframe": cur_tf,
            "htf": HIGHER_TIMEFRAME_MAP.get(cur_tf, "1h"),
            "scanner_limit": STATE["scanner_limit"],
            "custom_leverage": STATE["custom_leverage"],
            "last_run": STATE["last_run"],
            "uptime_sec": int(time.time() - SERVER_START_TS),
            "trade_manager": dict(STATE["trade_manager"]),
            "risk_settings": dict(STATE["risk_settings"]),
            "balance_info": dict(STATE["balance_info"]),
            "signals": dict(STATE["signals"]),
            "open_positions": dict(STATE["open_positions"]),
            "open_orders": list(STATE["open_orders"]),
            "trade_logs": list(STATE["trade_logs"]),
            "signal_alerts": list(STATE["signal_alerts"]),
        })


threading.Thread(target=monitor_worker, daemon=True).start()

if __name__ == "__main__":
    load_persisted_keys()
    app.run(host="0.0.0.0", port=5000, debug=False)
