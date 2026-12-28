"""SQLite-backed inventory service.

Rules this module enforces:
* Stock, sales and orders change only through a pending action that the user
  has confirmed (`confirm_action`). Proposing never touches stock.
* Every stock change writes a row to `stock_movements`.
* Stock never goes below zero; a sale larger than stock is rejected.
* Each confirmed change runs in one transaction, so a failure leaves no partial update.
"""

from __future__ import annotations

import json
import sqlite3
from threading import RLock
from typing import Any

from .lang import PROMPTS
from .parser import ParseResult

SCHEMA = """
CREATE TABLE IF NOT EXISTS distributors (
    id            INTEGER PRIMARY KEY,
    name          TEXT UNIQUE NOT NULL,
    phone         TEXT,
    payment_terms TEXT
);
CREATE TABLE IF NOT EXISTS product_categories (
    id            INTEGER PRIMARY KEY,
    name          TEXT UNIQUE NOT NULL,
    distributor_id INTEGER REFERENCES distributors(id)
);
CREATE TABLE IF NOT EXISTS products (
    id            INTEGER PRIMARY KEY,
    name          TEXT UNIQUE NOT NULL,
    unit          TEXT NOT NULL DEFAULT 'piece',
    quantity      REAL NOT NULL DEFAULT 0 CHECK (quantity >= 0),
    reorder_level REAL NOT NULL DEFAULT 0,
    distributor_id INTEGER REFERENCES distributors(id),
    category_id   INTEGER REFERENCES product_categories(id)
);
CREATE TABLE IF NOT EXISTS product_distributors (
    product_id    INTEGER NOT NULL REFERENCES products(id) ON DELETE CASCADE,
    distributor_id INTEGER NOT NULL REFERENCES distributors(id) ON DELETE CASCADE,
    PRIMARY KEY (product_id, distributor_id)
);
CREATE TABLE IF NOT EXISTS pending_actions (
    id         INTEGER PRIMARY KEY,
    kind       TEXT NOT NULL,
    payload    TEXT NOT NULL,
    preview    TEXT NOT NULL,
    status     TEXT NOT NULL DEFAULT 'pending',
    created_at TEXT DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS reminders (
    id         INTEGER PRIMARY KEY,
    text       TEXT NOT NULL,
    due_on     TEXT NOT NULL,
    status     TEXT NOT NULL DEFAULT 'open',
    created_at TEXT DEFAULT CURRENT_TIMESTAMP,
    done_at    TEXT
);
CREATE TABLE IF NOT EXISTS stock_movements (
    id         INTEGER PRIMARY KEY,
    product_id INTEGER NOT NULL REFERENCES products(id),
    change     REAL NOT NULL,
    reason     TEXT NOT NULL,
    created_at TEXT DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS orders (
    id             INTEGER PRIMARY KEY,
    distributor_id INTEGER REFERENCES distributors(id),
    status         TEXT NOT NULL DEFAULT 'placed',
    items          TEXT NOT NULL,
    created_at     TEXT DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS product_aliases (
    alias      TEXT PRIMARY KEY,
    product_id INTEGER NOT NULL REFERENCES products(id) ON DELETE CASCADE
);
CREATE TABLE IF NOT EXISTS unit_conversions (
    product_id INTEGER NOT NULL REFERENCES products(id) ON DELETE CASCADE,
    from_unit  TEXT NOT NULL,
    factor     REAL NOT NULL CHECK (factor > 0),
    PRIMARY KEY (product_id, from_unit)
);
CREATE TABLE IF NOT EXISTS product_expiry (
    product_id INTEGER PRIMARY KEY REFERENCES products(id) ON DELETE CASCADE,
    expires_on TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS workflow_progress (
    user_id    TEXT NOT NULL,
    step       TEXT NOT NULL,
    data       TEXT NOT NULL,
    updated_at TEXT DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (user_id, step)
);
"""

STEPS = ["check_stock", "add_stock", "generate_orders", "receive_stock", "record_sales"]


QTY_DECIMALS = 6


def round_qty(value: float) -> float:
    """Round a quantity to 6 decimal places. Stops float residue such as 0.3 - 0.1 - 0.2
    (= -2.7e-17) from rejecting a sale of exactly the stock on hand."""
    return round(float(value), QTY_DECIMALS)


class StoreError(Exception):
    """A user-facing rule was broken. The message is safe to show or speak."""


class Store:
    def __init__(self, path: str = ":memory:") -> None:
        self.lock = RLock()
        self.conn = sqlite3.connect(path, check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA foreign_keys = ON")
        self.conn.executescript(SCHEMA)
        self._migrate()
        self.conn.commit()

    def _migrate(self) -> None:
        columns = {
            row["name"] for row in self.conn.execute("PRAGMA table_info(products)")
        }
        if "category_id" not in columns:
            self.conn.execute(
                "ALTER TABLE products ADD COLUMN category_id "
                "INTEGER REFERENCES product_categories(id)"
            )
        self.conn.execute(
            "INSERT OR IGNORE INTO product_distributors (product_id, distributor_id) "
            "SELECT id, distributor_id FROM products WHERE distributor_id IS NOT NULL"
        )
        # Orders were once stored as 'sent', which suggested they had been sent to the
        # distributor. Nothing is sent from here, so the status is now 'placed'.
        self.conn.execute("UPDATE orders SET status = 'placed' WHERE status = 'sent'")

    # ------------------------------------------------------------------ catalogue
    def add_distributor(self, name: str, phone: str | None = None,
                        payment_terms: str | None = None) -> int:
        with self.conn:
            cur = self.conn.execute(
                "INSERT INTO distributors (name, phone, payment_terms) VALUES (?, ?, ?)",
                (name, phone, payment_terms))
        return int(cur.lastrowid)

    def add_category(self, name: str, distributor_id: int | None = None) -> int:
        if distributor_id is not None and not self.conn.execute(
            "SELECT 1 FROM distributors WHERE id = ?", (distributor_id,)
        ).fetchone():
            raise StoreError("No such distributor")
        with self.conn:
            cur = self.conn.execute(
                "INSERT INTO product_categories (name, distributor_id) VALUES (?, ?)",
                (name, distributor_id),
            )
        return int(cur.lastrowid)

    def update_category(self, category_id: int, name: str,
                        distributor_id: int | None) -> dict[str, Any]:
        if not self.conn.execute(
            "SELECT 1 FROM product_categories WHERE id = ?", (category_id,)
        ).fetchone():
            raise StoreError("No such category")
        if distributor_id is not None and not self.conn.execute(
            "SELECT 1 FROM distributors WHERE id = ?", (distributor_id,)
        ).fetchone():
            raise StoreError("No such distributor")
        with self.conn:
            self.conn.execute(
                "UPDATE product_categories SET name = ?, distributor_id = ? WHERE id = ?",
                (name, distributor_id, category_id),
            )
        return self.category(category_id)

    def category(self, category_id: int) -> dict[str, Any]:
        row = self.conn.execute(
            "SELECT c.*, d.name AS distributor_name FROM product_categories c "
            "LEFT JOIN distributors d ON d.id = c.distributor_id WHERE c.id = ?",
            (category_id,),
        ).fetchone()
        if row is None:
            raise StoreError("No such category")
        return dict(row)

    def categories(self) -> list[dict[str, Any]]:
        rows = self.conn.execute(
            "SELECT c.*, d.name AS distributor_name, COUNT(p.id) AS product_count "
            "FROM product_categories c "
            "LEFT JOIN distributors d ON d.id = c.distributor_id "
            "LEFT JOIN products p ON p.category_id = c.id "
            "GROUP BY c.id ORDER BY c.name"
        ).fetchall()
        return [dict(row) for row in rows]

    def add_product(self, name: str, unit: str = "piece", quantity: float = 0,
                    reorder_level: float = 0, distributor_id: int | None = None,
                    category_id: int | None = None,
                    distributor_ids: list[int] | None = None) -> int:
        if category_id is not None and not self.conn.execute(
            "SELECT 1 FROM product_categories WHERE id = ?", (category_id,)
        ).fetchone():
            raise StoreError("No such category")
        supplier_ids = set(distributor_ids or [])
        if distributor_id is not None:
            supplier_ids.add(distributor_id)
        for supplier_id in supplier_ids:
            if not self.conn.execute(
                "SELECT 1 FROM distributors WHERE id = ?", (supplier_id,)
            ).fetchone():
                raise StoreError("No such distributor")
        with self.conn:
            cur = self.conn.execute(
                "INSERT INTO products "
                "(name, unit, quantity, reorder_level, distributor_id, category_id) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (name, unit, quantity, reorder_level, distributor_id, category_id),
            )
            self.conn.executemany(
                "INSERT INTO product_distributors (product_id, distributor_id) VALUES (?, ?)",
                [(int(cur.lastrowid), supplier_id) for supplier_id in supplier_ids],
            )
        return int(cur.lastrowid)

    def _exact_product(self, name: str) -> sqlite3.Row | None:
        return self.conn.execute(
            "SELECT p.*, c.distributor_id AS category_distributor_id "
            "FROM products p LEFT JOIN product_categories c ON c.id = p.category_id "
            "WHERE p.name = ?",
            (name,),
        ).fetchone()

    def _product(self, name: str) -> sqlite3.Row | None:
        """Find a product by its name, or by one of its aliases (case-insensitive)."""
        row = self._exact_product(name)
        if row is None:
            row = self.conn.execute(
                "SELECT p.*, c.distributor_id AS category_distributor_id "
                "FROM product_aliases a JOIN products p ON p.id = a.product_id "
                "LEFT JOIN product_categories c ON c.id = p.category_id "
                "WHERE a.alias = ?",
                (name.casefold(),),
            ).fetchone()
        return row

    def canonical_name(self, name: str) -> str | None:
        """The catalogue name for a product name or alias, or None if unknown."""
        row = self._product(name)
        return row["name"] if row is not None else None

    def add_alias(self, alias: str, product: str) -> dict[str, Any]:
        alias = alias.strip()
        if not alias:
            raise StoreError("Alias cannot be empty")
        row = self._exact_product(product)
        if row is None:
            raise StoreError(f"{product} is not in the catalogue")
        if self._exact_product(alias) is not None:
            raise StoreError(f"{alias} is already a product name")
        with self.conn:
            self.conn.execute(
                "INSERT INTO product_aliases (alias, product_id) VALUES (?, ?) "
                "ON CONFLICT(alias) DO UPDATE SET product_id = excluded.product_id",
                (alias.casefold(), row["id"]),
            )
        return {"alias": alias.casefold(), "product": row["name"]}

    def aliases(self) -> list[dict[str, Any]]:
        rows = self.conn.execute(
            "SELECT a.alias, p.name AS product FROM product_aliases a "
            "JOIN products p ON p.id = a.product_id ORDER BY a.alias"
        ).fetchall()
        return [dict(r) for r in rows]

    def to_base_quantity(self, name: str, qty: float, unit: str | None) -> tuple[float, str | None]:
        """Convert a quantity in a configured unit (e.g. bag -> kg) to the product's own unit.
        Units with no conversion are returned unchanged."""
        row = self._product(name)
        if row is None or not unit or unit == row["unit"]:
            return qty, unit
        conv = self.conn.execute(
            "SELECT factor FROM unit_conversions WHERE product_id = ? AND from_unit = ?",
            (row["id"], unit.casefold()),
        ).fetchone()
        if conv is None:
            return qty, unit
        return round_qty(qty * conv["factor"]), row["unit"]

    def check_stock(self, name: str) -> dict[str, Any]:
        row = self._product(name)
        if row is None:
            raise StoreError(f"{name} is not in the catalogue")
        return {"product": row["name"], "quantity": row["quantity"], "unit": row["unit"],
                "status": _status(row)}

    def low_stock(self) -> list[dict[str, Any]]:
        rows = self.conn.execute(
            "SELECT * FROM products WHERE quantity <= reorder_level ORDER BY name").fetchall()
        return [dict(r, status=_status(r)) for r in rows]

    def stock_report(self) -> list[dict[str, Any]]:
        """One row per product, shaped for a bar chart (quantity vs reorder level)."""
        rows = self.conn.execute("SELECT * FROM products ORDER BY name").fetchall()
        return [{"product": r["name"], "quantity": r["quantity"],
                 "reorder_level": r["reorder_level"], "unit": r["unit"],
                 "status": _status(r)} for r in rows]

    def stock_history(self, limit: int = 100) -> list[dict[str, Any]]:
        """Return recent movements with the stock before and after each change."""
        current = {
            row["id"]: row["quantity"]
            for row in self.conn.execute("SELECT id, quantity FROM products")
        }
        rows = self.conn.execute(
            "SELECT m.id, m.product_id, p.name AS product, p.unit, m.change, "
            "m.reason, m.created_at FROM stock_movements m "
            "JOIN products p ON p.id = m.product_id ORDER BY m.id DESC"
        ).fetchall()
        history = []
        for row in rows:
            after = current[row["product_id"]]
            before = after - row["change"]
            history.append({
                "product": row["product"],
                "unit": row["unit"],
                "change": row["change"],
                "reason": row["reason"],
                "created_at": row["created_at"],
                "previous_quantity": before,
                "quantity": after,
            })
            current[row["product_id"]] = before
        return history[:limit]

    def propose_stock_adjustment(self, product: str, quantity: float,
                                 direction: str, language: str) -> dict[str, Any]:
        row = self._product(product)
        if row is None:
            raise StoreError(f"{product} is not in the catalogue")
        kind = "add" if direction == "add" else "sale"
        item = {"product": row["name"], "qty": quantity, "unit": row["unit"]}
        preview = PROMPTS[language]["confirm"].format(summary=_summary(kind, [item]))
        action = self._propose(kind, {"items": [item], "language": language}, preview)
        return {"status": "awaiting_confirmation", "action": action}

    def distributors(self) -> list[dict[str, Any]]:
        rows = self.conn.execute("SELECT * FROM distributors ORDER BY name").fetchall()
        return [dict(r) for r in rows]

    def products(self) -> list[dict[str, Any]]:
        rows = self.conn.execute(
            "SELECT p.*, d.name AS distributor_name, c.name AS category_name, "
            "c.distributor_id AS category_distributor_id, "
            "cd.name AS category_distributor_name, "
            "GROUP_CONCAT(pd.distributor_id) AS explicit_distributor_ids "
            "FROM products p LEFT JOIN distributors d ON d.id = p.distributor_id "
            "LEFT JOIN product_categories c ON c.id = p.category_id "
            "LEFT JOIN distributors cd ON cd.id = c.distributor_id "
            "LEFT JOIN product_distributors pd ON pd.product_id = p.id "
            "GROUP BY p.id "
            "ORDER BY p.name"
        ).fetchall()
        products = []
        for row in rows:
            product = dict(row)
            raw_ids = product.pop("explicit_distributor_ids")
            product["distributor_ids"] = (
                [int(value) for value in raw_ids.split(",")] if raw_ids else []
            )
            product["effective_distributor_id"] = (
                product["distributor_id"] or product["category_distributor_id"]
            )
            product["effective_distributor_name"] = (
                product["distributor_name"] or product["category_distributor_name"]
            )
            products.append(product)
        return products

    def product_names(self) -> list[str]:
        """Names the voice parser should recognise: product names plus their aliases."""
        rows = self.conn.execute("SELECT name FROM products ORDER BY name").fetchall()
        aliases = self.conn.execute("SELECT alias FROM product_aliases ORDER BY alias").fetchall()
        return [row["name"] for row in rows] + [row["alias"] for row in aliases]

    def update_product(self, product_id: int, reorder_level: float,
                       distributor_id: int | None, category_id: int | None = None,
                       distributor_ids: list[int] | None = None) -> dict[str, Any]:
        row = self.conn.execute("SELECT id FROM products WHERE id = ?", (product_id,)).fetchone()
        if row is None:
            raise StoreError("No such product")
        if category_id is not None and not self.conn.execute(
            "SELECT 1 FROM product_categories WHERE id = ?", (category_id,)
        ).fetchone():
            raise StoreError("No such category")
        if distributor_id is not None:
            dist = self.conn.execute(
                "SELECT id FROM distributors WHERE id = ?", (distributor_id,)
            ).fetchone()
            if dist is None:
                raise StoreError("No such distributor")
        supplier_ids = (
            set(distributor_ids)
            if distributor_ids is not None
            else {
                row["distributor_id"]
                for row in self.conn.execute(
                    "SELECT distributor_id FROM product_distributors WHERE product_id = ?",
                    (product_id,),
                )
            }
        )
        if distributor_id is not None:
            supplier_ids.add(distributor_id)
        for supplier_id in supplier_ids:
            if not self.conn.execute(
                "SELECT 1 FROM distributors WHERE id = ?", (supplier_id,)
            ).fetchone():
                raise StoreError("No such distributor")
        with self.conn:
            self.conn.execute(
                "UPDATE products SET reorder_level = ?, distributor_id = ?, "
                "category_id = ? WHERE id = ?",
                (reorder_level, distributor_id, category_id, product_id),
            )
            self.conn.execute(
                "DELETE FROM product_distributors WHERE product_id = ?", (product_id,)
            )
            self.conn.executemany(
                "INSERT INTO product_distributors (product_id, distributor_id) "
                "VALUES (?, ?)",
                [(product_id, supplier_id) for supplier_id in supplier_ids],
            )
        return next(product for product in self.products() if product["id"] == product_id)

    # ------------------------------------------------------------ pending actions
    def propose_from_parse(self, parsed: ParseResult) -> dict[str, Any]:
        """Turn a parse into an answer, a question, or a pending action to confirm."""
        prompts = PROMPTS[parsed.language]
        if parsed.question:
            return {"status": "needs_verification", "question": parsed.question,
                    "intent": parsed.intent, "choices": _quantity_choices(parsed)}

        if parsed.intent == "order" and not parsed.items:
            action = self.suggest_orders(parsed.language)
            return {
                "status": "awaiting_confirmation" if action else "nothing_low",
                "action": action,
                "language": parsed.language,
            }

        if parsed.intent == "check":
            answers = (
                [self.check_stock(item.product) for item in parsed.items]
                if parsed.items else self.stock_report()
            )
            return {"status": "answer", "intent": "check", "answers": answers,
                    "language": parsed.language}

        items = []
        for i in parsed.items:
            name = self.canonical_name(i.product) or i.product
            qty, unit = self.to_base_quantity(name, i.qty, i.unit)
            items.append({"product": name, "qty": qty, "unit": unit})
        known = {row["name"].casefold()
                 for row in self.conn.execute("SELECT name FROM products")}
        for item in items:
            item["is_new"] = item["product"].casefold() not in known
        new_names = [item["product"] for item in items if item["is_new"]]
        if parsed.intent == "receive":
            items = self._match_received_items(items)
            summary = "; ".join(
                prompts["receive_preview"].format(
                    ordered=_quantity_text(item["ordered"])
                    if item["ordered"] is not None else prompts["unmatched"],
                    received=_quantity_text(item["received"]),
                    short=_quantity_text(item["short"]),
                    product=item["product"],
                ) for item in items
            )
        else:
            summary = _summary(parsed.intent, items)
        if new_names:
            # A product not yet in the catalogue is created only on confirm; say so first.
            flag = "; ".join(prompts["new_product"].format(product=name) for name in new_names)
            summary = f"{flag}. {summary}"
        preview = prompts["confirm"].format(summary=summary)
        action = self._propose(parsed.intent,
                               {"items": items, "language": parsed.language}, preview)
        return {"status": "awaiting_confirmation", "action": action}

    def _propose(self, kind: str, payload: dict[str, Any], preview: str) -> dict[str, Any]:
        with self.conn:
            cur = self.conn.execute(
                "INSERT INTO pending_actions (kind, payload, preview) VALUES (?, ?, ?)",
                (kind, json.dumps(payload), preview))
        return self.get_action(int(cur.lastrowid))

    def get_action(self, action_id: int) -> dict[str, Any]:
        row = self.conn.execute(
            "SELECT * FROM pending_actions WHERE id = ?", (action_id,)).fetchone()
        if row is None:
            raise StoreError("No such pending action")
        action = dict(row)
        action["payload"] = json.loads(action["payload"])
        return action

    def _open_action(self, action_id: int) -> dict[str, Any]:
        action = self.get_action(action_id)
        if action["status"] != "pending":
            raise StoreError(f"This action is already {action['status']}")
        return action

    def edit_action(self, action_id: int, item_index: int, qty: float) -> dict[str, Any]:
        """Change one item's quantity before confirming. Re-builds the preview."""
        if qty <= 0:
            raise StoreError("Quantity must be more than zero")
        action = self._open_action(action_id)
        items = action["payload"]["items"]
        if not 0 <= item_index < len(items):
            raise StoreError("No such item")
        items[item_index]["qty"] = qty
        language = _language_for(action)
        preview = PROMPTS[language]["confirm"].format(
            summary=_summary(action["kind"], items))
        with self.conn:
            self.conn.execute(
                "UPDATE pending_actions SET payload = ?, preview = ? WHERE id = ?",
                (json.dumps(action["payload"]), preview, action_id))
        return self.get_action(action_id)

    def cancel_action(self, action_id: int) -> dict[str, Any]:
        self._open_action(action_id)
        with self.conn:
            self.conn.execute(
                "UPDATE pending_actions SET status = 'cancelled' WHERE id = ?", (action_id,))
        return self.get_action(action_id)

    def confirm_action(self, action_id: int) -> dict[str, Any]:
        action = self._open_action(action_id)
        handlers = {"add": self._apply_stock_in, "receive": self._apply_receive,
                    "sale": self._apply_sale, "order": self._apply_order}
        handler = handlers.get(action["kind"])
        if handler is None:
            raise StoreError(f"Unknown action kind: {action['kind']}")
        try:
            with self.conn:  # one transaction: all items or none
                result = handler(action["payload"])
                self.conn.execute(
                    "UPDATE pending_actions SET status = 'confirmed' WHERE id = ?",
                    (action_id,))
        except sqlite3.IntegrityError as exc:
            raise StoreError(f"Could not save: {exc}") from exc
        return {"action": self.get_action(action_id), "result": result}

    # -------------------------------------------------------------- stock writes
    def _move_stock(self, name: str, delta: float, reason: str,
                    unit: str | None = None) -> None:
        row = self._product(name)
        if row is None:
            if delta < 0:
                raise StoreError(f"{name} is not in the catalogue")
            self.conn.execute(
                "INSERT INTO products (name, unit, quantity) VALUES (?, ?, 0)",
                (name, unit or "piece"))
            row = self._product(name)
        delta = round_qty(delta)
        new_qty = round_qty(row["quantity"] + delta)
        if new_qty < 0:
            raise StoreError(f"Only {row['quantity']:g} {row['unit']} of {name} in stock")
        self.conn.execute("UPDATE products SET quantity = ? WHERE id = ?", (new_qty, row["id"]))
        self.conn.execute(
            "INSERT INTO stock_movements (product_id, change, reason) VALUES (?, ?, ?)",
            (row["id"], delta, reason))

    def _apply_stock_in(self, payload: dict[str, Any]) -> dict[str, Any]:
        for item in payload["items"]:
            self._move_stock(item["product"], item["qty"], "stock_in", item.get("unit"))
        return {"changed": len(payload["items"])}

    def _match_received_items(self, items: list[dict[str, Any]]) -> list[dict[str, Any]]:
        matched = []
        for item in items:
            match = self.conn.execute(
                "SELECT * FROM orders WHERE status != 'received' ORDER BY id DESC"
            ).fetchall()
            ordered = None
            order_id = None
            found = None
            for order in match:
                order_items = json.loads(order["items"])
                found = next(
                    (
                        i for i in order_items
                        if i["product"] == item["product"]
                        and i.get("received", 0) < i["qty"]
                    ),
                    None,
                )
                if found:
                    ordered = found["qty"]
                    order_id = order["id"]
                    break
            received = item["qty"]
            previous_received = 0
            if found:
                previous_received = found.get("received", 0)
            short = max((ordered or 0) - previous_received - received, 0) \
                if ordered is not None else 0
            matched.append({
                **item,
                "ordered": ordered,
                "received": received,
                "previously_received": previous_received,
                "short": short,
                "order_id": order_id,
            })
        return matched

    def _apply_receive(self, payload: dict[str, Any]) -> dict[str, Any]:
        changed = 0
        results = []
        for item in payload["items"]:
            order_id = item.get("order_id")
            order = None
            if order_id is not None:
                order = self.conn.execute(
                    "SELECT * FROM orders WHERE id = ?", (order_id,)
                ).fetchone()
                if order is None:
                    # Checked before any stock moves, so the transaction stays clean.
                    raise StoreError(
                        "The order for this delivery is no longer on record. "
                        "Cancel and receive again without the order."
                    )
            self._move_stock(item["product"], item["qty"], "receive", item.get("unit"))
            changed += 1
            if order_id is not None:
                order_items = json.loads(order["items"])
                total_received = item.get("previously_received", 0) + item["received"]
                all_received = True
                for order_item in order_items:
                    if order_item["product"] == item["product"]:
                        order_item["received"] = min(order_item["qty"], total_received)
                        order_item["short"] = max(
                            order_item["qty"] - order_item["received"], 0
                        )
                    if order_item.get("received", 0) < order_item["qty"]:
                        all_received = False
                status = "received" if all_received else "partial"
                self.conn.execute(
                    "UPDATE orders SET status = ?, items = ? WHERE id = ?",
                    (status, json.dumps(order_items), order_id),
                )
            results.append({
                "product": item["product"],
                "ordered": item.get("ordered"),
                "received": item["received"],
                "short": item["short"],
            })
        return {"changed": changed, "received": results}

    def _apply_sale(self, payload: dict[str, Any]) -> dict[str, Any]:
        for item in payload["items"]:
            self._move_stock(item["product"], -item["qty"], "sale")
        return {"changed": len(payload["items"])}

    def _apply_order(self, payload: dict[str, Any]) -> dict[str, Any]:
        """Record orders grouped by distributor. Nothing is sent from here."""
        groups: dict[int | None, list[dict[str, Any]]] = {}
        for item in payload["items"]:
            row = self._product(item["product"])
            dist = (
                (row["distributor_id"] or row["category_distributor_id"])
                if row else None
            )
            groups.setdefault(dist, []).append(item)
        order_ids = []
        for dist, items in groups.items():
            cur = self.conn.execute(
                "INSERT INTO orders (distributor_id, status, items) VALUES (?, 'placed', ?)",
                (dist, json.dumps(items)))
            order_ids.append(int(cur.lastrowid))
        return {"orders": order_ids}

    # ------------------------------------------------------------ order suggestions
    def suggest_orders(self, language: str = "en") -> dict[str, Any] | None:
        """Build one order proposal for all low-stock items. Needs confirmation."""
        rows = self.low_stock()
        if not rows:
            return None
        items = []
        for r in rows:
            target = max(r["reorder_level"] * 2, r["reorder_level"] + 1)
            qty = max(target - r["quantity"], 1)
            items.append({"product": r["name"], "qty": qty, "unit": r["unit"]})
        summary = _summary("order", items)
        return self._propose("order", {"items": items, "language": language},
                             PROMPTS[language]["confirm"].format(summary=summary))

    def list_orders(self) -> list[dict[str, Any]]:
        rows = self.conn.execute(
            "SELECT o.*, d.name AS distributor_name, d.phone AS distributor_phone "
            "FROM orders o LEFT JOIN distributors d ON d.id = o.distributor_id "
            "ORDER BY o.id DESC"
        ).fetchall()
        result = []
        for row in rows:
            data = dict(row)
            data["items"] = json.loads(data["items"])
            result.append(data)
        return result

    # ----------------------------------------------------------- progress saving
    def save_progress(self, user_id: str, step: str, data: dict[str, Any]) -> None:
        if step not in STEPS:
            raise StoreError(f"Unknown step: {step}")
        with self.conn:
            self.conn.execute(
                "INSERT INTO workflow_progress (user_id, step, data) VALUES (?, ?, ?) "
                "ON CONFLICT(user_id, step) DO UPDATE SET data = excluded.data, "
                "updated_at = CURRENT_TIMESTAMP",
                (user_id, step, json.dumps(data)))

    def delete_progress(self, user_id: str, step: str) -> None:
        if step not in STEPS:
            raise StoreError(f"Unknown step: {step}")
        with self.conn:
            self.conn.execute(
                "DELETE FROM workflow_progress WHERE user_id = ? AND step = ?",
                (user_id, step))

    def load_progress(self, user_id: str) -> dict[str, Any]:
        rows = self.conn.execute(
            "SELECT step, data FROM workflow_progress WHERE user_id = ?", (user_id,)).fetchall()
        saved = {r["step"]: json.loads(r["data"]) for r in rows}
        return {"steps": [{"step": s, "done": s in saved, "data": saved.get(s)} for s in STEPS]}


# ---------------------------------------------------------------- helpers
def _status(row: sqlite3.Row) -> str:
    if row["quantity"] <= 0:
        return "out"
    if row["quantity"] <= row["reorder_level"]:
        return "low"
    return "ok"


def _summary(kind: str, items: list[dict[str, Any]]) -> str:
    verb = {"add": "Add", "receive": "Receive", "sale": "Sale", "order": "Order"}.get(kind, kind)
    parts = []
    for it in items:
        qty = it["qty"]
        qty_text = f"{qty:g}"
        unit = f" {it['unit']}" if it.get("unit") else ""
        parts.append(f"{qty_text}{unit} {it['product']}")
    return f"{verb} {', '.join(parts)}"


def _language_for(action: dict[str, Any]) -> str:
    language = action["payload"].get("language", "en")
    return language if language in PROMPTS else "en"


def _quantity_text(quantity: float) -> str:
    return f"{quantity:g}"


def _quantity_choices(parsed: ParseResult) -> list[dict[str, Any]]:
    """Tap-to-pick quantities when the user said something like '2 or 3 milk'."""
    for item in parsed.items:
        if "unclear_qty" in item.reasons:
            values = sorted(value for value in item.options if value is not None)
            return [{"label": _quantity_text(value), "value": value} for value in values]
    return []