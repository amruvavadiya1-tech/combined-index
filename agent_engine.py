"""AI Agent strategy placeholder.

All previous entry, exit, breakout, breakdown, support and resistance rules
have been intentionally removed. Keep the agent inactive until new user-defined
rules are supplied and implemented.
"""

from typing import Any


def analyse_chart(name: str, candles: list[dict[str, Any]], lines: list[dict[str, Any]]) -> dict[str, Any]:
    return {
        "chart": name,
        "status": "RULES_NOT_CONFIGURED",
        "signal": "NO_TRADE",
        "message": "જૂના બધા Trading Rules દૂર કરવામાં આવ્યા છે. નવા Rules હજી સેટ થયા નથી."
    }
