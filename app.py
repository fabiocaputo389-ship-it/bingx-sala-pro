import os
from datetime import datetime, timezone
import requests
from flask import Flask, jsonify, render_template, request

app = Flask(__name__)
BASE = os.getenv("BINGX_BASE_URL", "https://open-api.bingx.com")
INTERVALS = {"1m","5m","15m","30m","1h","4h","1d"}

def get_data(path, params):
    r=requests.get(BASE+path,params=params,timeout=12)
    r.raise_for_status()
    j=r.json()
    if j.get("code") not in (0,"0",None): raise RuntimeError(j.get("msg","BingX API error"))
    return j.get("data")

def ema(v,p):
    if len(v)<p:return None
    k=2/(p+1); x=sum(v[:p])/p
    for n in v[p:]: x=n*k+x*(1-k)
    return x

def rsi(v,p=14):
    d=[v[i]-v[i-1] for i in range(1,len(v))]
    if len(d)<p:return None
    g=[max(x,0) for x in d]; l=[max(-x,0) for x in d]
    ag=sum(g[:p])/p; al=sum(l[:p])/p
    for i in range(p,len(d)):
        ag=(ag*(p-1)+g[i])/p; al=(al*(p-1)+l[i])/p
    return 100 if al==0 else 100-100/(1+ag/al)

@app.get("/")
def home(): return render_template("index.html")

@app.get("/api/market")
def market():
    symbol=request.args.get("symbol","BTC-USDT").upper().strip()
    interval=request.args.get("interval","15m")
    if not symbol.endswith("-USDT") or interval not in INTERVALS:
        return jsonify(error="Simbolo o timeframe non valido"),400
    try:
        raw=get_data("/openApi/swap/v3/quote/klines",{"symbol":symbol,"interval":interval,"limit":120})
        cs=[{"time":int(float(x.get("time",0))),"open":float(x["open"]),"high":float(x["high"]),
             "low":float(x["low"]),"close":float(x["close"]),"volume":float(x.get("volume",0))} for x in raw]
        if len(cs)<30: raise RuntimeError("Candele insufficienti")
        closes=[x["close"] for x in cs]; e9=ema(closes,9); e21=ema(closes,21); rv=rsi(closes)
        trs=[]
        for i in range(1,len(cs)):
            c,p=cs[i],cs[i-1]
            trs.append(max(c["high"]-c["low"],abs(c["high"]-p["close"]),abs(c["low"]-p["close"])))
        atr=sum(trs[-14:])/min(14,len(trs)); px=closes[-1]; direction="WAIT"
        if e9>e21 and 50<=rv<=68: direction="LONG"
        elif e9<e21 and 32<=rv<=50: direction="SHORT"
        stop=px-1.5*atr if direction=="LONG" else px+1.5*atr if direction=="SHORT" else None
        target=px+3*atr if direction=="LONG" else px-3*atr if direction=="SHORT" else None
        return jsonify(symbol=symbol,interval=interval,candles=cs,analysis={
            "price":px,"ema9":e9,"ema21":e21,"rsi":rv,"atr":atr,"direction":direction,
            "stop":stop,"target":target,"reason":"Conferme EMA/RSI presenti" if direction!="WAIT" else "Conferme insufficienti: attendere",
            "updated":datetime.now(timezone.utc).isoformat()})
    except Exception as e:
        app.logger.exception("BingX data error")
        return jsonify(error=str(e)),502

@app.get("/api/health")
def health(): return jsonify(status="ok",mode="public-data-only")

if __name__=="__main__":
    app.run(host="0.0.0.0",port=int(os.getenv("PORT","5000")),debug=False)
