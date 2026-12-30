"""User-defined 25-minute support/resistance paper-trading signals."""
from typing import Any


def analyse_chart(name: str, candles: list[dict[str, Any]], lines: list[dict[str, Any]]) -> dict[str, Any]:
    if len(candles) < 4:
        return {"chart": name, "status": "WAITING_DATA", "signal": "NO_TRADE", "message": "25-minute candles પૂરતા નથી."}
    black = [float(x["price"]) for x in lines if x.get("type") in ("ENTRY", "BLACK", "SUPPORT_RESISTANCE")]
    green = [float(x["price"]) for x in lines if x.get("type") in ("TARGET", "GREEN")]
    if not green:
        return {"chart": name, "status": "LEVELS_REQUIRED", "signal": "NO_TRADE", "message": "લીલી Target line જરૂરી છે."}
    import pandas as pd
    now = pd.Timestamp.now(tz="Asia/Kolkata").tz_localize(None)
    market_open = pd.Timestamp("09:24").time()
    market_close = pd.Timestamp("15:30").time()
    if now.weekday() >= 5 or now.time() < market_open or now.time() >= market_close:
        return {"chart": name, "status": "MARKET_CLOSED", "signal": "NO_TRADE",
                "message": "નવી Entry માત્ર trading day પર 09:24 થી 15:30 વચ્ચે જ માન્ય છે."}
    today = now.date()
    todays = [x for x in candles
              if pd.Timestamp.fromtimestamp(int(x["t"]), tz="Asia/Kolkata").date() == today]
    if not todays:
        return {"chart": name, "status": "NO_TODAY_CANDLE", "signal": "NO_TRADE",
                "message": "આજે બનેલી 25-minute candle ઉપલબ્ધ નથી; નવી Entry નહીં."}
    current = todays[-1]
    current_start = pd.Timestamp.fromtimestamp(int(current["t"]), tz="Asia/Kolkata").tz_localize(None)
    if now < current_start or now >= current_start + pd.Timedelta(minutes=25):
        return {"chart": name, "status": "WAITING_CANDLE", "signal": "NO_TRADE",
                "current_price": float(current["c"]), "message": "ચાલુ 25-minute candleની રાહમાં."}
    previous = [x for x in candles if int(x["t"]) < int(current["t"])]
    if not previous:
        return {"chart": name, "status": "WAITING_PREVIOUS", "signal": "NO_TRADE",
                "current_price": float(current["c"]), "message": "Previous 25-minute candle ઉપલબ્ધ નથી."}
    prior = previous[-1]
    current_price = float(current["c"])
    green_touch = [x for x in green if float(current["l"]) <= x <= float(current["h"])]
    if green_touch:
        return {"chart": name, "status": "GREEN_TARGET_TOUCHED", "signal": "NO_TRADE",
                "current_price": current_price, "green_line_hit": True,
                "green_line": green_touch[0], "message": "લીલી Target line touch થઈ."}
    touched = [level for level in black if float(prior["l"]) <= level <= float(prior["h"])]
    if touched:
        level = touched[0]
        price = current_price
        if float(current["h"]) > float(prior["h"]) and float(prior["c"]) >= level:
            sl = price - 100.0
            targets = [x for x in green if x > price]
            target = min(targets) if targets else None
            if target is not None:
                return {"chart": name, "status": "SIGNAL", "signal": "BUY",
                        "setup": "Black Support touch · current 25-minute candle breaks previous candle High",
                        "price": price, "entry_line": level, "stop_loss": sl,
                        "take_profit": target, "bar_time": current["t"], "current_price": price}
        if float(current["l"]) < float(prior["l"]) and float(prior["c"]) <= level:
            sl = price + 100.0
            targets = [x for x in green if x < price]
            target = max(targets) if targets else None
            if target is not None:
                return {"chart": name, "status": "SIGNAL", "signal": "SELL",
                        "setup": "Black Resistance touch · current 25-minute candle breaks previous candle Low",
                        "price": price, "entry_line": level, "stop_loss": sl,
                        "take_profit": target, "bar_time": current["t"], "current_price": price}
    return {"chart": name, "status": "MONITORING", "signal": "NO_TRADE", "current_price": float(closed[-1]["c"]), "message": "Support/Resistance reaction અને breakની રાહમાં."}
