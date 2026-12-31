"""Combined-chart black-line touch plus previous-candle breakout paper signal rules."""
from typing import Any
import pandas as pd


def analyse_chart(name: str, candles: list[dict[str, Any]], lines: list[dict[str, Any]]) -> dict[str, Any]:
    if len(candles) < 2:
        return {"chart": name, "status": "WAITING_DATA", "signal": "NO_TRADE", "message": "બે 15-minute candles જરૂરી છે."}
    black = [float(x["price"]) for x in lines if x.get("type") in ("ENTRY", "BLACK", "SUPPORT_RESISTANCE")]
    green = [float(x["price"]) for x in lines if x.get("type") in ("TARGET", "GREEN")]
    if not black or not green:
        return {"chart": name, "status": "LEVELS_REQUIRED", "signal": "NO_TRADE", "message": "Black Line અને Green Target Line બંને ઉમેરો."}
    now = pd.Timestamp.now(tz="Asia/Kolkata")
    if now.weekday() >= 5 or now.time() < pd.Timestamp("09:15").time() or now.time() >= pd.Timestamp("15:30").time():
        return {"chart": name, "status": "MARKET_CLOSED", "signal": "NO_TRADE", "message": "Entry trading day પર 09:15 થી 15:30 વચ્ચે જ."}
    today = now.date()
    todays = [x for x in candles if pd.Timestamp.fromtimestamp(int(x["t"]), tz="Asia/Kolkata").date() == today]
    if len(todays) < 2:
        return {"chart": name, "status": "WAITING_DATA", "signal": "NO_TRADE", "message": "આજની બે 15-minute candles ઉપલબ્ધ નથી."}
    current, previous = todays[-1], todays[-2]
    current_start = pd.Timestamp.fromtimestamp(int(current["t"]), tz="Asia/Kolkata")
    if now >= current_start + pd.Timedelta(minutes=15):
        return {"chart": name, "status": "WAITING_CANDLE", "signal": "NO_TRADE", "message": "ચાલુ 15-minute candle ઉપલબ્ધ નથી."}
    hi, lo = float(current["h"]), float(current["l"])
    prev_hi, prev_lo = float(previous["h"]), float(previous["l"])
    price = float(current["c"])
    green_hit = [x for x in green if lo <= x <= hi]
    if green_hit:
        return {"chart": name, "status": "GREEN_TARGET_TOUCHED", "signal": "NO_TRADE",
                "current_price": price, "green_line_hit": True, "green_line": green_hit[0],
                "message": "આ Combined Chartની Green Line touch થઈ; બધા ખુલ્લા Paper Trades Exit કરો."}
    for level in black:
        # High/Low-only: previous candle stayed above the Black Line; current candle touches it and breaks previous HIGH => CE.
        if float(previous["l"]) > level and lo <= level and hi > prev_hi:
            return {"chart": name, "status": "SIGNAL", "signal": "BUY",
                    "setup": "Black Line ઉપરથી નીચે touch + running candle previous candle HIGH breakout · BUY ATM CE",
                    "price": level, "entry_line": level, "stop_loss": level - 100.0,
                    "take_profit": next((x for x in sorted(green) if x > level), None),
                    "bar_time": current["t"], "current_price": price}
        # High/Low-only: previous candle stayed below the Black Line; current candle touches it and breaks previous LOW => PE.
        if float(previous["h"]) < level and hi >= level and lo < prev_lo:
            return {"chart": name, "status": "SIGNAL", "signal": "SELL",
                    "setup": "Black Line નીચેથી ઉપર touch + running candle previous candle LOW breakdown · BUY ATM PE",
                    "price": level, "entry_line": level, "stop_loss": level + 100.0,
                    "take_profit": next((x for x in sorted(green, reverse=True) if x < level), None),
                    "bar_time": current["t"], "current_price": price}
    return {"chart": name, "status": "MONITORING", "signal": "NO_TRADE",
            "current_price": price, "message": "Black Line touch અને previous candle breakout confirmationની રાહમાં."}
