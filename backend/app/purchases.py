"""Stock received from a supplier bill.

A purchase is proposed first, like a sale. Nothing changes until it is confirmed. Confirming
adds each quantity to stock and sets the product's cost price from the bill's rate. A product
that is not in the catalogue yet is created when the purchase is confirmed.

Each confirmed purchase is saved as a record, so it can be voided later. A void takes the
received quantity back out of stock (only if that stock is still there) and puts back the
cost and selling price the purchase changed.
"""

from __future__ import annotations

import json
import sqlite3
from typing import Any

from .business import Business, money, to_paise
from .store import StoreError, round_qty

PURCHASE_KIND = "purchase"
VOID_PURCHASE_KIND = "void_purchase"

PURCHASES_TABLE = """
CREATE TABLE IF NOT EXISTS purchases (
    id          INTEGER PRIMARY KEY,
    supplier    TEXT,
    lines       TEXT NOT NULL,
    voided_at   TEXT,
    created_at  TEXT DEFAULT CURRENT_TIMESTAMP
)
"""


def ensure_purchase_schema(conn: sqlite3.Connection) -> None:
    # A single statement with execute(), not executescript(): executescript would commit
    # the surrounding transaction and break the all-or-nothing confirm.
    conn.execute(PURCHASES_TABLE)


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


def _stored(conn: sqlite3.Connection, table: str, column: str, product_id: int) -> int | None:
    """The cost or selling price a product has right now (None when it has none)."""
    row = conn.execute(f"SELECT {column} FROM {table} WHERE product_id = ?", (product_id,)).fetchone()
    return None if row is None else row[column]


def _restore(conn: sqlite3.Connection, table: str, column: str, product_id: int,
             value: int | None) -> None:
    """Put a cost or selling price back. None means the product had none before."""
    if value is None:
        conn.execute(f"DELETE FROM {table} WHERE product_id = ?", (product_id,))
    else:
        conn.execute(
            f"INSERT INTO {table} (product_id, {column}) VALUES (?, ?) "
            f"ON CONFLICT(product_id) DO UPDATE SET {column} = excluded.{column}",
            (product_id, value),
        )


def _apply_purchase(biz: Business, payload: dict[str, Any]) -> dict[str, Any]:
    ensure_purchase_schema(biz.conn)
    history = []
    for line in payload["lines"]:
        existing = biz.store._product(line["product"])
        prev_cost = _stored(biz.conn, "product_costs", "cost_paise", existing["id"]) if existing else None
        prev_price = _stored(biz.conn, "product_prices", "price_paise", existing["id"]) if existing else None

        biz.store._move_stock(line["product"], line["qty"], "purchase", line["unit"])
        row = biz.store._product(line["product"])
        cost_set = line["cost_paise"] is not None
        price_set = line.get("selling_paise") is not None
        if cost_set:
            biz.conn.execute(
                "INSERT INTO product_costs (product_id, cost_paise) VALUES (?, ?) "
                "ON CONFLICT(product_id) DO UPDATE SET cost_paise = excluded.cost_paise",
                (row["id"], line["cost_paise"]),
            )
        if price_set:
            biz.conn.execute(
                "INSERT INTO product_prices (product_id, price_paise) VALUES (?, ?) "
                "ON CONFLICT(product_id) DO UPDATE SET price_paise = excluded.price_paise",
                (row["id"], line["selling_paise"]),
            )
        history.append({
            "product": row["name"],
            "qty": line["qty"],
            "unit": line["unit"],
            "new": bool(line.get("new")),
            "cost_set": cost_set,
            "prev_cost_paise": prev_cost,
            "price_set": price_set,
            "prev_price_paise": prev_price,
        })
    cur = biz.conn.execute(
        "INSERT INTO purchases (supplier, lines) VALUES (?, ?)",
        (payload.get("supplier"), json.dumps(history)),
    )
    return {"received": len(payload["lines"]), "purchase_id": int(cur.lastrowid)}


def _purchase_row(biz: Business, purchase_id: int) -> sqlite3.Row:
    row = biz.conn.execute("SELECT * FROM purchases WHERE id = ?", (purchase_id,)).fetchone()
    if row is None:
        raise StoreError("No such purchase")
    return row


def propose_void_purchase(biz: Business, purchase_id: int) -> dict[str, Any]:
    """Propose undoing a purchase. Refused when the stock it brought in has already been sold."""
    ensure_purchase_schema(biz.conn)
    with biz.store.lock:
        row = _purchase_row(biz, purchase_id)
        if row["voided_at"] is not None:
            raise StoreError("This purchase is already void")
        lines = json.loads(row["lines"])
        for line in lines:
            product = biz.store._product(line["product"])
            left = product["quantity"] if product is not None else 0
            if round_qty(left - line["qty"]) < 0:
                unit = product["unit"] if product is not None else line["unit"]
                raise StoreError(
                    f"Cannot void: only {left:g} {unit} of {line['product']} is left, and the rest was sold.")
        items_text = "; ".join(f"{line['qty']:g} {line['unit']} {line['product']}" for line in lines)
        supplier = f" from {row['supplier']}" if row["supplier"] else ""
        preview = (f"Void purchase #{purchase_id}{supplier}: {items_text}. Stock goes back down. "
                   f"Cost and selling price go back to what they were before.")
        return biz.store._propose(VOID_PURCHASE_KIND, {"purchase_id": purchase_id}, preview)


def _apply_void_purchase(biz: Business, payload: dict[str, Any]) -> dict[str, Any]:
    ensure_purchase_schema(biz.conn)
    purchase_id = payload["purchase_id"]
    row = _purchase_row(biz, purchase_id)
    if row["voided_at"] is not None:
        raise StoreError("This purchase is already void")
    for line in json.loads(row["lines"]):
        biz.store._move_stock(line["product"], -line["qty"], f"void purchase #{purchase_id}")
        product = biz.store._product(line["product"])
        if line["cost_set"]:
            _restore(biz.conn, "product_costs", "cost_paise", product["id"], line["prev_cost_paise"])
        if line["price_set"]:
            _restore(biz.conn, "product_prices", "price_paise", product["id"], line["prev_price_paise"])
    biz.conn.execute("UPDATE purchases SET voided_at = CURRENT_TIMESTAMP WHERE id = ?", (purchase_id,))
    return {"purchase_id": purchase_id, "voided": True}


def list_purchases(biz: Business, limit: int = 20) -> list[dict[str, Any]]:
    ensure_purchase_schema(biz.conn)
    with biz.store.lock:
        rows = biz.conn.execute(
            "SELECT * FROM purchases ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
        return [{
            "id": row["id"],
            "supplier": row["supplier"],
            "lines": json.loads(row["lines"]),
            "voided_at": row["voided_at"],
            "created_at": row["created_at"],
        } for row in rows]


def confirm_business_action(biz: Business, action_id: int) -> dict[str, Any]:
    """Confirm any business action. Purchases and their voids are handled here; the rest go to Business.confirm."""
    kind = biz.store.get_action(action_id)["kind"]
    if kind not in (PURCHASE_KIND, VOID_PURCHASE_KIND):
        return biz.confirm(action_id)
    apply = _apply_purchase if kind == PURCHASE_KIND else _apply_void_purchase
    with biz.store.lock:
        action = biz.store._open_action(action_id)
        try:
            with biz.conn:  # one transaction: all of it or none of it
                result = apply(biz, action["payload"])
                biz.conn.execute(
                    "UPDATE pending_actions SET status = 'confirmed' WHERE id = ?", (action_id,))
        except sqlite3.IntegrityError as exc:
            raise StoreError(f"Could not save: {exc}") from exc
    return {"action": biz.store.get_action(action_id), "result": result}