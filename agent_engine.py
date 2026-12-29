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
    closed = [x for x in candles if pd.Timestamp.fromtimestamp(int(x["t"]), tz="Asia/Kolkata").tz_localize(None) + pd.Timedelta(minutes=25) <= now]
    if len(closed) < 4:
        return {"chart": name, "status": "WAITING_CLOSE", "signal": "NO_TRADE", "message": "પૂર્ણ 25-minute candlesની રાહમાં."}
    latest = closed[-1]
    green_touch = [x for x in green if float(latest["l"]) <= x <= float(latest["h"])]
    if green_touch:
        return {"chart": name, "status": "GREEN_TARGET_TOUCHED", "signal": "NO_TRADE",
                "current_price": float(latest["c"]), "green_line_hit": True,
                "green_line": green_touch[0], "message": "લીલી Target line touch થઈ."}
    market_date = now.date()
    market_open = pd.Timestamp("09:24").time()
    market_close = pd.Timestamp("15:30").time()
    if now.weekday() >= 5 or now.time() < market_open or now.time() >= market_close:
        return {"chart": name, "status": "MARKET_CLOSED", "signal": "NO_TRADE",
                "current_price": float(latest["c"]),
                "message": "નવી Entry માત્ર trading day પર 09:24 થી 15:30 વચ્ચે જ માન્ય છે."}
    latest_time = pd.Timestamp.fromtimestamp(int(latest["t"]), tz="Asia/Kolkata").tz_localize(None)
    if latest_time.date() != market_date:
        return {"chart": name, "status": "NO_TODAY_CANDLE", "signal": "NO_TRADE",
                "current_price": float(latest["c"]),
                "message": "આજે બનેલી 25-minute candle ઉપલબ્ધ નથી; નવી Entry નહીં."}
    reaction = closed[-2]
    trigger = closed[-1]
    touched = [level for level in black if float(reaction["l"]) <= level <= float(reaction["h"])]
    if touched:
        level = touched[0]
        price = float(trigger["c"])
        if float(trigger["h"]) > float(reaction["h"]) and float(reaction["c"]) >= level:
            sl = price - 100.0
            targets = [x for x in green if x > price]
            target = min(targets) if targets else None
            if target is not None:
                return {"chart": name, "status": "SIGNAL", "signal": "BUY",
                        "setup": "Black Support touch · next 25-minute candle breaks previous candle High",
                        "price": price, "entry_line": level, "stop_loss": sl,
                        "take_profit": target, "bar_time": trigger["t"], "current_price": price}
        if float(trigger["l"]) < float(reaction["l"]) and float(reaction["c"]) <= level:
            sl = price + 100.0
            targets = [x for x in green if x < price]
            target = max(targets) if targets else None
            if target is not None:
                return {"chart": name, "status": "SIGNAL", "signal": "SELL",
                        "setup": "Black Resistance touch · next 25-minute candle breaks previous candle Low",
                        "price": price, "entry_line": level, "stop_loss": sl,
                        "take_profit": target, "bar_time": trigger["t"], "current_price": price}
        return {"chart": name, "status": "MONITORING", "signal": "NO_TRADE", "current_price": float(closed[-1]["c"]), "message": "Support/Resistance reaction અને breakની રાહમાં."}
