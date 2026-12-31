"""Rule-free AI Agent placeholder.

All legacy deterministic trading rules have been removed.
No BUY/SELL decisions or automated trade actions are generated here.
A connected AI model is required for free-form AI analysis.
"""
from typing import Any


def analyse_chart(name: str, candles: list[dict[str, Any]], lines: list[dict[str, Any]]) -> dict[str, Any]:
    if not candles:
        return {
            "chart": name,
            "status": "WAITING_DATA",
            "signal": "NO_TRADE",
            "message": "Chart data ઉપલબ્ધ નથી.",
        }
    latest = candles[-1]
    return {
        "chart": name,
        "status": "RULES_REMOVED",
        "signal": "NO_TRADE",
        "current_price": float(latest.get("c", 0)),
        "message": "જૂના બધા Fixed Trading Rules દૂર કરેલા છે. Free-form AI analysis માટે AI model connection જરૂરી છે.",
    }
