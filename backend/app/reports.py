"""Cost-based stock reports.

Stock value is the quantity on hand multiplied by the cost price, per product.
Nothing is guessed: a product with no cost price is listed with no value and is
counted in products_without_cost, so the total is marked as incomplete.
"""

from __future__ import annotations

from typing import Any

from .business import Business, _times_paise


def stock_value(biz: Business) -> dict[str, Any]:
    with biz.store.lock:
        rows = biz.conn.execute(
            "SELECT p.name, p.unit, p.quantity, pc.cost_paise "
            "FROM products p LEFT JOIN product_costs pc ON pc.product_id = p.id "
            "ORDER BY p.name"
        ).fetchall()

    items: list[dict[str, Any]] = []
    total = 0
    missing = 0
    for row in rows:
        cost = row["cost_paise"]
        value = None
        if cost is None:
            missing += 1
        else:
            value = _times_paise(row["quantity"], cost)
            total += value
        items.append({
            "product": row["name"],
            "unit": row["unit"],
            "quantity": row["quantity"],
            "cost_paise": cost,
            "value_paise": value,
        })
    return {
        "total_value_paise": total,
        "products_without_cost": missing,
        "incomplete": missing > 0,
        "items": items,
    }