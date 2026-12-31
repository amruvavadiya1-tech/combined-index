"""Combined-chart black-line touch plus current-price breakout paper signal rules."""
from typing import Any
import pandas as pd


def analyse_chart(name: str, candles: list[dict[str, Any]], lines: list[dict[str, Any]], live_price: float | None = None, previous_live_price: float | None = None) -> dict[str, Any]:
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

    # Entry confirmation must use the latest fresh Upstox WebSocket LTP.
    # Never fall back to the 1-minute candle close: that would delay entry.
    if live_price is None or live_price <= 0:
        return {"chart": name, "status": "LIVE_DATA_WAITING", "signal": "NO_TRADE",
                "message": "Upstox WebSocket live LTPની રાહમાં; live price વગર Entry નહીં."}
    hi, lo = float(current["h"]), float(current["l"])
    prev_hi, prev_lo = float(previous["h"]), float(previous["l"])
    current_price = float(live_price)

    green_hit = [
        x for x in green
        if lo <= x <= hi or (
            previous_live_price is not None and
            min(previous_live_price, current_price) <= x <= max(previous_live_price, current_price)
        )
    ]
    if green_hit:
        return {"chart": name, "status": "GREEN_TARGET_TOUCHED", "signal": "NO_TRADE",
                "current_price": current_price, "green_line_hit": True, "green_line": green_hit[0],
                "message": "આ Combined Chartની Green Line touch થઈ; બધા ખુલ્લા Paper Trades Exit કરો."}

    for level in black:
        # BUY ATM CE: price approaches from above, touches the Black Line,
        # then current price trades above the previous completed candle's HIGH.
        if float(previous["l"]) > level and lo <= level and current_price > prev_hi:
            return {"chart": name, "status": "SIGNAL", "signal": "BUY",
                    "setup": "Black Line ઉપરથી નીચે touch + current price previous completed 15-minute candle HIGH breakout · BUY ATM CE",
                    "price": level, "entry_line": level, "stop_loss": level - 100.0,
                    "take_profit": next((x for x in sorted(green) if x > level), None),
                    "bar_time": current["t"], "current_price": current_price}

        # BUY ATM PE: price approaches from below, touches the Black Line,
        # then current price trades below the previous completed candle's LOW.
        if float(previous["h"]) < level and hi >= level and current_price < prev_lo:
            return {"chart": name, "status": "SIGNAL", "signal": "SELL",
                    "setup": "Black Line નીચેથી ઉપર touch + current price previous completed 15-minute candle LOW breakdown · BUY ATM PE",
                    "price": level, "entry_line": level, "stop_loss": level + 100.0,
                    "take_profit": next((x for x in sorted(green, reverse=True) if x < level), None),
                    "bar_time": current["t"], "current_price": current_price}

    return {"chart": name, "status": "MONITORING", "signal": "NO_TRADE",
            "current_price": current_price,
            "message": "Black Line touch અને previous completed 15-minute candle HIGH/LOWની current-price breakout confirmationની રાહમાં."}
