"""Read-only shop alerts: what needs the owner's attention today.

Nothing here changes stock, money or Khata balances. Every figure comes from the
same records the reports use, so the alerts agree with the rest of the app:
    - products at or below their reorder level
    - stock expiring soon or already expired
    - supplier dues (ordered at cost minus paid)
    - customers who owe money (Khata balance above zero)
    - today's sales totals
"""

from __future__ import annotations

from typing import Any

from .business import Business, _today_ist


def build_alerts(biz: Business, day: str | None = None, expiry_days: int = 7) -> dict[str, Any]:
    day = day or _today_ist().isoformat()

    low_stock = [
        {
            "product": row["name"],
            "unit": row["unit"],
            "quantity": row["quantity"],
            "reorder_level": row["reorder_level"],
            "status": row["status"],
        }
        for row in biz.store.low_stock()
    ]

    expiring = biz.expiring(expiry_days, today=day)

    supplier_dues = [
        {
            "distributor_id": due["distributor_id"],
            "name": due["name"],
            "due_paise": due["due_paise"],
            # Due is understated by these items, so the owner must know.
            "items_without_cost": due["items_without_cost"],
        }
        for due in biz.supplier_summary()
        if due["due_paise"] > 0
    ]

    khata = sorted(
        (
            {"customer_id": c["id"], "name": c["name"], "balance_paise": c["balance_paise"]}
            for c in biz.customers()
            if c["balance_paise"] > 0
        ),
        key=lambda item: item["balance_paise"],
        reverse=True,
    )

    today = biz.day_summary(day)

    counts = {
        "low_stock": len(low_stock),
        "expiring": len(expiring),
        "supplier_dues": len(supplier_dues),
        "khata": len(khata),
    }
    return {
        "day": day,
        "has_alerts": any(counts.values()),
        "counts": counts,
        "low_stock": low_stock,
        "expiring": expiring,
        "supplier_dues": supplier_dues,
        "khata": khata,
        "today": today,
    }