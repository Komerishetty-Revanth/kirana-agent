"""Plain-text receipt for one saved bill. The owner can copy it or send it from the app.

Times are shown in India time. Balances are read from Khata entries when the bill has a customer.
"""

from __future__ import annotations

import json
from datetime import datetime, timedelta

from .business import IST_OFFSET_MINUTES, Business, money
from .store import StoreError

MODE_LABELS = {"cash": "Cash", "upi": "UPI", "credit": "Credit"}


def _india_time(stamp: str | None) -> str:
    """SQLite stores UTC as 'YYYY-MM-DD HH:MM:SS'. Show it in India time."""
    if not stamp:
        return "-"
    moment = datetime.strptime(stamp[:19], "%Y-%m-%d %H:%M:%S")
    return (moment + timedelta(minutes=IST_OFFSET_MINUTES)).strftime("%d %b %Y, %H:%M")


def _qty(value: float) -> str:
    return f"{value:g}"


def receipt_text(biz: Business, sale_id: int) -> str:
    with biz.store.lock:
        sale = biz.conn.execute(
            "SELECT s.*, c.name AS customer_name FROM sales s "
            "LEFT JOIN customers c ON c.id = s.customer_id WHERE s.id = ?",
            (sale_id,),
        ).fetchone()
        if sale is None:
            raise StoreError("No such bill")
        items = json.loads(sale["items"])
        balance = None
        if sale["customer_id"] is not None:
            balance = biz.balance_paise(sale["customer_id"])

    owed = sale["total_paise"] - sale["paid_paise"]
    mode = MODE_LABELS.get(sale["payment_mode"], sale["payment_mode"])
    lines = [f"BILL #{sale['id']}", _india_time(sale["created_at"])]
    if sale["customer_name"]:
        lines.append(f"Customer: {sale['customer_name']}")
    if sale["voided_at"]:
        lines.append("*** VOIDED ***")
    lines.append("-" * 32)
    for item in items:
        lines.append(f"{_qty(item['qty'])} {item['unit']} {item['product']}")
        lines.append(f"  {money(item['unit_price_paise'])} x {_qty(item['qty'])} = "
                     f"{money(item['line_paise'])}")
    lines.append("-" * 32)
    lines.append(f"Subtotal: {money(sale['subtotal_paise'])}")
    if sale["discount_paise"]:
        lines.append(f"Discount: {money(sale['discount_paise'])}")
    lines.append(f"Total: {money(sale['total_paise'])}")
    lines.append(f"Paid ({mode}): {money(sale['paid_paise'])}")
    if owed > 0:
        lines.append(f"Added to Khata: {money(owed)}")
    if balance is not None:
        lines.append(f"Khata balance now: {money(balance)}")
    return "\n".join(lines) + "\n"