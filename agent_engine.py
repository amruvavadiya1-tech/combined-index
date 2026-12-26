"""25-minute horizontal-line entry engine. Signals only; no order execution."""
from __future__ import annotations
from typing import Any


def _line_levels(lines: list[dict[str, Any]]):
    entries = [float(x["price"]) for x in lines if x.get("type") == "ENTRY"]
    blue = sorted(float(x["price"]) for x in lines if x.get("type") == "RISK")
    return (entries[0] if len(entries) == 1 else None), blue


def analyse_chart(name: str, candles: list[dict[str, Any]], lines: list[dict[str, Any]]) -> dict[str, Any]:
    if len(candles) < 4:
        return {"chart": name, "status": "INSUFFICIENT_DATA", "signal": "NO_TRADE",
                "message": "Need at least 4 25-minute candles."}
    entry, blue = _line_levels(lines)
    if entry is None or len(blue) != 2:
        return {"chart": name, "status": "LEVELS_REQUIRED", "signal": "NO_TRADE",
                "message": "Draw exactly one Black Entry line and two Blue risk lines."}

    before, prev, retest, cur = candles[-4], candles[-3], candles[-2], candles[-1]
    price = float(cur["c"])
    lower_blue, upper_blue = blue
    if not (lower_blue < entry < upper_blue):
        return {"chart": name, "status": "INVALID_LEVELS", "signal": "NO_TRADE",
                "message": "Black Entry line must be between the two Blue lines."}

    # A reaction candle must touch the manually drawn level and close back on its
    # reaction side. The following live 25m candle triggers on its high/low break.
    tol = entry * 0.0015
    support_touch = float(retest["l"]) <= entry + tol and float(retest["h"]) >= entry - tol
    resistance_touch = float(retest["h"]) >= entry - tol and float(retest["l"]) <= entry + tol
    support_reaction = support_touch and float(retest["c"]) > entry
    resistance_reaction = resistance_touch and float(retest["c"]) < entry
    support_break = support_reaction and float(cur["h"]) > float(retest["h"])
    resistance_break = resistance_reaction and float(cur["l"]) < float(retest["l"])

    # Breakout/retest: breakout candle closes beyond the black line; next candle
    # retests the line and closes on the breakout side; current candle breaks the
    # retest candle extreme. Current candle need not close.
    breakout = float(before["c"]) <= entry and float(prev["c"]) > entry
    breakout_retest = breakout and float(retest["l"]) <= entry + tol and float(retest["c"]) > entry
    breakout_trigger = breakout_retest and float(cur["h"]) > float(retest["h"])

    breakdown = float(before["c"]) >= entry and float(prev["c"]) < entry
    breakdown_retest = breakdown and float(retest["h"]) >= entry - tol and float(retest["c"]) < entry
    breakdown_trigger = breakdown_retest and float(cur["l"]) < float(retest["l"])

    signal, setup = "NO_TRADE", "Waiting for black-line support/resistance or breakout-retest trigger"
    if support_break or breakout_trigger:
        signal, setup = "BUY", "Black line support: reaction candle high break" if support_break else "Breakout + retest: retest candle high break"
    elif resistance_break or breakdown_trigger:
        signal, setup = "SELL", "Black line resistance: reaction candle low break" if resistance_break else "Breakdown + retest: retest candle low break"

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
            "reaction_candle_high": round(float(retest["h"]), 2),
            "reaction_candle_low": round(float(retest["l"]), 2),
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
