"""
Combined 4 Index - Upstox dashboard (Flask).
Sample mode (token vagar) + Live mode (Upstox API). Private-use analysis tool, order execution nathi.
"""
import os, json, hmac, time, secrets, threading
from urllib.parse import quote
from concurrent.futures import ThreadPoolExecutor
import numpy as np
import pandas as pd
import requests
from flask import Flask, request, jsonify, session, send_from_directory

app = Flask(__name__, static_folder="static", static_url_path="/static")
app.secret_key = os.environ.get("SECRET_KEY") or secrets.token_hex(32)
app.config.update(SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_SAMESITE="Lax",
                  SESSION_COOKIE_SECURE=bool(os.environ.get("RENDER")))

APP_PASSWORD = os.environ.get("APP_PASSWORD", "")
SETTINGS_PATH = os.environ.get("SETTINGS_PATH", "settings.json")
API = "https://api.upstox.com"
STATE = {"token": "", "cache": {}, "fails": {}}
LOCK = threading.Lock()

DEFAULT_CFG = {
    "base": 25000, "lookback_days": 10, "tol": 0.0015, "cluster": 0.0015,
    "indices": [
        {"name": "Nifty Capital Markets", "key": "", "ref": 6254.00},
        {"name": "Nifty Total Market", "key": "", "ref": 13590.10},
        {"name": "SNSX60", "key": "", "ref": 34883.78},
        {"name": "SS6535", "key": "", "ref": 35755.59},
    ],
    "manual": {"support": [], "resistance": []},
}

class TokenError(Exception): pass
class DataError(Exception): pass

# ---------------------------------------------------------------- settings
def load_cfg():
    cfg = json.loads(json.dumps(DEFAULT_CFG))
    try:
        with open(SETTINGS_PATH) as f:
            saved = json.load(f)
        cfg.update({k: v for k, v in saved.items() if k in cfg})
    except Exception:
        pass
    return cfg

def save_cfg(cfg):
    try:
        with open(SETTINGS_PATH, "w") as f:
            json.dump(cfg, f)
    except Exception:
        pass  # Render free disk ephemeral hoy chhe

def clean_cfg(d):
    cfg = load_cfg()
    cfg["base"] = float(d.get("base", cfg["base"]))
    inds = d.get("indices", cfg["indices"])
    if len(inds) != 4: raise ValueError("4 index joiye")
    cfg["indices"] = [{"name": str(i["name"])[:40], "key": str(i.get("key", "")).strip()[:80],
                       "ref": float(i["ref"])} for i in inds]
    if any(i["ref"] <= 0 for i in cfg["indices"]): raise ValueError("ref positive hovo joiye")
    m = d.get("manual", cfg["manual"])
    cfg["manual"] = {"support": [float(x) for x in m.get("support", [])][:10],
                     "resistance": [float(x) for x in m.get("resistance", [])][:10]}
    return cfg

# ---------------------------------------------------------------- auth
def authed(): return (not APP_PASSWORD) or session.get("ok") is True

def need_auth(fn):
    def wrap(*a, **k):
        if not authed(): return jsonify(ok=False, error="Login jaruri chhe", code="auth"), 401
        return fn(*a, **k)
    wrap.__name__ = fn.__name__
    return wrap

def live_allowed(): return bool(APP_PASSWORD)  # password vagar token/live band

# ---------------------------------------------------------------- upstox
def _hdr(): return {"Accept": "application/json", "Authorization": f"Bearer {STATE['token']}"}

def _parse(rows):
    if not rows: return pd.DataFrame(columns=["open", "high", "low", "close"])
    df = pd.DataFrame([r[:5] for r in rows], columns=["t", "open", "high", "low", "close"])
    df["t"] = pd.to_datetime(df["t"], utc=True).dt.tz_convert("Asia/Kolkata").dt.tz_localize(None)
    return df.drop_duplicates("t").set_index("t").sort_index().astype(float)

def _get(url, params=None):
    r = requests.get(url, headers=_hdr(), params=params, timeout=20)
    if r.status_code == 401: raise TokenError("Token expire/khotu chhe. Navo token jodo.")
    return r

def fetch_5m(key, days):
    k = quote(key, safe="")
    today = pd.Timestamp.now(tz="Asia/Kolkata").normalize().tz_localize(None)
    to, frm = today.strftime("%Y-%m-%d"), (today - pd.Timedelta(days=days + 4)).strftime("%Y-%m-%d")
    rows, errs = [], []
    r = _get(f"{API}/v3/historical-candle/{k}/minutes/5/{to}/{frm}")
    if r.ok: rows += r.json().get("data", {}).get("candles", [])
    else: errs.append(f"hist {r.status_code}")
    r = _get(f"{API}/v3/historical-candle/intraday/{k}/minutes/5")
    if r.ok: rows += r.json().get("data", {}).get("candles", [])
    else:  # fallback: v2 1-minute -> 5-minute
        r2 = _get(f"{API}/v2/historical-candle/intraday/{k}/1minute")
        if r2.ok:
            d1 = _parse(r2.json().get("data", {}).get("candles", []))
            if len(d1):
                d5 = d1.resample("5min", origin="start_day").agg(
                    {"open": "first", "high": "max", "low": "min", "close": "last"}).dropna()
                rows += [[t.strftime("%Y-%m-%dT%H:%M:%S+05:30"), *v] for t, v in zip(d5.index, d5.values)]
        else: errs.append(f"intraday {r.status_code}/{r2.status_code}")
    df = _parse(rows)
    if df.empty: raise DataError(f"Data nathi malyo ({key}): {', '.join(errs)}")
    return df

def live_frames(cfg):
    if not STATE["token"]: raise TokenError("Pehla Upstox token jodo.")
    missing = [i["name"] for i in cfg["indices"] if not i["key"] or "FILL_ME" in i["key"]]
    if missing: raise DataError("Instrument key khuute chhe: " + ", ".join(missing))
    with ThreadPoolExecutor(4) as ex:
        return list(ex.map(lambda i: fetch_5m(i["key"], cfg["lookback_days"]), cfg["indices"]))

# ---------------------------------------------------------------- sample
def sample_frames(cfg):
    rng = np.random.default_rng(7)
    days = pd.bdate_range(end=pd.Timestamp.now(tz="Asia/Kolkata").normalize().tz_localize(None),
                          periods=cfg["lookback_days"])
    idx = pd.DatetimeIndex([d + pd.Timedelta(minutes=555 + 5 * i) for d in days for i in range(75)])
    n = len(idx)
    common = rng.normal(0, 0.0007, n)
    out = []
    for ind, beta in zip(cfg["indices"], (1.5, 1.0, 0.9, 0.9)):
        ret = common * beta + rng.normal(0, 0.0003, n)
        path = np.cumsum(ret); path -= path[-1]
        close = ind["ref"] * np.exp(path)
        open_ = np.r_[close[0], close[:-1]]
        spread = np.abs(rng.normal(0, 0.0004, n))
        out.append(pd.DataFrame({"open": open_, "high": np.maximum(open_, close) * (1 + spread),
                                 "low": np.minimum(open_, close) * (1 - spread), "close": close}, index=idx))
    return out

# ---------------------------------------------------------------- maths
def combine(frames, cfg):
    common = frames[0].index
    for f in frames[1:]: common = common.intersection(f.index)
    if len(common) == 0: raise DataError("Chare index ma sarkhi time wala candle nathi")
    n = len(frames)
    tot = 0
    for f, ind in zip(frames, cfg["indices"]):
        tot = tot + f.loc[common] / ind["ref"] * cfg["base"] / n
    t = tot.index
    mins = t.hour * 60 + t.minute
    return tot[(mins >= 555) & (mins < 930)]

def resample(df, minutes):
    d = df.copy()
    m = d.index.hour * 60 + d.index.minute - 555
    d["bs"] = d.index.normalize() + pd.to_timedelta(555 + (m // minutes) * minutes, unit="m")
    g = d.groupby("bs").agg(open=("open", "first"), high=("high", "max"), low=("low", "min"), close=("close", "last"))
    return g

def cluster(vals, tol):
    out = []
    for v in sorted(vals):
        if out and abs(v - out[-1][-1]) / out[-1][-1] <= tol: out[-1].append(v)
        else: out.append([v])
    return [round(float(np.mean(g)), 2) for g in out]

def sr_levels(c4, price, cfg):
    h, l = c4["high"].values, c4["low"].values
    ph = [h[i] for i in range(1, len(h) - 1) if h[i] >= h[i - 1] and h[i] >= h[i + 1]]
    pl = [l[i] for i in range(1, len(l) - 1) if l[i] <= l[i - 1] and l[i] <= l[i + 1]]
    allv = cluster(ph + pl + [h.max(), l.min()], cfg["cluster"])
    sup = sorted([x for x in allv if x < price], reverse=True)[:3]
    res = sorted([x for x in allv if x > price])[:3]
    return sup, res

def make_signals(c25, sup, res, tol):
    out, lv = [], [(x, "S") for x in sup] + [(x, "R") for x in res]
    cl, op, hi, lo = c25["close"].values, c25["open"].values, c25["high"].values, c25["low"].values
    for i in range(1, len(c25)):
        for L, kind in lv:
            sig = None
            if cl[i - 1] < L <= cl[i]: sig = ("BUY", "Breakout")
            elif cl[i - 1] > L >= cl[i]: sig = ("SELL", "Breakdown")
            elif kind == "S" and abs(lo[i] - L) / L <= tol and cl[i] > op[i] and cl[i] > L: sig = ("BUY", "Support bounce")
            elif kind == "R" and abs(hi[i] - L) / L <= tol and cl[i] < op[i] and cl[i] < L: sig = ("SELL", "Resistance rejection")
            if sig:
                out.append({"t": int(c25.index[i].timestamp()), "side": sig[0], "type": sig[1],
                            "level": L, "price": round(float(cl[i]), 2)})
    seen, uniq, lastbar = set(), [], {}
    pos = {int(t.timestamp()): i for i, t in enumerate(c25.index)}
    for s in out:  # ek candle par ek signal, ane same level/side par 6 candle cooldown
        k, i = (s["level"], s["side"]), pos[s["t"]]
        if s["t"] in seen or (k in lastbar and i - lastbar[k] < 6): continue
        seen.add(s["t"]); lastbar[k] = i; uniq.append(s)
    return uniq

def build(frames, cfg, mode, timeframe=25):
    c5 = combine(frames, cfg)
    if len(c5) < 30: raise DataError("Pooru data nathi (30 thi ochha candle)")
    c25, c4 = resample(c5, timeframe), resample(c5, 240)
    last = float(c5["close"].iloc[-1])
    days = c5.index.normalize().unique()
    prev = float(c5[c5.index.normalize() == days[-2]]["close"].iloc[-1]) if len(days) > 1 else None
    sup, res = sr_levels(c4, last, cfg)
    man = cfg["manual"]
    sigs = make_signals(c25, sorted(set(sup + man["support"])), sorted(set(res + man["resistance"])), cfg["tol"])
    cs = [{"t": int(t.timestamp()), "o": round(r.open, 2), "h": round(r.high, 2), "l": round(r.low, 2), "c": round(r.close, 2)}
          for t, r in c25.iterrows()]
    return {"ok": True, "mode": mode, "candles": cs, "last": round(last, 2), "prev_close": round(prev, 2) if prev else None,
            "change_pct": round((last / prev - 1) * 100, 2) if prev else None,
            "levels": {"support": sup, "resistance": res, "manual_support": man["support"], "manual_resistance": man["resistance"]},
            "signals": sigs[-30:], "last_bar": cs[-1]["t"], "updated": pd.Timestamp.now(tz="Asia/Kolkata").strftime("%H:%M:%S"),
            "base": cfg["base"], "timeframe": timeframe}

# ---------------------------------------------------------------- routes
@app.get("/")
def home(): return send_from_directory("static", "index.html")

@app.get("/sw.js")
def sw():
    r = send_from_directory("static", "sw.js"); r.headers["Service-Worker-Allowed"] = "/"; return r

@app.get("/api/status")
def status():
    return jsonify(auth_required=bool(APP_PASSWORD), authed=authed(), live_allowed=live_allowed(),
                   token_connected=bool(STATE["token"]))

@app.post("/api/login")
def login():
    ip = request.headers.get("X-Forwarded-For", request.remote_addr or "?").split(",")[0].strip()
    n, until = STATE["fails"].get(ip, (0, 0))
    if until > time.time(): return jsonify(ok=False, error="Ghana prayatno. 5 minute pachhi try karo."), 429
    pw = (request.get_json(silent=True) or {}).get("password", "")
    if APP_PASSWORD and hmac.compare_digest(str(pw), APP_PASSWORD):
        session["ok"] = True; STATE["fails"].pop(ip, None); return jsonify(ok=True)
    n += 1
    STATE["fails"][ip] = (n, time.time() + 300 if n >= 5 else 0)
    return jsonify(ok=False, error="Khotu password"), 401

@app.post("/api/logout")
def logout(): session.clear(); return jsonify(ok=True)

@app.post("/api/token")
@need_auth
def set_token():
    if not live_allowed(): return jsonify(ok=False, error="Live mode mate server par APP_PASSWORD set karo."), 403
    t = str((request.get_json(silent=True) or {}).get("token", "")).strip()
    if len(t) < 20: return jsonify(ok=False, error="Token khotu lage chhe"), 400
    STATE["token"] = t; STATE["cache"].clear()
    return jsonify(ok=True)

@app.delete("/api/token")
@need_auth
def clear_token(): STATE["token"] = ""; STATE["cache"].clear(); return jsonify(ok=True)

@app.route("/api/settings", methods=["GET", "POST"])
@need_auth
def settings():
    if request.method == "POST":
        if not live_allowed(): return jsonify(ok=False, error="APP_PASSWORD set karo."), 403
        try: cfg = clean_cfg(request.get_json(silent=True) or {})
        except Exception as e: return jsonify(ok=False, error=f"Settings khotu: {e}"), 400
        save_cfg(cfg); STATE["cache"].clear()
    return jsonify(ok=True, settings=load_cfg())

@app.get("/api/search")
@need_auth
def search():
    if not live_allowed() or not STATE["token"]: return jsonify(ok=False, error="Pehla token jodo."), 400
    q, res = request.args.get("q", "").strip(), []
    try:
        for ex in ("NSE", "BSE"):
            r = _get(f"{API}/v2/instruments/search", {"query": q, "exchanges": ex, "segments": "INDEX", "records": 10})
            if r.ok:
                res += [{"key": i.get("instrument_key"), "symbol": i.get("trading_symbol"), "name": i.get("name")}
                        for i in r.json().get("data", [])]
    except TokenError as e: return jsonify(ok=False, error=str(e), code="token")
    return jsonify(ok=True, results=res)

@app.get("/api/data")
@need_auth
def data():
    mode = "live" if request.args.get("mode") == "live" else "sample"
    cfg = load_cfg()
    if mode == "live" and not live_allowed():
        return jsonify(ok=False, error="Live mode mate server par APP_PASSWORD set karo.", code="config")
    timeframe = request.args.get("timeframe", "25")\n    if timeframe not in {"5", "15", "25", "60", "120", "240"}: timeframe = "25"\n    timeframe = int(timeframe)\n    ck = (mode, timeframe, STATE["token"][-6:])
    hit = STATE["cache"].get(ck)
    if hit and time.time() - hit[0] < 25: return jsonify(hit[1])
    try:
        frames = live_frames(cfg) if mode == "live" else sample_frames(cfg)
        out = build(frames, cfg, mode, timeframe)
    except TokenError as e: return jsonify(ok=False, error=str(e), code="token")
    except DataError as e: return jsonify(ok=False, error=str(e), code="data")
    except requests.RequestException: return jsonify(ok=False, error="Upstox sathe connection thayu nathi", code="net")
    STATE["cache"][ck] = (time.time(), out)
    return jsonify(out)

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 5000)), debug=False)
