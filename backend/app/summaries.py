"""Morning and closing summaries for the shop owner. Read-only.

Morning: yesterday's sales, plus what needs attention today (low stock, expiring
stock, supplier dues, Khata balances).
Closing: today's sales by payment mode, gross profit for the day, and the same
attention list so nothing is missed before shutting the shop.

Profit is reported as an estimate when any sold line has no cost price, and the
number of such lines is shown, so the owner knows how far to trust it.
"""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any, Literal

from .alerts import build_alerts
from .business import Business, _today_ist

SummaryKind = Literal["morning", "closing"]


def _previous_day(day: str) -> str:
    return (date.fromisoformat(day) - timedelta(days=1)).isoformat()


def build_summary(biz: Business, kind: SummaryKind, day: str | None = None) -> dict[str, Any]:
    day = day or _today_ist().isoformat()
    attention = build_alerts(biz, day)

    if kind == "morning":
        return {
            "kind": "morning",
            "day": day,
            "yesterday": biz.day_summary(_previous_day(day)),
            "attention": attention,
        }

    return {
        "kind": "closing",
        "day": day,
        "today": biz.day_summary(day),
        "profit": biz.profit_report(day),
        "attention": attention,
    }