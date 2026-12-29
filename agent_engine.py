"""User-defined 25-minute support/resistance paper-trading signals."""
from typing import Any


def _pivot_levels(candles: list[dict[str, Any]], before: int):
    lows, highs = [], []
    for i in range(1, min(before, len(candles) - 1)):
        a, b, c = candles[i - 1], candles[i], candles[i + 1]
        if float(b["l"]) < float(a["l"]) and float(b["l"]) < float(c["l"]):
            lows.append((i, float(b["l"])))
        if float(b["h"]) > float(a["h"]) and float(b["h"]) > float(c["h"]):
            highs.append((i, float(b["h"])))
    return lows[-1][1] if lows else None, highs[-1][1] if highs else None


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
    if not black:
        return {"chart": name, "status": "LEVELS_REQUIRED", "signal": "NO_TRADE",
                "current_price": float(latest["c"]), "message": "કાળી Support/Resistance line જરૂરી છે."}
    if now.time() < pd.Timestamp("09:24").time():
        return {"chart": name, "status": "WAITING_TIME", "signal": "NO_TRADE",
                "current_price": float(latest["c"]), "message": "09:24 પછી જ trade signal માન્ય રહેશે."}
    for j in range(len(closed) - 1, max(0, len(closed) - 3), -1):
        reaction, trigger = closed[j - 1], closed[j]
        price = float(trigger["c"])
        for level in black:
            if float(reaction["l"]) <= level and float(reaction["c"]) > level and float(trigger["h"]) > float(reaction["h"]):
                sl, _ = _pivot_levels(closed, j)
                targets = [x for x in green if x > price]
                target = min(targets) if targets else None
                if sl is not None and sl < price and target is not None:
                    return {"chart": name, "status": "SIGNAL", "signal": "BUY", "setup": "Support reaction પછી reaction candle High break", "price": price, "entry_line": level, "stop_loss": sl, "take_profit": target, "bar_time": trigger["t"], "current_price": price}
            if float(reaction["h"]) >= level and float(reaction["c"]) < level and float(trigger["l"]) < float(reaction["l"]):
                _, sl = _pivot_levels(closed, j)
                targets = [x for x in green if x < price]
                target = max(targets) if targets else None
                if sl is not None and sl > price and target is not None:
                    return {"chart": name, "status": "SIGNAL", "signal": "SELL", "setup": "Resistance reaction પછી reaction candle Low break", "price": price, "entry_line": level, "stop_loss": sl, "take_profit": target, "bar_time": trigger["t"], "current_price": price}
    return {"chart": name, "status": "MONITORING", "signal": "NO_TRADE", "current_price": float(closed[-1]["c"]), "message": "Support/Resistance reaction અને breakની રાહમાં."}
