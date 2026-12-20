"""Load demo shop data so the app shows something useful on first run.

Inside Docker:   docker compose exec backend python -m app.seed
Locally:         KIRANA_DB=data/kirana.db python -m app.seed

Safe to run more than once: products that already exist are skipped.
Opening stock is recorded as a normal stock movement, so history stays complete.
The phone numbers are placeholders; change them in the Shop tab.
"""

from __future__ import annotations

import os

from .store import Store

DEMO_DISTRIBUTORS = [
    ("Sri Lakshmi Traders", "910000000001", "Weekly, pay on delivery"),
    ("Venkateswara Beverages", "910000000002", "Every 3 days, credit 7 days"),
]

# (product, unit, opening stock, reorder level, distributor, group)
DEMO_PRODUCTS = [
    ("milk", "packet", 20, 10, "Sri Lakshmi Traders", "Dairy"),
    ("curd", "packet", 4, 6, "Sri Lakshmi Traders", "Dairy"),
    ("bread", "packet", 8, 5, "Sri Lakshmi Traders", "Bakery"),
    ("eggs", "piece", 30, 12, "Sri Lakshmi Traders", "Dairy"),
    ("sugar", "kg", 3, 5, "Sri Lakshmi Traders", "Groceries"),
    ("rice", "kg", 25, 10, "Sri Lakshmi Traders", "Groceries"),
    ("oil", "l", 4, 3, "Sri Lakshmi Traders", "Groceries"),
    ("cool drink", "bottle", 0, 12, "Venkateswara Beverages", "Cold drinks"),
    ("biscuits", "packet", 15, 6, "Sri Lakshmi Traders", "Bakery"),
]

DEMO_GROUPS = [
    ("Dairy", "Sri Lakshmi Traders"),
    ("Bakery", "Sri Lakshmi Traders"),
    ("Groceries", "Sri Lakshmi Traders"),
    ("Cold drinks", "Venkateswara Beverages"),
]


def seed(store: Store) -> dict[str, int]:
    """Add demo distributors, groups and products that are not present yet."""
    added = {"distributors": 0, "groups": 0, "products": 0}
    ids = {row["name"]: row["id"] for row in store.distributors()}
    for name, phone, terms in DEMO_DISTRIBUTORS:
        if name not in ids:
            ids[name] = store.add_distributor(name, phone, terms)
            added["distributors"] += 1

    groups = {row["name"]: row["id"] for row in store.categories()}
    for name, distributor in DEMO_GROUPS:
        if name not in groups:
            groups[name] = store.add_category(name, ids[distributor])
            added["groups"] += 1

    existing = set(store.product_names())
    for name, unit, opening, reorder, distributor, group in DEMO_PRODUCTS:
        if name in existing:
            continue
        product_id = store.add_product(
            name, unit, 0, reorder, ids[distributor], groups[group],
            [ids[distributor]],
        )
        if opening > 0:
            with store.conn:
                store._move_stock(name, opening, "stock_in", unit)
        added["products"] += 1
    return added


if __name__ == "__main__":
    db_path = os.getenv("KIRANA_DB", "data/kirana.db")
    os.makedirs(os.path.dirname(os.path.abspath(db_path)), exist_ok=True)
    result = seed(Store(db_path))
    print(f"Demo data ready: {result}")