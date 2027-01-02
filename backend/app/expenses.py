"""Shop expenses: rent, electricity, wages, transport and other money the shop spends.

An expense is proposed first and saved only after Confirm, like every other money change.
Expenses never change stock or Khata balances. They are read next to the day's sales.
Editing and deleting expenses are not in this batch.
"""

from __future__ import annotations

import sqlite3
from datetime import date
from typing import Any

from .business import Business, _today_ist, money, to_paise
from .store import StoreError

EXPENSE_KIND = "expense"
MAX_CATEGORY = 40
MAX_NOTE = 200

SCHEMA = """
CREATE TABLE IF NOT EXISTS expenses (
    id           INTEGER PRIMARY KEY,
    category     TEXT NOT NULL,
    amount_paise INTEGER NOT NULL CHECK (amount_paise > 0),
    note         TEXT,
    expense_on   TEXT NOT NULL,
    created_at   TEXT DEFAULT CURRENT_TIMESTAMP
);
"""


class Expenses:
    def __init__(self, biz: Business) -> None:
        self.biz = biz
        self.store = biz.store
        self.conn = biz.conn
        with self.store.lock:
            self.conn.executescript(SCHEMA)
            self.conn.commit()

    def propose(self, category: str, amount: float, expense_on: str | None = None,
                note: str | None = None) -> dict[str, Any]:
        """Store a pending expense. Nothing is saved until it is confirmed."""
        category = (category or "").strip()
        if not category:
            raise StoreError("Say what the expense was for")
        if len(category) > MAX_CATEGORY:
            raise StoreError(f"The expense name can be at most {MAX_CATEGORY} characters")
        paise = to_paise(amount)
        if paise <= 0:
            raise StoreError("Amount must be more than zero")
        day = (expense_on or _today_ist().isoformat()).strip()
        try:
            date.fromisoformat(day)
        except ValueError as exc:
            raise StoreError("The date must look like 2027-01-02") from exc
        note = (note or "").strip()[:MAX_NOTE] or None
        preview = f"Expense on {day}: {category} {money(paise)}."
        if note:
            preview += f" Note: {note}."
        payload = {"category": category, "amount_paise": paise, "expense_on": day, "note": note}
        with self.store.lock:
            return self.store._propose(EXPENSE_KIND, payload, preview)

    def confirm(self, action_id: int) -> dict[str, Any]:
        """Save a pending expense. A second confirm of the same action is refused."""
        with self.store.lock:
            action = self.store._open_action(action_id)
            if action["kind"] != EXPENSE_KIND:
                raise StoreError("This is not an expense")
            payload = action["payload"]
            try:
                with self.conn:  # insert and mark confirmed in one transaction
                    cur = self.conn.execute(
                        "INSERT INTO expenses (category, amount_paise, note, expense_on) "
                        "VALUES (?, ?, ?, ?)",
                        (payload["category"], payload["amount_paise"], payload.get("note"),
                         payload["expense_on"]),
                    )
                    self.conn.execute(
                        "UPDATE pending_actions SET status = 'confirmed' WHERE id = ?", (action_id,))
            except sqlite3.IntegrityError as exc:
                raise StoreError(f"Could not save: {exc}") from exc
            return {"action": self.store.get_action(action_id),
                    "result": {"expense_id": int(cur.lastrowid)}}

    def for_day(self, day: str | None = None) -> dict[str, Any]:
        """Expenses dated on one day (India time unless a day is given)."""
        day = day or _today_ist().isoformat()
        with self.store.lock:
            rows = self.conn.execute(
                "SELECT id, category, amount_paise, note, expense_on, created_at FROM expenses "
                "WHERE expense_on = ? ORDER BY id DESC",
                (day,),
            ).fetchall()
            return {
                "day": day,
                "total_paise": sum(row["amount_paise"] for row in rows),
                "expenses": [dict(row) for row in rows],
            }