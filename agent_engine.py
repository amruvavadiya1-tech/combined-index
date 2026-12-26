"""25-minute manual-horizontal-level strategy engine. Signals only; no order execution."""
from __future__ import annotations
from typing import Any


def _line_levels(lines: list[dict[str, Any]]):
    entry = next((float(x["price"]) for x in lines if x.get("type") == "ENTRY"), None)
    blue = sorted(float(x["price"]) for x in lines if x.get("type") == "RISK")
    return entry, blue


def analyse_chart(name: str, candles: list[dict[str, Any]], lines: list[dict[str, Any]]) -> dict[str, Any]:
    if len(candles) < 3:
        return {"chart": name, "status": "INSUFFICIENT_DATA", "signal": "NO_TRADE",
                "message": "Need at least 3 25-minute candles."}
    entry, blue = _line_levels(lines)
    if entry is None or len(blue) != 2:
        return {"chart": name, "status": "LEVELS_REQUIRED", "signal": "NO_TRADE",
                "message": "Draw exactly one Black Entry line and two Blue risk lines."}

    # Last candle is the currently forming 25-minute candle. Breakout is tick-based
    # against the preceding completed candle's high/low, not a candle-close signal.
    prev = candles[-2]
    cur = candles[-1]
    price = float(cur["c"])
    prev_high, prev_low = float(prev["h"]), float(prev["l"])
    cur_high, cur_low = float(cur["h"]), float(cur["l"])
    lower_blue, upper_blue = blue[0], blue[1]
    if not (lower_blue < entry < upper_blue):
        return {"chart": name, "status": "INVALID_LEVELS", "signal": "NO_TRADE",
                "message": "Black Entry line must be between the two Blue lines."}

    # Support/resistance touch tolerance is 0.15% of the entry level.
    tol = entry * 0.0015
    prior = candles[-3]
    # Case 1: line acts as support/resistance and price reacts away from it.
    buy_support = cur_low <= entry + tol and cur_low >= entry - tol and price > prev_high
    sell_resistance = cur_high >= entry - tol and cur_high <= entry + tol and price < prev_low

    # Case 2: price crossed the level, retested it, and then broke the prior candle.
    # A cross/retest may have happened in either of the last two bars.
    breakout_seen = float(prior["c"]) <= entry and float(prev["c"]) > entry
    breakout_retest_buy = breakout_seen and cur_low <= entry + tol and price > prev_high
    breakdown_seen = float(prior["c"]) >= entry and float(prev["c"]) < entry
    breakdown_retest_sell = breakdown_seen and cur_high >= entry - tol and price < prev_low

    signal, setup = "NO_TRADE", "Waiting for level reaction / retest and candle extreme break"
    if buy_support or breakout_retest_buy:
        signal, setup = "BUY", "Black line support" if buy_support else "Breakout + retest"
    elif sell_resistance or breakdown_retest_sell:
        signal, setup = "SELL", "Black line resistance" if sell_resistance else "Breakdown + retest"

    # Blue lines are directionally assigned: for BUY lower=SL, upper=TG;
    # for SELL upper=SL, lower=TG.
    sl = lower_blue if signal == "BUY" else upper_blue if signal == "SELL" else None
    target = upper_blue if signal == "BUY" else lower_blue if signal == "SELL" else None
    if signal == "BUY" and not (lower_blue < price < upper_blue):
        signal, setup, sl, target = "NO_TRADE", "Price is outside the BUY risk corridor", None, None
    if signal == "SELL" and not (lower_blue < price < upper_blue):
        signal, setup, sl, target = "NO_TRADE", "Price is outside the SELL risk corridor", None, None

    return {"chart": name, "status": "OK", "signal": signal, "setup": setup,
            "price": round(price, 2), "entry_line": round(entry, 2),
            "stop_loss": round(sl, 2) if sl is not None else None,
            "take_profit": round(target, 2) if target is not None else None,
            "previous_candle_high": round(prev_high, 2), "previous_candle_low": round(prev_low, 2),
            "last_candle_time": cur["t"]}


def combine_two_chart_signals(results: list[dict[str, Any]]) -> dict[str, Any]:
    valid = [x for x in results if x.get("status") == "OK"]
    directions = {x.get("signal") for x in valid if x.get("signal") in ("BUY", "SELL")}
    if directions == {"BUY", "SELL"}:
        return {"decision": "NO_TRADE", "reason": "Opposite signals on the two Combined Charts.", "charts": results}
    if len(directions) == 1:
        direction = next(iter(directions))
        source = next(x for x in valid if x.get("signal") == direction)
        return {"decision": direction, "reason": "Clear signal from at least one Combined Chart.",
                "entry_chart": source["chart"], "stop_loss": source["stop_loss"],
                "take_profit": source["take_profit"], "charts": results}
    return {"decision": "NO_TRADE", "reason": "No confirmed 25-minute entry signal.", "charts": results}
