"""Money, sales, Khata, supplier dues and the Phase 4-5 product settings.

Rules this module enforces:
* Money is stored as whole paise (integers), so totals never drift from float rounding.
* A bill, a Khata payment or a supplier payment changes stock or balances only after it
  is confirmed. Proposing never writes.
* A bill's stock reduction, sale row and Khata credit run in one transaction, so a bill
  that would take stock below zero is rejected whole.
* A customer's balance and a supplier's due are never stored. Each is computed from rows
  that explain it (Khata entries, supplier payments, orders).
* Profit uses the cost price recorded on each sale line at the time of the bill, and
  reports how many lines had no cost price, so an estimate is never presented as exact.
"""

from __future__ import annotations

import json
import sqlite3
from datetime import date, datetime, timedelta, timezone
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from .store import Store, StoreError

PAYMENT_MODES = ("cash", "upi", "credit")
IST_OFFSET_MINUTES = 330

SCHEMA = """
CREATE TABLE IF NOT EXISTS product_prices (
    product_id   INTEGER PRIMARY KEY REFERENCES products(id) ON DELETE CASCADE,
    price_paise  INTEGER NOT NULL CHECK (price_paise >= 0)
);
CREATE TABLE IF NOT EXISTS product_costs (
    product_id   INTEGER PRIMARY KEY REFERENCES products(id) ON DELETE CASCADE,
    cost_paise   INTEGER NOT NULL CHECK (cost_paise >= 0)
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
CREATE TABLE IF NOT EXISTS supplier_payments (
    id              INTEGER PRIMARY KEY,
    distributor_id  INTEGER NOT NULL REFERENCES distributors(id),
    amount_paise    INTEGER NOT NULL CHECK (amount_paise > 0),
    note            TEXT,
    created_at      TEXT DEFAULT CURRENT_TIMESTAMP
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


def _today_ist() -> date:
    return (datetime.now(timezone.utc) + timedelta(minutes=IST_OFFSET_MINUTES)).date()


def _add_column_if_missing(conn, table: str, column: str, definition: str) -> None:
    """Older databases were made before this column existed; add it once."""
    names = {row[1] for row in conn.execute(f"PRAGMA table_info({table})")}
    if column not in names:
        conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {definition}")


class Business:
    def __init__(self, store: Store) -> None:
        self.store = store
        self.conn = store.conn
        with store.lock:
            self.conn.executescript(SCHEMA)
            _add_column_if_missing(self.conn, "sales", "voided_at", "TEXT")
            _add_column_if_missing(self.conn, "khata_entries", "voided", "INTEGER NOT NULL DEFAULT 0")
            self.conn.commit()

    # ------------------------------------------------------- product settings
    def _product_row(self, product: str) -> sqlite3.Row:
        row = self.store._product(product)
        if row is None:
            raise StoreError(f"{product} is not in the catalogue")
        return row

    def set_price(self, product: str, price: float) -> dict[str, Any]:
        with self.store.lock:
            row = self._product_row(product)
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

    def set_cost(self, product: str, cost: float) -> dict[str, Any]:
        with self.store.lock:
            row = self._product_row(product)
            paise = to_paise(cost)
            if paise < 0:
                raise StoreError("Cost cannot be negative")
            with self.conn:
                self.conn.execute(
                    "INSERT INTO product_costs (product_id, cost_paise) VALUES (?, ?) "
                    "ON CONFLICT(product_id) DO UPDATE SET cost_paise = excluded.cost_paise",
                    (row["id"], paise),
                )
            return {"product": row["name"], "cost_paise": paise}

    def prices(self) -> list[dict[str, Any]]:
        with self.store.lock:
            rows = self.conn.execute(
                "SELECT p.name AS product, p.unit, pp.price_paise, pc.cost_paise FROM products p "
                "LEFT JOIN product_prices pp ON pp.product_id = p.id "
                "LEFT JOIN product_costs pc ON pc.product_id = p.id ORDER BY p.name"
            ).fetchall()
            return [dict(r) for r in rows]

    def set_unit_conversion(self, product: str, from_unit: str, factor: float) -> dict[str, Any]:
        """Say how many of the product's own unit one `from_unit` makes (1 bag = 25 kg)."""
        with self.store.lock:
            row = self._product_row(product)
            unit = (from_unit or "").strip().casefold()
            if not unit:
                raise StoreError("Unit cannot be empty")
            if unit == row["unit"].casefold():
                raise StoreError(f"{unit} is already the unit of {row['name']}")
            if factor <= 0:
                raise StoreError("Conversion must be more than zero")
            with self.conn:
                self.conn.execute(
                    "INSERT INTO unit_conversions (product_id, from_unit, factor) VALUES (?, ?, ?) "
                    "ON CONFLICT(product_id, from_unit) DO UPDATE SET factor = excluded.factor",
                    (row["id"], unit, float(factor)),
                )
            return {"product": row["name"], "from_unit": unit, "factor": float(factor),
                    "base_unit": row["unit"]}

    def unit_conversions(self) -> list[dict[str, Any]]:
        with self.store.lock:
            rows = self.conn.execute(
                "SELECT p.name AS product, p.unit AS base_unit, u.from_unit, u.factor "
                "FROM unit_conversions u JOIN products p ON p.id = u.product_id "
                "ORDER BY p.name, u.from_unit"
            ).fetchall()
            return [dict(r) for r in rows]

    def set_expiry(self, product: str, expires_on: str) -> dict[str, Any]:
        """Record the earliest expiry date of the product's current stock."""
        with self.store.lock:
            row = self._product_row(product)
            try:
                day = date.fromisoformat(expires_on)
            except (TypeError, ValueError) as exc:
                raise StoreError("Expiry must be a date like 2026-12-31") from exc
            with self.conn:
                self.conn.execute(
                    "INSERT INTO product_expiry (product_id, expires_on) VALUES (?, ?) "
                    "ON CONFLICT(product_id) DO UPDATE SET expires_on = excluded.expires_on",
                    (row["id"], day.isoformat()),
                )
            return {"product": row["name"], "expires_on": day.isoformat()}

    def expiring(self, days: int = 7, today: str | None = None) -> list[dict[str, Any]]:
        """Products whose stock expires within `days` days, including already expired ones."""
        start = date.fromisoformat(today) if today else _today_ist()
        limit = (start + timedelta(days=days)).isoformat()
        with self.store.lock:
            rows = self.conn.execute(
                "SELECT p.name AS product, p.unit, p.quantity, e.expires_on FROM product_expiry e "
                "JOIN products p ON p.id = e.product_id "
                "WHERE p.quantity > 0 AND e.expires_on <= ? ORDER BY e.expires_on",
                (limit,),
            ).fetchall()
            return [dict(r, status="expired" if r["expires_on"] < start.isoformat() else "soon")
                    for r in rows]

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
            "ELSE -amount_paise END), 0) FROM khata_entries WHERE customer_id = ? AND voided = 0",
            (customer_id,),
        ).fetchone()[0])

    def statement(self, customer_id: int) -> dict[str, Any]:
        with self.store.lock:
            customer = dict(self._customer(customer_id))
            rows = self.conn.execute(
                "SELECT id, kind, amount_paise, sale_id, note, created_at, voided FROM khata_entries "
                "WHERE customer_id = ? ORDER BY id",
                (customer_id,),
            ).fetchall()
            running = 0
            entries = []
            for row in rows:
                if not row["voided"]:
                    running += row["amount_paise"] if row["kind"] == "credit" else -row["amount_paise"]
                entries.append({**dict(row), "running_balance_paise": running})
            return {"customer": customer, "balance_paise": running, "entries": entries}

    # ------------------------------------------------------------------ bills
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
                product = self._product_row(line["product"])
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
                cost = self.conn.execute(
                    "SELECT cost_paise FROM product_costs WHERE product_id = ?", (product["id"],)
                ).fetchone()
                cost_paise = cost["cost_paise"] if cost is not None else None
                priced.append({
                    "product": product["name"],
                    "unit": product["unit"],
                    "qty": qty,
                    "unit_price_paise": unit_paise,
                    "line_paise": _times_paise(qty, unit_paise),
                    "cost_paise": cost_paise,  # None when no cost price is set yet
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

    # ---------------------------------------------------------- suppliers (dues)
    def _cost_for(self, product_name: str) -> int | None:
        row = self.store._product(product_name)
        if row is None:
            return None
        cost = self.conn.execute(
            "SELECT cost_paise FROM product_costs WHERE product_id = ?", (row["id"],)
        ).fetchone()
        return cost["cost_paise"] if cost is not None else None

    def _due(self, distributor_id: int) -> tuple[int, int, int]:
        """(ordered at cost, paid so far, items with no cost price). Due = ordered - paid."""
        ordered = 0
        unknown = 0
        for order in self.conn.execute(
            "SELECT items FROM orders WHERE distributor_id = ?", (distributor_id,)
        ).fetchall():
            for item in json.loads(order["items"]):
                cost = self._cost_for(item["product"])
                if cost is None:
                    unknown += 1
                else:
                    ordered += _times_paise(item["qty"], cost)
        paid = int(self.conn.execute(
            "SELECT COALESCE(SUM(amount_paise), 0) FROM supplier_payments WHERE distributor_id = ?",
            (distributor_id,),
        ).fetchone()[0])
        return ordered, paid, unknown

    def supplier_summary(self) -> list[dict[str, Any]]:
        with self.store.lock:
            result = []
            for dist in self.conn.execute("SELECT id, name FROM distributors ORDER BY name").fetchall():
                ordered, paid, unknown = self._due(dist["id"])
                result.append({
                    "distributor_id": dist["id"],
                    "name": dist["name"],
                    "ordered_paise": ordered,
                    "paid_paise": paid,
                    "due_paise": ordered - paid,
                    "items_without_cost": unknown,  # due is understated by these items
                })
            return result

    def propose_supplier_payment(self, distributor_id: int, amount: float,
                                 note: str | None = None) -> dict[str, Any]:
        with self.store.lock:
            dist = self.conn.execute("SELECT * FROM distributors WHERE id = ?", (distributor_id,)).fetchone()
            if dist is None:
                raise StoreError("No such distributor")
            paise = to_paise(amount)
            if paise <= 0:
                raise StoreError("Payment must be more than zero")
            ordered, paid, unknown = self._due(distributor_id)
            due = ordered - paid
            if paise > due:
                hint = " Some items have no cost price, so this may be understated." if unknown else ""
                raise StoreError(f"{dist['name']} is owed only {money(due)}.{hint}")
            preview = (f"Pay {dist['name']}: {money(paise)}. Due now {money(due)}, "
                       f"after {money(due - paise)}.")
            payload = {"distributor_id": distributor_id, "amount_paise": paise, "note": note}
            return self.store._propose("supplier_payment", payload, preview)

    # ---------------------------------------------------------------- confirm
    def confirm(self, action_id: int) -> dict[str, Any]:
        """Confirm a bill, Khata payment or supplier payment.
        Plain stock actions still go through Store.confirm_action."""
        with self.store.lock:
            action = self.store._open_action(action_id)
            handlers = {
                "bill": self._apply_bill,
                "khata_payment": self._apply_payment,
                "supplier_payment": self._apply_supplier_payment,
                "void_sale": self._apply_void_sale,
                "void_khata_payment": self._apply_void_khata_payment,
            }
            handler = handlers.get(action["kind"])
            if handler is None:
                raise StoreError("This is not a sales, Khata or supplier action")
            try:
                with self.conn:  # one transaction: all of it or none of it
                    result = handler(action["payload"])
                    self.conn.execute(
                        "UPDATE pending_actions SET status = 'confirmed' WHERE id = ?",
                        (action_id,))
            except sqlite3.IntegrityError as exc:
                raise StoreError(f"Could not save: {exc}") from exc
            return {"action": self.store.get_action(action_id), "result": result}

    def propose_void_sale(self, sale_id: int) -> dict[str, Any]:
        """Propose voiding a sale. Stock goes back and its Khata credit is removed on confirm."""
        with self.store.lock:
            row = self.conn.execute("SELECT * FROM sales WHERE id = ?", (sale_id,)).fetchone()
            if row is None:
                raise StoreError("No such sale")
            if row["voided_at"] is not None:
                raise StoreError("This sale is already void")
            items = json.loads(row["items"])
            owed = int(self.conn.execute(
                "SELECT COALESCE(SUM(amount_paise), 0) FROM khata_entries "
                "WHERE sale_id = ? AND kind = 'credit' AND voided = 0",
                (sale_id,),
            ).fetchone()[0])
            items_text = "; ".join(f"{item['qty']:g} {item['unit']} {item['product']}" for item in items)
            preview = (f"Void sale #{sale_id}: {items_text}. Total {money(row['total_paise'])}. "
                       f"Stock goes back. Khata credit removed: {money(owed)}. "
                       f"Cash or UPI already received is not refunded here.")
            payload = {"sale_id": sale_id, "lines": items}
            return self.store._propose("void_sale", payload, preview)

    def _apply_void_sale(self, payload: dict[str, Any]) -> dict[str, Any]:
        sale_id = payload["sale_id"]
        row = self.conn.execute("SELECT voided_at FROM sales WHERE id = ?", (sale_id,)).fetchone()
        if row is None or row["voided_at"] is not None:
            raise StoreError("This sale is already void")
        for line in payload["lines"]:
            self.store._move_stock(line["product"], line["qty"], f"void sale #{sale_id}")
        self.conn.execute("UPDATE sales SET voided_at = CURRENT_TIMESTAMP WHERE id = ?", (sale_id,))
        self.conn.execute(
            "UPDATE khata_entries SET voided = 1 WHERE sale_id = ? AND kind = 'credit'", (sale_id,))
        return {"sale_id": sale_id, "voided": True}

    def propose_void_khata_payment(self, entry_id: int) -> dict[str, Any]:
        """Propose undoing a Khata payment. The customer owes that amount again on confirm."""
        with self.store.lock:
            row = self.conn.execute("SELECT * FROM khata_entries WHERE id = ?", (entry_id,)).fetchone()
            if row is None:
                raise StoreError("No such Khata entry")
            if row["kind"] != "payment":
                raise StoreError("Only a Khata payment can be voided here. Void the sale for a credit bill.")
            if row["voided"]:
                raise StoreError("This Khata payment is already void")
            customer = dict(self._customer(row["customer_id"]))
            owed = self.balance_paise(row["customer_id"])
            preview = (f"Void Khata payment #{entry_id} from {customer['name']}: {money(row['amount_paise'])}. "
                       f"Owed now {money(owed)}, after {money(owed + row['amount_paise'])}.")
            payload = {"entry_id": entry_id}
            return self.store._propose("void_khata_payment", payload, preview)

    def _apply_void_khata_payment(self, payload: dict[str, Any]) -> dict[str, Any]:
        entry_id = payload["entry_id"]
        row = self.conn.execute("SELECT * FROM khata_entries WHERE id = ?", (entry_id,)).fetchone()
        if row is None or row["kind"] != "payment" or row["voided"]:
            raise StoreError("This Khata payment cannot be voided")
        self.conn.execute("UPDATE khata_entries SET voided = 1 WHERE id = ?", (entry_id,))
        return {"entry_id": entry_id, "owed_paise": self.balance_paise(row["customer_id"])}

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

    def _apply_supplier_payment(self, payload: dict[str, Any]) -> dict[str, Any]:
        distributor_id = payload["distributor_id"]
        ordered, paid, _ = self._due(distributor_id)
        due = ordered - paid
        if payload["amount_paise"] > due:
            raise StoreError(f"Only {money(due)} is due now")
        self.conn.execute(
            "INSERT INTO supplier_payments (distributor_id, amount_paise, note) VALUES (?, ?, ?)",
            (distributor_id, payload["amount_paise"], payload.get("note")),
        )
        return {"due_paise": due - payload["amount_paise"]}

    # ---------------------------------------------------------------- reports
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

    def _day_sales(self, day: str, offset_minutes: int = IST_OFFSET_MINUTES) -> list[sqlite3.Row]:
        return self.conn.execute(
            "SELECT * FROM sales WHERE voided_at IS NULL AND date(created_at, ?) = ?",
            (f"{offset_minutes:+d} minutes", day),
        ).fetchall()

    def day_summary(self, day: str | None = None) -> dict[str, Any]:
        """Sales for one local day (India time unless a day is given)."""
        day = day or _today_ist().isoformat()
        with self.store.lock:
            rows = self._day_sales(day)
            by_mode = {mode: 0 for mode in PAYMENT_MODES}
            for row in rows:
                by_mode[row["payment_mode"]] += row["total_paise"]
            return {
                "day": day,
                "bills": len(rows),
                "total_paise": sum(row["total_paise"] for row in rows),
                "discount_paise": sum(row["discount_paise"] for row in rows),
                "by_mode_paise": by_mode,
                "outstanding_credit_paise": self.outstanding_paise(),
            }

    def profit_report(self, day: str | None = None) -> dict[str, Any]:
        """Gross profit for one day: revenue minus the cost price recorded on each line."""
        day = day or _today_ist().isoformat()
        with self.store.lock:
            revenue = 0
            cost = 0
            missing = 0
            for row in self._day_sales(day):
                revenue += row["total_paise"]
                for line in json.loads(row["items"]):
                    if line.get("cost_paise") is None:
                        missing += 1
                    else:
                        cost += _times_paise(line["qty"], line["cost_paise"])
            return {
                "day": day,
                "revenue_paise": revenue,
                "cost_paise": cost,
                "gross_profit_paise": revenue - cost,
                "lines_without_cost": missing,
                "estimated": missing > 0,
            }

    def _since(self, days: int) -> str:
        return (datetime.now(timezone.utc) - timedelta(days=days)).strftime("%Y-%m-%d %H:%M:%S")

    def top_products(self, days: int = 30, limit: int = 10) -> list[dict[str, Any]]:
        """Best sellers by revenue over the last `days` days."""
        with self.store.lock:
            totals: dict[str, dict[str, Any]] = {}
            rows = self.conn.execute(
                "SELECT items FROM sales WHERE voided_at IS NULL AND created_at >= ?", (self._since(days),)
            ).fetchall()
            for row in rows:
                for line in json.loads(row["items"]):
                    entry = totals.setdefault(line["product"], {
                        "product": line["product"], "unit": line["unit"],
                        "qty": 0, "revenue_paise": 0})
                    entry["qty"] += line["qty"]
                    entry["revenue_paise"] += line["line_paise"]
            ranked = sorted(totals.values(), key=lambda e: e["revenue_paise"], reverse=True)
            return ranked[:limit]

    def slow_moving(self, days: int = 30) -> list[dict[str, Any]]:
        """Products with stock on hand that did not sell in the last `days` days."""
        with self.store.lock:
            sold = {line["product"] for row in self.conn.execute(
                "SELECT items FROM sales WHERE voided_at IS NULL AND created_at >= ?", (self._since(days),)).fetchall()
                for line in json.loads(row["items"])}
            return [dict(r) for r in self.conn.execute(
                "SELECT name AS product, unit, quantity FROM products WHERE quantity > 0 "
                "ORDER BY name").fetchall() if r["product"] not in sold]