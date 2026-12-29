"""
Combined 4 Index - Upstox dashboard (Flask).
Sample mode (token vagar) + Live mode (Upstox API). Private-use analysis tool, order execution nathi.
"""
import os, json, hmac, time, secrets, threading, uuid
from urllib.parse import quote
from concurrent.futures import ThreadPoolExecutor
import numpy as np
import pandas as pd
import requests
import websocket
from MarketDataFeedV3_pb2 import FeedResponse
from flask import Flask, request, jsonify, session, send_from_directory, Response

app = Flask(__name__, static_folder="static", static_url_path="/static")
app.secret_key = os.environ.get("SECRET_KEY") or secrets.token_hex(32)
app.config.update(SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_SAMESITE="Lax",
                  SESSION_COOKIE_SECURE=bool(os.environ.get("RENDER")))

APP_PASSWORD = os.environ.get("APP_PASSWORD", "")
SETTINGS_PATH = os.environ.get("SETTINGS_PATH", "settings.json")
API = "https://api.upstox.com"
STATE = {"token": os.environ.get("UPSTOX_ACCESS_TOKEN", "").strip(), "cache": {}, "fails": {}, "live_prices": {}, "live": {"connected": False, "price": None, "change_pct": None, "ts": None, "error": "Starting stream", "received": [], "tick_count": 0}}
STREAM_LOCK = threading.Lock()
STREAM_STOP = None
STREAM_SOCKET = None
LOCK = threading.Lock()

DEFAULT_CFG = {
    "base": 25000, "lookback_days": 30, "tol": 0.0015, "cluster": 0.0015,
    "indices": [
        {"name": "Nifty Capital Markets", "key": "", "ref": 6254.00},
        {"name": "Nifty Total Market", "key": "", "ref": 13590.10},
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
    if len(inds) not in (2, 3, 4, 5, 6, 7, 8): raise ValueError("2, 3, 4, 5 athva 8 instruments joiye")
    cfg["indices"] = [{"name": str(i["name"])[:40], "key": str(i.get("key", "")).strip()[:80],
                       "ref": float(i["ref"])} for i in inds]
    if any(i["ref"] <= 0 for i in cfg["indices"]): raise ValueError("ref positive hovo joiye")
    m = d.get("manual", cfg["manual"])
    cfg["manual"] = {"support": [float(x) for x in m.get("support", [])][:10],
                     "resistance": [float(x) for x in m.get("resistance", [])][:10]}
    return cfg

# ---------------------------------------------------------------- auth
def authed(): return True

def need_auth(fn):
    def wrap(*a, **k):
        if not authed(): return jsonify(ok=False, error="Login jaruri chhe", code="auth"), 401
        return fn(*a, **k)
    wrap.__name__ = fn.__name__
    return wrap

def live_allowed(): return True  # dashboard login disabled; live endpoints are public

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

def fetch_1m(key, days):
    k = quote(key, safe="")
    today = pd.Timestamp.now(tz="Asia/Kolkata").normalize().tz_localize(None)
    to, frm = today.strftime("%Y-%m-%d"), (today - pd.DateOffset(months=1)).strftime("%Y-%m-%d")
    rows, errs = [], []
    r = _get(f"{API}/v3/historical-candle/{k}/minutes/1/{to}/{frm}")
    if r.ok: rows += r.json().get("data", {}).get("candles", [])
    else: errs.append(f"hist {r.status_code}")
    r = _get(f"{API}/v3/historical-candle/intraday/{k}/minutes/1")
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
        return list(ex.map(lambda i: fetch_1m(i["key"], cfg["lookback_days"]), cfg["indices"]))

# ---------------------------------------------------------------- Upstox V3 real-time stream
def _extract_ltpc(feed):
    try:
        if feed.HasField('ltpc'): return feed.ltpc
        if feed.HasField('fullFeed'):
            ff = feed.fullFeed
            if ff.HasField('indexFF') and ff.indexFF.HasField('ltpc'): return ff.indexFF.ltpc
            if ff.HasField('marketFF') and ff.marketFF.HasField('ltpc'): return ff.marketFF.ltpc
    except Exception: pass
    return None

def _stream_worker(stop_event):
    global STREAM_SOCKET
    while not stop_event.is_set():
        token = STATE['token']; cfg = load_cfg()
        keys = [x['key'] for x in cfg['indices'] if x.get('key')]
        if not token or len(keys) != len(cfg['indices']) or len(keys) not in (2, 3, 4, 5, 7, 8):
            STATE['live'].update({'connected': False, 'error': 'Token or instrument keys missing'})
            stop_event.wait(3); continue
        try:
            auth = requests.get(f'{API}/v3/feed/market-data-feed/authorize',
                headers={'Accept': 'application/json', 'Authorization': f'Bearer {token}'},
                timeout=15)
            if auth.status_code == 401: raise TokenError('Upstox access token expired or revoked (HTTP 401)')
            if auth.status_code != 200:
                raise DataError(f'Upstox WebSocket authorization failed: HTTP {auth.status_code} - {auth.text[:180]}')
            try:
                auth_data = auth.json()
                ws_url = auth_data.get('data', {}).get('authorized_redirect_uri')
            except Exception:
                ws_url = None
            if not ws_url or not ws_url.startswith('wss://'):
                raise DataError('Upstox authorization response did not contain a valid authorized_redirect_uri')
            ws = websocket.create_connection(ws_url, timeout=10, enable_multithread=True,
                                             suppress_origin=True)
            STREAM_SOCKET = ws
            sub = {'guid': uuid.uuid4().hex, 'method': 'sub', 'data': {'mode': 'ltpc', 'instrumentKeys': keys}}
            ws.send(json.dumps(sub).encode('utf-8'), opcode=websocket.ABNF.OPCODE_BINARY)
            STATE['live'].update({'connected': True, 'error': '', 'ts': time.time()})
            while not stop_event.is_set():
                try:
                    raw = ws.recv()
                    if not raw: continue
                    packet = FeedResponse(); packet.ParseFromString(raw if isinstance(raw, bytes) else raw.encode())
                    if packet.type == 2: continue
                    for key, feed in packet.feeds.items():
                        ltpc = _extract_ltpc(feed)
                        if ltpc and ltpc.ltp > 0:
                            STATE['live_prices'][key] = float(ltpc.ltp)
                            STATE['live']['tick_count'] = STATE['live'].get('tick_count', 0) + 1
                            STATE['live']['received'] = list(STATE['live_prices'].keys())
                            STATE['live']['ts'] = time.time()
                    current = load_cfg()
                    if all(x['key'] in STATE['live_prices'] for x in current['indices']):
                        combined = sum(STATE['live_prices'][x['key']] / x['ref'] * current['base'] / len(current['indices']) for x in current['indices'])
                        STATE['live'].update({'connected': True, 'price': round(combined, 2), 'change_pct': round((combined / current['base'] - 1) * 100, 2), 'ts': time.time(), 'error': '', 'received': list(STATE['live_prices'].keys())})
                except websocket.WebSocketTimeoutException: continue
            try: ws.close()
            except Exception: pass
        except TokenError as e:
            STATE['live'].update({'connected': False, 'error': str(e)}); stop_event.wait(30)
        except Exception as e:
            STATE['live'].update({'connected': False, 'error': f'WebSocket reconnecting: {str(e)[:120]}'}); stop_event.wait(5)
        finally:
            try:
                if STREAM_SOCKET: STREAM_SOCKET.close()
            except Exception: pass
            STREAM_SOCKET = None

def restart_market_stream():
    global STREAM_STOP
    with STREAM_LOCK:
        if STREAM_STOP: STREAM_STOP.set()
        try:
            if STREAM_SOCKET: STREAM_SOCKET.close()
        except Exception: pass
        STREAM_STOP = threading.Event()
        threading.Thread(target=_stream_worker, args=(STREAM_STOP,), daemon=True, name='upstox-market-stream').start()

def start_market_stream_if_ready():
    if STATE['token'] and all(x.get('key') for x in load_cfg()['indices']):
        restart_market_stream()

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

def build(frames, cfg, mode, timeframe=25):
    c5 = combine(frames, cfg)
    if len(c5) < 30: raise DataError("Pooru data nathi (30 thi ochha candle)")
    c25, c4 = resample(c5, timeframe), resample(c5, 240)
    last = float(c5["close"].iloc[-1])
    days = c5.index.normalize().unique()
    prev = float(c5[c5.index.normalize() == days[-2]]["close"].iloc[-1]) if len(days) > 1 else None
    sup, res = sr_levels(c4, last, cfg)
    man = cfg["manual"]
    cs = [{"t": int(t.timestamp()), "o": round(r.open, 2), "h": round(r.high, 2), "l": round(r.low, 2), "c": round(r.close, 2)}
          for t, r in c25.iterrows()]
    return {"ok": True, "mode": mode, "candles": cs, "last": round(last, 2), "prev_close": round(prev, 2) if prev else None,
            "change_pct": round((last / prev - 1) * 100, 2) if prev else None,
            "levels": {"support": sup, "resistance": res, "manual_support": man["support"], "manual_resistance": man["resistance"]},
            "last_bar": cs[-1]["t"], "updated": pd.Timestamp.now(tz="Asia/Kolkata").strftime("%H:%M:%S"),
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
def set_token():
    if not live_allowed(): return jsonify(ok=False, error="Live mode mate server par APP_PASSWORD set karo."), 403
    t = str((request.get_json(silent=True) or {}).get("token", "")).strip()
    if len(t) < 20: return jsonify(ok=False, error="Token khotu lage chhe"), 400
    STATE["token"] = t; STATE["cache"].clear(); restart_market_stream()
    return jsonify(ok=True)

@app.delete("/api/token")
def clear_token():
    STATE["token"] = os.environ.get("UPSTOX_ACCESS_TOKEN", "").strip(); STATE["cache"].clear(); restart_market_stream()
    return jsonify(ok=True, token_connected=bool(STATE["token"]))

@app.route("/api/settings", methods=["GET", "POST"])
def settings():
    if request.method == "POST":
        if not live_allowed(): return jsonify(ok=False, error="APP_PASSWORD set karo."), 403
        try: cfg = clean_cfg(request.get_json(silent=True) or {})
        except Exception as e: return jsonify(ok=False, error=f"Settings khotu: {e}"), 400
        save_cfg(cfg); STATE["cache"].clear(); restart_market_stream()
    return jsonify(ok=True, settings=load_cfg())

@app.get("/api/search")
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



# ---------------------------------------------------------------- Independent 6-minute support/resistance and pullback comparison
@app.post("/api/comparison/support-resistance")
def compare_support_resistance():
    if not STATE["token"]:
        return jsonify(ok=False, error="Upstox token connect કરો."), 401
    payload = request.get_json(silent=True) or {}
    raw_profiles = payload.get("profiles")
    raw_levels = payload.get("levels") or {}
    if not isinstance(raw_profiles, list) or len(raw_profiles) != 2:
        return jsonify(ok=False, error="Chart A અને Chart B profiles જરૂરી છે."), 400
    kinds = [
        ("support", "Support"),
        ("resistance", "Resistance"),
        ("pullback_support", "Pullback Support"),
        ("pullback_resistance", "Pullback Resistance"),
    ]
    try:
        clean_profiles = [clean_cfg(x) for x in raw_profiles]
        results = []
        with ThreadPoolExecutor(max_workers=2) as pool:
            futures = [pool.submit(live_frames, c) for c in clean_profiles]
            for idx, (cfg, future) in enumerate(zip(clean_profiles, futures)):
                one_minute = combine(future.result(), cfg)
                candles = resample(one_minute, 6)
                data = []
                for t, r in candles.iterrows():
                    data.append({"t": int(pd.Timestamp(t).timestamp()), "o": float(r.open),
                                 "h": float(r.high), "l": float(r.low), "c": float(r.close)})
                prefix = "A" if idx == 0 else "B"
                metrics = []
                for key, label in kinds:
                    field = "cmp" + prefix + {"support":"S","resistance":"R",
                                             "pullback_support":"PS","pullback_resistance":"PR"}[key]
                    raw = str(raw_levels.get(field, "") or "")
                    levels = []
                    for part in raw.split(","):
                        try:
                            v = float(part.strip())
                            if v > 0 and np.isfinite(v): levels.append(v)
                        except ValueError: pass
                    touches = success = 0
                    for j, candle in enumerate(data):
                        if j == 0: continue
                        for level in levels:
                            tol = level * 0.0015
                            touched = candle["l"] <= level + tol and candle["h"] >= level - tol
                            if not touched: continue
                            if key == "pullback_support" and data[j-1]["c"] <= level: continue
                            if key == "pullback_resistance" and data[j-1]["c"] >= level: continue
                            touches += 1
                            if key in ("support", "pullback_support"):
                                success += int(candle["c"] > level)
                            else:
                                success += int(candle["c"] < level)
                    failed = touches - success
                    metrics.append({"key":key, "label":label, "touches":touches,
                                    "success":success, "failed":failed,
                                    "rate":round(success * 100 / touches, 1) if touches else 0})
                results.append({"chart":"Combined Chart "+prefix,"metrics":metrics,
                                "candles":len(data)})
        totals = []
        for r in results:
            valid = [m for m in r["metrics"] if m["touches"]]
            total_touch = sum(m["touches"] for m in valid)
            total_success = sum(m["success"] for m in valid)
            totals.append((r["chart"], round(total_success*100/total_touch,1) if total_touch else None))
        if all(x[1] is None for x in totals):
            comparison = "દાખલ કરેલી lines પર 6-minute candle touch મળ્યા નથી."
        elif totals[0][1] is None: comparison = "Chart B પર measurable touches મળ્યા; Chart A માટે વધુ line/candle data જોઈએ."
        elif totals[1][1] is None: comparison = "Chart A પર measurable touches મળ્યા; Chart B માટે વધુ line/candle data જોઈએ."
        elif totals[0][1] > totals[1][1]: comparison = "Chart Aની aggregate reaction success rate વધારે છે ("+str(totals[0][1])+"% vs "+str(totals[1][1])+"%)."
        elif totals[1][1] > totals[0][1]: comparison = "Chart Bની aggregate reaction success rate વધારે છે ("+str(totals[1][1])+"% vs "+str(totals[0][1])+"%)."
        else: comparison = "બંને ચાર્ટની aggregate reaction success rate સમાન છે ("+str(totals[0][1])+"%)."
        return jsonify(ok=True, results=results, comparison=comparison,
                       candle_count=min(x["candles"] for x in results),
                       updated=pd.Timestamp.now(tz="Asia/Kolkata").strftime("%H:%M:%S"))
    except (TokenError, DataError, ValueError) as e:
        return jsonify(ok=False, error=str(e)), 400
    except Exception as e:
        return jsonify(ok=False, error="Comparison error: "+str(e)[:180]), 500


# ---------------------------------------------------------------- Two-profile 25-minute manual-level strategy analysis
AGENT_CACHE = {"key": None, "at": 0, "value": None}

@app.post("/api/agent/analyse")
def agent_analyse():
    if not STATE["token"]:
        return jsonify(ok=False, error="AI Agent માટે Upstox token જોડો."), 401
    payload = request.get_json(silent=True) or {}
    profiles = payload.get("profiles")
    lines_by_profile = payload.get("lines")
    if not isinstance(profiles, list) or len(profiles) != 2:
        return jsonify(ok=False, error="બંને Combined Chart profiles મોકલો."), 400
    if not isinstance(lines_by_profile, list) or len(lines_by_profile) != 2:
        return jsonify(ok=False, error="બંને ચાર્ટની Entry અને Blue lines મોકલો."), 400
    try:
        clean_profiles = [clean_cfg(x) for x in profiles]
        cache_key = json.dumps({"profiles": clean_profiles, "lines": lines_by_profile}, sort_keys=True)
        if AGENT_CACHE["key"] == cache_key and time.time() - AGENT_CACHE["at"] < 8:
            return jsonify(AGENT_CACHE["value"])
        from agent_engine import analyse_chart, combine_two_chart_signals
        results = []
        with ThreadPoolExecutor(max_workers=2) as pool:
            futures = [pool.submit(live_frames, cfg) for cfg in clean_profiles]
            for i, (cfg, future) in enumerate(zip(clean_profiles, futures)):
                one_minute = combine(future.result(), cfg)
                candles_df = resample(one_minute, 25)
                candles = [{"t": int(pd.Timestamp(t).timestamp()), "o": float(x.open),
                            "h": float(x.high), "l": float(x.low), "c": float(x.close)}
                           for t, x in candles_df.iterrows()]
                raw_lines = lines_by_profile[i] if isinstance(lines_by_profile[i], list) else []
                valid_lines = []
                for line in raw_lines:
                    if line.get("type") in ("ENTRY", "RISK"):
                        price = float(line.get("price", 0))
                        if price > 0: valid_lines.append({"type": line["type"], "price": price})
                results.append(analyse_chart("Combined Chart " + ("A" if i == 0 else "B"), candles, valid_lines))
        decision = combine_two_chart_signals(results)
        response = {"ok": True, "decision": decision, "updated": pd.Timestamp.now(tz="Asia/Kolkata").strftime("%H:%M:%S"),
                    "timeframe": "25M"}
        AGENT_CACHE.update({"key": cache_key, "at": time.time(), "value": response})
        return jsonify(response)
    except (TokenError, DataError, ValueError) as e:
        return jsonify(ok=False, error=str(e)), 400
    except Exception as e:
        return jsonify(ok=False, error=f"AI Agent analysis error: {str(e)[:180]}"), 500


# ---------------------------------------------------------------- Options paper-trading market data (read-only; no order placement)
PAPER_UNDERLYINGS = {
    "BANKNIFTY": {"name": "BANKNIFTY", "key": "NSE_INDEX|Nifty Bank"},
    "NIFTY": {"name": "NIFTY 50", "key": "NSE_INDEX|Nifty 50"},
    "SENSEX": {"name": "SENSEX", "key": "BSE_INDEX|SENSEX"},
}

@app.get("/api/paper/expiries")
def paper_expiries():
    if not STATE["token"]: return jsonify(ok=False, error="Pehla Upstox token connect karo."), 400
    symbol = request.args.get("symbol", "SENSEX").upper()
    underlying = PAPER_UNDERLYINGS.get(symbol)
    if not underlying: return jsonify(ok=False, error="Invalid option index."), 400
    try:
        r = _get(f"{API}/v2/option/contract", {"instrument_key": underlying["key"]})
        if not r.ok: return jsonify(ok=False, error=f"Upstox option contracts HTTP {r.status_code}: {r.text[:160]}"), r.status_code
        rows = r.json().get("data", [])
        today = pd.Timestamp.now(tz="Asia/Kolkata").strftime("%Y-%m-%d")
        rows = [x for x in rows if x.get("expiry") and x.get("expiry") >= today and x.get("instrument_type") in ("CE", "PE")]
        expiries = sorted(set(x["expiry"] for x in rows))
        lot = next((int(x.get("lot_size") or 0) for x in rows if x.get("lot_size")), 0)
        if not expiries: return jsonify(ok=False, error=f"Upstoxમાં હાલ {underlying['name']}ના active option contracts મળ્યા નથી."), 404
        return jsonify(ok=True, symbol=symbol, underlying_key=underlying["key"], expiries=expiries, lot_size=lot)
    except TokenError as e: return jsonify(ok=False, error=str(e)), 401
    except requests.RequestException: return jsonify(ok=False, error="Upstox સાથે connection થયું નથી."), 502

@app.get("/api/paper/chain")
def paper_chain():
    if not STATE["token"]: return jsonify(ok=False, error="Pehla Upstox token connect karo."), 400
    symbol = request.args.get("symbol", "SENSEX").upper()
    underlying = PAPER_UNDERLYINGS.get(symbol)
    expiry = request.args.get("expiry", "").strip()
    if not underlying: return jsonify(ok=False, error="Invalid option index."), 400
    if not expiry: return jsonify(ok=False, error="Expiry પસંદ કરો."), 400
    try:
        r = _get(f"{API}/v2/option/chain", {"instrument_key": underlying["key"], "expiry_date": expiry})
        if not r.ok: return jsonify(ok=False, error=f"Upstox option chain HTTP {r.status_code}: {r.text[:160]}"), r.status_code
        rows = r.json().get("data", [])
        out = []
        for x in rows:
            def side(v):
                v = v or {}; md = v.get("market_data") or {}
                return {"key": v.get("instrument_key"), "ltp": md.get("ltp"), "bid": md.get("bid_price"), "ask": md.get("ask_price")}
            out.append({"strike": x.get("strike_price"), "spot": x.get("underlying_spot_price"),
                        "ce": side(x.get("call_options")), "pe": side(x.get("put_options"))})
        return jsonify(ok=True, symbol=symbol, expiry=expiry, rows=out, updated=pd.Timestamp.now(tz="Asia/Kolkata").strftime("%H:%M:%S"))
    except TokenError as e: return jsonify(ok=False, error=str(e)), 401
    except requests.RequestException: return jsonify(ok=False, error="Upstox સાથે connection થયું નથી."), 502

@app.get("/api/stream")
def stream_events():
    def events():
        last = None
        while True:
            payload = json.dumps(STATE["live"])
            if payload != last:
                yield "data: " + payload + "\n\n"
                last = payload
            time.sleep(0.5)
    return Response(events(), mimetype="text/event-stream", headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})

@app.get("/api/daily-history")
def daily_history():
    if not STATE["token"]:
        return jsonify(ok=False, error="Pehla Upstox token connect karo."), 401
    cfg = load_cfg()
    if len(cfg["indices"]) not in (2, 3, 4, 5) or any(not x.get("key") for x in cfg["indices"]):
        return jsonify(ok=False, error="Badha index na instrument keys set karo."), 400
    today = pd.Timestamp.now(tz="Asia/Kolkata").normalize()
    to_date = today.strftime("%Y-%m-%d")
    from_date = (today - pd.DateOffset(days=370)).strftime("%Y-%m-%d")
    try:
        def fetch_daily(item):
            key = quote(item["key"], safe="")
            r = _get(f"{API}/v3/historical-candle/{key}/days/1/{to_date}/{from_date}")
            if not r.ok:
                raise DataError(f"{item['name']}: Upstox HTTP {r.status_code} {r.text[:120]}")
            rows = r.json().get("data", {}).get("candles", [])
            df = _parse(rows)
            if df.empty:
                raise DataError(f"{item['name']}: daily history not returned")
            return df / item["ref"] * cfg["base"]
        with ThreadPoolExecutor(max_workers=len(cfg["indices"])) as ex:
            frames = list(ex.map(fetch_daily, cfg["indices"]))
        common = frames[0].index
        for frame in frames[1:]:
            common = common.intersection(frame.index)
        if common.empty:
            raise DataError("Indices ma common daily dates nathi.")
        combined = sum((frame.loc[common] / len(frames) for frame in frames))
        candles = [{"t": int(pd.Timestamp(t, tz="Asia/Kolkata").timestamp()),
                    "o": round(float(row.open), 2), "h": round(float(row.high), 2),
                    "l": round(float(row.low), 2), "c": round(float(row.close), 2)}
                   for t, row in combined.iterrows()]
        return jsonify(ok=True, mode="HISTORICAL DAILY", candles=candles,
                       base=cfg["base"], count=len(candles), from_date=from_date,
                       to_date=to_date, timeframe="1D")
    except TokenError as e:
        return jsonify(ok=False, error=str(e)), 401
    except (DataError, requests.RequestException) as e:
        return jsonify(ok=False, error=str(e)), 502

@app.get("/api/data")
def data():
    mode = "live"
    cfg = load_cfg()
    if not live_allowed():
        return jsonify(ok=False, error="Live mode mate server par APP_PASSWORD set karo.", code="config")
    timeframe = request.args.get("timeframe", "25")
    if timeframe not in {"5", "6", "15", "25", "60", "120", "240"}: timeframe = "25"
    timeframe = int(timeframe)
    ck = (mode, timeframe, STATE["token"][-6:])
    hit = STATE["cache"].get(ck)
    if hit and time.time() - hit[0] < 25: return jsonify(hit[1])
    try:
        frames = live_frames(cfg)
        out = build(frames, cfg, mode, timeframe)
    except TokenError as e: return jsonify(ok=False, error=str(e), code="token")
    except DataError as e: return jsonify(ok=False, error=str(e), code="data")
    except requests.RequestException: return jsonify(ok=False, error="Upstox sathe connection thayu nathi", code="net")
    STATE["cache"][ck] = (time.time(), out)
    return jsonify(out)

start_market_stream_if_ready()

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 5000)), debug=False)
