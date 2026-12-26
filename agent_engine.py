"""Deterministic 6-minute signal engine for the two Combined Chart profiles.

This module only analyses candles and returns signals. It never places orders.
"""
from __future__ import annotations

from typing import Any
import pandas as pd


def _pivot_levels(candles: list[dict[str, Any]], left: int = 2, right: int = 2):
    highs, lows = [], []
    for i in range(left, len(candles) - right):
        h = float(candles[i]["h"])
        l = float(candles[i]["l"])
        if all(h >= float(candles[j]["h"]) for j in range(i-left, i+right+1) if j != i):
            highs.append({"index": i, "price": h, "time": candles[i]["t"]})
        if all(l <= float(candles[j]["l"]) for j in range(i-left, i+right+1) if j != i):
            lows.append({"index": i, "price": l, "time": candles[i]["t"]})
    return highs, lows


def _nearest_below(levels, price):
    xs = [x for x in levels if x["price"] < price]
    return max(xs, key=lambda x: x["price"]) if xs else None


def _nearest_above(levels, price):
    xs = [x for x in levels if x["price"] > price]
    return min(xs, key=lambda x: x["price"]) if xs else None


def analyse_chart(name: str, candles: list[dict[str, Any]]) -> dict[str, Any]:
    if len(candles) < 12:
        return {"chart": name, "status": "INSUFFICIENT_DATA", "message": "6-minute candles are not enough yet."}
    highs, lows = _pivot_levels(candles)
    if len(highs) < 2 or len(lows) < 2:
        return {"chart": name, "status": "INSUFFICIENT_SWINGS", "message": "Need more confirmed swing highs and lows."}

    last = candles[-1]
    prev = candles[-2]
    price = float(last["c"])
    recent_highs, recent_lows = highs[-3:], lows[-3:]
    hh = recent_highs[-1]["price"] > recent_highs[-2]["price"]
    hl = recent_lows[-1]["price"] > recent_lows[-2]["price"]
    lh = recent_highs[-1]["price"] < recent_highs[-2]["price"]
    ll = recent_lows[-1]["price"] < recent_lows[-2]["price"]
    trend = "UPTREND" if hh and hl else "DOWNTREND" if lh and ll else "SIDEWAYS"

    support = _nearest_below(lows, price)
    resistance = _nearest_above(highs, price)
    next_high = _nearest_above(highs, price)
    next_low = _nearest_below(lows, price)
    latest_low = lows[-1]
    latest_high = highs[-1]

    # Use the last fully formed candle only. Swing pivots are confirmed after 2 bars.
    bullish = float(last["c"]) > float(last["o"]) and float(last["c"]) > float(prev["c"])
    bearish = float(last["c"]) < float(last["o"]) and float(last["c"]) < float(prev["c"])
    near_support = support and abs(float(last["l"]) - support["price"]) / support["price"] <= 0.002
    near_resistance = resistance and abs(float(last["h"]) - resistance["price"]) / resistance["price"] <= 0.002
    breakout = float(last["c"]) > latest_high["price"]
    breakdown = float(last["c"]) < latest_low["price"]

    signal, setup, sl, target = "NO_TRADE", "No confirmed setup", None, None
    if trend == "UPTREND" and breakout:
        signal, setup, sl, target = "BUY", "Pullback breakout", support["price"] if support else latest_low["price"], next_high["price"] if next_high else None
    elif trend == "DOWNTREND" and breakdown:
        signal, setup, sl, target = "SELL", "Pullback breakdown", resistance["price"] if resistance else latest_high["price"], next_low["price"] if next_low else None
    elif trend == "UPTREND" and near_support and bullish:
        signal, setup, sl, target = "BUY", "Pullback support", support["price"], next_high["price"]
    elif trend == "DOWNTREND" and near_resistance and bearish:
        signal, setup, sl, target = "SELL", "Pullback resistance", resistance["price"], next_low["price"]

    return {
        "chart": name, "status": "OK", "trend": trend, "signal": signal, "setup": setup,
        "price": round(price, 2),
        "support": round(support["price"], 2) if support else None,
        "resistance": round(resistance["price"], 2) if resistance else None,
        "stop_loss": round(sl, 2) if sl is not None else None,
        "take_profit": round(target, 2) if target is not None else None,
        "last_candle_time": last["t"],
    }


def combine_two_chart_signals(results: list[dict[str, Any]]) -> dict[str, Any]:
    valid = [x for x in results if x.get("status") == "OK"]
    directions = {x.get("signal") for x in valid if x.get("signal") in ("BUY", "SELL")}
    if directions == {"BUY", "SELL"}:
        return {"decision": "NO_TRADE", "reason": "Opposite signals on the two Combined Charts.", "charts": results}
    if len(directions) == 1:
        direction = next(iter(directions))
        source = next(x for x in valid if x.get("signal") == direction)
        return {"decision": direction, "reason": "A clear signal is available on at least one Combined Chart.",
                "entry_chart": source["chart"], "stop_loss": source.get("stop_loss"),
                "take_profit": source.get("take_profit"), "charts": results}
    return {"decision": "NO_TRADE", "reason": "No confirmed entry signal.", "charts": results}
