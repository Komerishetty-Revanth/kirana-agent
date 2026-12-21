"""Sales, billing and customer Khata (Phase 5).

Rules this module enforces:
* Money is stored as whole paise (integers), so totals never drift from float rounding.
* A bill or a Khata payment changes stock, sales or balances only after it is
  confirmed. Proposing never writes.
* A bill's stock reduction, sale row and Khata credit run in one transaction, so a bill
  that would take stock below zero is rejected whole.
* A customer's balance is never stored. It is the sum of Khata entries, and each credit
  or payment is a row, so the statement always explains the balance.
"""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timedelta, timezone
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from .store import Store, StoreError

PAYMENT_MODES = ("cash", "upi", "credit")

SCHEMA = """
CREATE TABLE IF NOT EXISTS product_prices (
    product_id   INTEGER PRIMARY KEY REFERENCES products(id) ON DELETE CASCADE,
    price_paise  INTEGER NOT NULL CHECK (price_paise >= 0)
);
CREATE TABLE IF NOT EXISTS customers (
    id         INTEGER PRIMARY KEY,
    name       TEXT UNIQUE NOT NULL,
    phone      TEXT,
    created_at TEXT DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS sales (
    id              INTEGER PRIMARY KEY,
    customer_id     INTEGER REFERENCES customers(id),
    items           TEXT NOT NULL,
    subtotal_paise  INTEGER NOT NULL,
    discount_paise  INTEGER NOT NULL DEFAULT 0,
    total_paise     INTEGER NOT NULL,
    paid_paise      INTEGER NOT NULL,
    payment_mode    TEXT NOT NULL CHECK (payment_mode IN ('cash', 'upi', 'credit')),
    created_at      TEXT DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS khata_entries (
    id           INTEGER PRIMARY KEY,
    customer_id  INTEGER NOT NULL REFERENCES customers(id),
    kind         TEXT NOT NULL CHECK (kind IN ('credit', 'payment')),
    amount_paise INTEGER NOT NULL CHECK (amount_paise > 0),
    sale_id      INTEGER REFERENCES sales(id),
    note         TEXT,
    created_at   TEXT DEFAULT CURRENT_TIMESTAMP
);
"""


def to_paise(value: float | str) -> int:
    """Rupees to whole paise, rounding half up. Exact for values like 0.1."""
    return int((Decimal(str(value)) * 100).quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def _times_paise(qty: float, unit_paise: int) -> int:
    return int((Decimal(str(qty)) * unit_paise).quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def money(paise: int) -> str:
    sign = "-" if paise < 0 else ""
    paise = abs(paise)
    return f"{sign}Rs {paise // 100}.{paise % 100:02d}"


class Business:
    def __init__(self, store: Store) -> None:
        self.store = store
        self.conn = store.conn
        with store.lock:
            self.conn.executescript(SCHEMA)
            self.conn.commit()

    # ------------------------------------------------------------------ prices
    def set_price(self, product: str, price: float) -> dict[str, Any]:
        with self.store.lock:
            row = self.store._product(product)
            if row is None:
                raise StoreError(f"{product} is not in the catalogue")
            paise = to_paise(price)
            if paise < 0:
                raise StoreError("Price cannot be negative")
            with self.conn:
                self.conn.execute(
                    "INSERT INTO product_prices (product_id, price_paise) VALUES (?, ?) "
                    "ON CONFLICT(product_id) DO UPDATE SET price_paise = excluded.price_paise",
                    (row["id"], paise),
                )
            return {"product": row["name"], "price_paise": paise}

    def prices(self) -> list[dict[str, Any]]:
        with self.store.lock:
            rows = self.conn.execute(
                "SELECT p.name AS product, p.unit, pp.price_paise FROM products p "
                "LEFT JOIN product_prices pp ON pp.product_id = p.id ORDER BY p.name"
            ).fetchall()
            return [dict(r) for r in rows]

    # --------------------------------------------------------------- customers
    def add_customer(self, name: str, phone: str | None = None) -> int:
        with self.store.lock:
            try:
                with self.conn:
                    cur = self.conn.execute(
                        "INSERT INTO customers (name, phone) VALUES (?, ?)", (name, phone))
            except sqlite3.IntegrityError as exc:
                raise StoreError("A customer with this name already exists") from exc
            return int(cur.lastrowid)

    def customers(self) -> list[dict[str, Any]]:
        with self.store.lock:
            rows = self.conn.execute(
                "SELECT c.id, c.name, c.phone, COALESCE(SUM(CASE k.kind "
                "WHEN 'credit' THEN k.amount_paise WHEN 'payment' THEN -k.amount_paise END), 0) "
                "AS balance_paise FROM customers c LEFT JOIN khata_entries k ON k.customer_id = c.id "
                "GROUP BY c.id ORDER BY c.name"
            ).fetchall()
            return [dict(r) for r in rows]

    def _customer(self, customer_id: int) -> sqlite3.Row:
        row = self.conn.execute("SELECT * FROM customers WHERE id = ?", (customer_id,)).fetchone()
        if row is None:
            raise StoreError("No such customer")
        return row

    def balance_paise(self, customer_id: int) -> int:
        return int(self.conn.execute(
            "SELECT COALESCE(SUM(CASE kind WHEN 'credit' THEN amount_paise "
            "ELSE -amount_paise END), 0) FROM khata_entries WHERE customer_id = ?",
            (customer_id,),
        ).fetchone()[0])

    def statement(self, customer_id: int) -> dict[str, Any]:
        with self.store.lock:
            customer = dict(self._customer(customer_id))
            rows = self.conn.execute(
                "SELECT id, kind, amount_paise, sale_id, note, created_at FROM khata_entries "
                "WHERE customer_id = ? ORDER BY id",
                (customer_id,),
            ).fetchall()
            running = 0
            entries = []
            for row in rows:
                running += row["amount_paise"] if row["kind"] == "credit" else -row["amount_paise"]
                entries.append({**dict(row), "running_balance_paise": running})
            return {"customer": customer, "balance_paise": running, "entries": entries}

    # ----------------------------------------------------------------- bills
    def propose_bill(self, lines: list[dict[str, Any]], discount: float = 0,
                     payment_mode: str = "cash", customer_id: int | None = None,
                     paid: float | None = None) -> dict[str, Any]:
        """Price a bill and store it as a pending action. Nothing is written to stock."""
        if payment_mode not in PAYMENT_MODES:
            raise StoreError("Payment must be cash, upi or credit")
        with self.store.lock:
            customer = dict(self._customer(customer_id)) if customer_id is not None else None
            priced = []
            for line in lines:
                product = self.store._product(line["product"])
                if product is None:
                    raise StoreError(f"{line['product']} is not in the catalogue")
                qty = float(line["qty"])
                if qty <= 0:
                    raise StoreError("Quantity must be more than zero")
                if line.get("price") is not None:
                    unit_paise = to_paise(line["price"])
                else:
                    row = self.conn.execute(
                        "SELECT price_paise FROM product_prices WHERE product_id = ?",
                        (product["id"],),
                    ).fetchone()
                    if row is None:
                        raise StoreError(f"Set a price for {product['name']} first")
                    unit_paise = row["price_paise"]
                priced.append({
                    "product": product["name"],
                    "unit": product["unit"],
                    "qty": qty,
                    "unit_price_paise": unit_paise,
                    "line_paise": _times_paise(qty, unit_paise),
                })
            subtotal = sum(item["line_paise"] for item in priced)
            discount_paise = to_paise(discount or 0)
            if discount_paise > subtotal:
                raise StoreError("Discount is more than the bill")
            total = subtotal - discount_paise

            if payment_mode == "credit":
                if customer is None:
                    raise StoreError("Credit needs a customer")
                paid_paise = 0 if paid is None else to_paise(paid)
                if not 0 <= paid_paise <= total:
                    raise StoreError("Amount paid must be between 0 and the bill total")
            else:
                paid_paise = total  # cash and UPI bills are paid in full

            owed = total - paid_paise
            items_text = "; ".join(
                f"{item['qty']:g} {item['unit']} {item['product']} = {money(item['line_paise'])}"
                for item in priced
            )
            if payment_mode == "credit":
                mode_text = f"On credit for {customer['name']}: paid {money(paid_paise)}, owed {money(owed)}."
            else:
                mode_text = f"Paid by {payment_mode}."
            preview = (f"Bill: {items_text}. Discount {money(discount_paise)}. "
                       f"Total {money(total)}. {mode_text}")
            payload = {
                "lines": priced,
                "subtotal_paise": subtotal,
                "discount_paise": discount_paise,
                "total_paise": total,
                "paid_paise": paid_paise,
                "payment_mode": payment_mode,
                "customer_id": customer_id,
            }
            return self.store._propose("bill", payload, preview)

    def propose_payment(self, customer_id: int, amount: float,
                        note: str | None = None) -> dict[str, Any]:
        with self.store.lock:
            customer = dict(self._customer(customer_id))
            paise = to_paise(amount)
            if paise <= 0:
                raise StoreError("Payment must be more than zero")
            owed = self.balance_paise(customer_id)
            if paise > owed:
                raise StoreError(f"{customer['name']} owes only {money(owed)}")
            preview = (f"Khata payment from {customer['name']}: {money(paise)}. "
                       f"Owed now {money(owed)}, after {money(owed - paise)}.")
            payload = {"customer_id": customer_id, "amount_paise": paise, "note": note}
            return self.store._propose("khata_payment", payload, preview)

    def confirm(self, action_id: int) -> dict[str, Any]:
        """Confirm a bill or a Khata payment. Plain stock actions use Store.confirm_action."""
        with self.store.lock:
            action = self.store._open_action(action_id)
            handlers = {"bill": self._apply_bill, "khata_payment": self._apply_payment}
            handler = handlers.get(action["kind"])
            if handler is None:
                raise StoreError("This is not a sales or Khata action")
            try:
                with self.conn:  # one transaction: all of it or none of it
                    result = handler(action["payload"])
                    self.conn.execute(
                        "UPDATE pending_actions SET status = 'confirmed' WHERE id = ?",
                        (action_id,))
            except sqlite3.IntegrityError as exc:
                raise StoreError(f"Could not save: {exc}") from exc
            return {"action": self.store.get_action(action_id), "result": result}

    def _apply_bill(self, payload: dict[str, Any]) -> dict[str, Any]:
        for line in payload["lines"]:
            self.store._move_stock(line["product"], -line["qty"], "sale")
        customer_id = payload["customer_id"]
        cur = self.conn.execute(
            "INSERT INTO sales (customer_id, items, subtotal_paise, discount_paise, "
            "total_paise, paid_paise, payment_mode) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (customer_id, json.dumps(payload["lines"]), payload["subtotal_paise"],
             payload["discount_paise"], payload["total_paise"], payload["paid_paise"],
             payload["payment_mode"]),
        )
        sale_id = int(cur.lastrowid)
        owed = payload["total_paise"] - payload["paid_paise"]
        if owed > 0:
            self.conn.execute(
                "INSERT INTO khata_entries (customer_id, kind, amount_paise, sale_id, note) "
                "VALUES (?, 'credit', ?, ?, ?)",
                (customer_id, owed, sale_id, "Bill on credit"),
            )
        return {"sale_id": sale_id, "total_paise": payload["total_paise"], "owed_paise": owed}

    def _apply_payment(self, payload: dict[str, Any]) -> dict[str, Any]:
        customer_id = payload["customer_id"]
        owed = self.balance_paise(customer_id)
        if payload["amount_paise"] > owed:
            raise StoreError(f"Only {money(owed)} is owed now")
        self.conn.execute(
            "INSERT INTO khata_entries (customer_id, kind, amount_paise, note) "
            "VALUES (?, 'payment', ?, ?)",
            (customer_id, payload["amount_paise"], payload.get("note")),
        )
        return {"owed_paise": owed - payload["amount_paise"]}

    # --------------------------------------------------------------- reports
    def sales(self, limit: int = 50) -> list[dict[str, Any]]:
        with self.store.lock:
            rows = self.conn.execute(
                "SELECT s.*, c.name AS customer_name FROM sales s "
                "LEFT JOIN customers c ON c.id = s.customer_id ORDER BY s.id DESC LIMIT ?",
                (limit,),
            ).fetchall()
            result = []
            for row in rows:
                data = dict(row)
                data["items"] = json.loads(data["items"])
                result.append(data)
            return result

    def outstanding_paise(self) -> int:
        return sum(max(c["balance_paise"], 0) for c in self.customers())

    def day_summary(self, day: str | None = None, offset_minutes: int = 330) -> dict[str, Any]:
        """Sales for one local day. Default offset is India (UTC+05:30)."""
        if day is None:
            day = (datetime.now(timezone.utc) + timedelta(minutes=offset_minutes)).date().isoformat()
        with self.store.lock:
            rows = self.conn.execute(
                "SELECT payment_mode, COUNT(*) AS bills, COALESCE(SUM(total_paise), 0) AS total_paise, "
                "COALESCE(SUM(discount_paise), 0) AS discount_paise FROM sales "
                "WHERE date(created_at, ?) = ? GROUP BY payment_mode",
                (f"{offset_minutes:+d} minutes", day),
            ).fetchall()
            by_mode = {row["payment_mode"]: row["total_paise"] for row in rows}
            return {
                "day": day,
                "bills": sum(row["bills"] for row in rows),
                "total_paise": sum(row["total_paise"] for row in rows),
                "discount_paise": sum(row["discount_paise"] for row in rows),
                "by_mode_paise": {mode: by_mode.get(mode, 0) for mode in PAYMENT_MODES},
                "outstanding_credit_paise": self.outstanding_paise(),
                # Gross profit needs cost prices, which the app does not store yet.
            }