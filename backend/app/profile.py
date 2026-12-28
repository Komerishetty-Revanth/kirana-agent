"""Profile: the records the signed-in user can see, and their deletion.

Every record the user can see can be edited or deleted here. Deleting a record also removes or
clears whatever depends on it, so nothing is left pointing at a missing row:

* product: its stock movements, price, cost, aliases, units, expiry and distributor links go too.
  Past sales keep the product's name as printed on the bill.
* distributor: products, categories and orders keep existing without the distributor; that
  distributor's supplier payments are removed.
* category: products in it are kept and become uncategorised.
* customer: their Khata entries are removed; their past sales are kept without a customer.

Deleting the login account removes only that person's login and sessions. Shop data stays.
"""

from __future__ import annotations

import sqlite3
from typing import Any

from .auth import Accounts, verify_password
from .business import Business
from .security import configured_token
from .store import StoreError

ACCOUNT_CONFIRM_WORD = "DELETE"


def _count(biz: Business, sql: str) -> int:
    return int(biz.conn.execute(sql).fetchone()[0])


def counts(biz: Business) -> dict[str, int]:
    with biz.store.lock:
        return {
            "products": _count(biz, "SELECT COUNT(*) FROM products"),
            "distributors": _count(biz, "SELECT COUNT(*) FROM distributors"),
            "categories": _count(biz, "SELECT COUNT(*) FROM product_categories"),
            "customers": _count(biz, "SELECT COUNT(*) FROM customers"),
            "sales": _count(biz, "SELECT COUNT(*) FROM sales"),
        }


def _exists(biz: Business, table: str, record_id: int) -> sqlite3.Row:
    row = biz.conn.execute(f"SELECT * FROM {table} WHERE id = ?", (record_id,)).fetchone()
    if row is None:
        raise StoreError("That record no longer exists.")
    return row


def update_distributor(biz: Business, distributor_id: int, name: str,
                       phone: str | None, payment_terms: str | None) -> dict[str, Any]:
    with biz.store.lock, biz.conn:
        _exists(biz, "distributors", distributor_id)
        try:
            biz.conn.execute(
                "UPDATE distributors SET name = ?, phone = ?, payment_terms = ? WHERE id = ?",
                (name, phone, payment_terms, distributor_id))
        except sqlite3.IntegrityError as exc:
            raise StoreError("A distributor with this name already exists.") from exc
    return {"id": distributor_id, "name": name}


def update_customer(biz: Business, customer_id: int, name: str, phone: str | None) -> dict[str, Any]:
    with biz.store.lock, biz.conn:
        _exists(biz, "customers", customer_id)
        try:
            biz.conn.execute("UPDATE customers SET name = ?, phone = ? WHERE id = ?",
                             (name, phone, customer_id))
        except sqlite3.IntegrityError as exc:
            raise StoreError("A customer with this name already exists.") from exc
    return {"id": customer_id, "name": name}


def delete_product(biz: Business, product_id: int) -> dict[str, Any]:
    with biz.store.lock, biz.conn:
        row = _exists(biz, "products", product_id)
        biz.conn.execute("DELETE FROM stock_movements WHERE product_id = ?", (product_id,))
        biz.conn.execute("DELETE FROM products WHERE id = ?", (product_id,))
    return {"deleted": "product", "name": row["name"]}


def delete_distributor(biz: Business, distributor_id: int) -> dict[str, Any]:
    with biz.store.lock, biz.conn:
        row = _exists(biz, "distributors", distributor_id)
        biz.conn.execute("UPDATE products SET distributor_id = NULL WHERE distributor_id = ?",
                         (distributor_id,))
        biz.conn.execute("UPDATE product_categories SET distributor_id = NULL WHERE distributor_id = ?",
                         (distributor_id,))
        biz.conn.execute("UPDATE orders SET distributor_id = NULL WHERE distributor_id = ?",
                         (distributor_id,))
        biz.conn.execute("DELETE FROM supplier_payments WHERE distributor_id = ?", (distributor_id,))
        biz.conn.execute("DELETE FROM distributors WHERE id = ?", (distributor_id,))
    return {"deleted": "distributor", "name": row["name"]}


def delete_category(biz: Business, category_id: int) -> dict[str, Any]:
    with biz.store.lock, biz.conn:
        row = _exists(biz, "product_categories", category_id)
        biz.conn.execute("UPDATE products SET category_id = NULL WHERE category_id = ?", (category_id,))
        biz.conn.execute("DELETE FROM product_categories WHERE id = ?", (category_id,))
    return {"deleted": "category", "name": row["name"]}


def delete_customer(biz: Business, customer_id: int) -> dict[str, Any]:
    with biz.store.lock, biz.conn:
        row = _exists(biz, "customers", customer_id)
        biz.conn.execute("DELETE FROM khata_entries WHERE customer_id = ?", (customer_id,))
        biz.conn.execute("UPDATE sales SET customer_id = NULL WHERE customer_id = ?", (customer_id,))
        biz.conn.execute("DELETE FROM customers WHERE id = ?", (customer_id,))
    return {"deleted": "customer", "name": row["name"]}


def delete_account(accounts: Accounts, user_id: int, password: str, confirm: str) -> dict[str, Any]:
    """Delete the signed-in person's login. Requires their password and the word DELETE."""
    if confirm.strip() != ACCOUNT_CONFIRM_WORD:
        raise StoreError(f"Type {ACCOUNT_CONFIRM_WORD} to confirm.")
    store = accounts.store
    with store.lock, store.conn:
        row = store.conn.execute(
            "SELECT password_hash FROM shop_users WHERE id = ?", (user_id,)).fetchone()
        if row is None or not verify_password(password, row["password_hash"]):
            raise StoreError("The password is not right.")
        users = store.conn.execute("SELECT COUNT(*) FROM shop_users").fetchone()[0]
        if users <= 1 and configured_token() is None:
            # With no login and no shop code the API would open to anyone who can reach it.
            raise StoreError("This is the only login. Add another login or set a shop code first.")
        store.conn.execute("DELETE FROM login_sessions WHERE user_id = ?", (user_id,))
        store.conn.execute("DELETE FROM shop_users WHERE id = ?", (user_id,))
    return {"deleted": "account"}