"""Stock received from a supplier bill.

A purchase is proposed first, like a sale. Nothing changes until it is confirmed. Confirming
adds each quantity to stock and sets the product's cost price from the bill's rate. A product
that is not in the catalogue yet is created when the purchase is confirmed.
"""

from __future__ import annotations

import sqlite3
from typing import Any

from .business import Business, money, to_paise
from .store import StoreError, round_qty

PURCHASE_KIND = "purchase"


def propose_purchase(biz: Business, lines: list[dict[str, Any]],
                     supplier: str | None = None) -> dict[str, Any]:
    with biz.store.lock:
        priced: list[dict[str, Any]] = []
        for line in lines:
            name = (line.get("product") or "").strip()
            if not name:
                raise StoreError("Every line needs a product name")
            qty = float(line["qty"])
            if qty <= 0:
                raise StoreError(f"Quantity for {name} must be more than zero")
            rate = line.get("rate")
            cost_paise = None if rate is None else to_paise(rate)
            if cost_paise is not None and cost_paise < 0:
                raise StoreError(f"Cost for {name} cannot be negative")
            selling = line.get("selling_price")
            selling_paise = None if selling is None else to_paise(selling)
            existing = biz.store._product(name)
            line_unit = (line.get("unit") or "").strip()
            if existing is None:
                unit = line_unit or "piece"
                base_qty = qty
                factor = 1.0
            else:
                # Stock is kept in the product's own unit. A bill line in another unit
                # (bag, box, dozen) is converted with the product's unit conversion.
                unit = existing["unit"]
                base_qty, base_unit = biz.store.to_base_quantity(existing["name"], qty, line_unit or None)
                if line_unit and (base_unit or "").casefold() != unit.casefold():
                    raise StoreError(
                        f"{existing['name']} is counted in {unit}. Tell me how many {unit} "
                        f"make one {line_unit} first.")
                factor = base_qty / qty  # base units per bill unit
                if cost_paise is not None:
                    # The bill's rate is per bill unit; store it per base unit.
                    cost_paise = round(cost_paise / factor)
                if selling_paise is not None:
                    selling_paise = round(selling_paise / factor)
            priced.append({
                "product": existing["name"] if existing else name,
                "unit": unit,
                "qty": round_qty(base_qty),
                "bill_qty": qty,
                "bill_unit": line_unit or unit,
                "cost_paise": cost_paise,  # None keeps the product's current cost
                "selling_paise": selling_paise,  # from an MRP/SP column; None keeps the price
                "new": existing is None,
            })
        if not priced:
            raise StoreError("Nothing to receive")

        parts = []
        for item in priced:
            text = f"{item['qty']:g} {item['unit']} {item['product']}"
            if item["bill_unit"] != item["unit"]:
                text += f" ({item['bill_qty']:g} {item['bill_unit']} on the bill)"
            if item["cost_paise"] is not None:
                text += f" at {money(item['cost_paise'])} each"
            else:
                text += " (cost unchanged)"
            if item["selling_paise"] is not None:
                text += f", selling price {money(item['selling_paise'])}"
            if item["new"]:
                text += " (new product)"
            parts.append(text)
        preview = "Receive stock: " + "; ".join(parts) + "."
        if supplier:
            preview += f" From {supplier}."
        return biz.store._propose(PURCHASE_KIND, {"lines": priced, "supplier": supplier}, preview)


def _apply_purchase(biz: Business, payload: dict[str, Any]) -> dict[str, Any]:
    for line in payload["lines"]:
        biz.store._move_stock(line["product"], line["qty"], "purchase", line["unit"])
        row = biz.store._product(line["product"])
        if line["cost_paise"] is not None:
            biz.conn.execute(
                "INSERT INTO product_costs (product_id, cost_paise) VALUES (?, ?) "
                "ON CONFLICT(product_id) DO UPDATE SET cost_paise = excluded.cost_paise",
                (row["id"], line["cost_paise"]),
            )
        if line.get("selling_paise") is not None:
            biz.conn.execute(
                "INSERT INTO product_prices (product_id, price_paise) VALUES (?, ?) "
                "ON CONFLICT(product_id) DO UPDATE SET price_paise = excluded.price_paise",
                (row["id"], line["selling_paise"]),
            )
    return {"received": len(payload["lines"])}


def confirm_business_action(biz: Business, action_id: int) -> dict[str, Any]:
    """Confirm any business action. Purchases are handled here; the rest go to Business.confirm."""
    if biz.store.get_action(action_id)["kind"] != PURCHASE_KIND:
        return biz.confirm(action_id)
    with biz.store.lock:
        action = biz.store._open_action(action_id)
        try:
            with biz.conn:  # one transaction: all of it or none of it
                result = _apply_purchase(biz, action["payload"])
                biz.conn.execute(
                    "UPDATE pending_actions SET status = 'confirmed' WHERE id = ?", (action_id,))
        except sqlite3.IntegrityError as exc:
            raise StoreError(f"Could not save: {exc}") from exc
    return {"action": biz.store.get_action(action_id), "result": result}