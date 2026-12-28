"""Manual reminders for the shop owner: a short note with a due date.

Reminders change no stock, money or Khata balances, so they are saved directly
(no confirm step). Each one is open until it is marked done. Marking one done
twice is harmless: the second call returns the reminder unchanged.
"""

from __future__ import annotations

from datetime import date
from typing import Any

from .store import Store, StoreError

MAX_TEXT = 200


def _clean_text(text: str) -> str:
    text = (text or "").strip()
    if not text:
        raise StoreError("A reminder needs some text.")
    if len(text) > MAX_TEXT:
        raise StoreError(f"A reminder can be at most {MAX_TEXT} characters.")
    return text


def _clean_due(due_on: str) -> str:
    try:
        return date.fromisoformat(due_on).isoformat()
    except (TypeError, ValueError) as exc:
        raise StoreError("The due date must look like 2026-12-31.") from exc


def add_reminder(store: Store, text: str, due_on: str) -> dict[str, Any]:
    text = _clean_text(text)
    due_on = _clean_due(due_on)
    with store.lock:
        with store.conn:
            cur = store.conn.execute(
                "INSERT INTO reminders (text, due_on, status) VALUES (?, ?, 'open')",
                (text, due_on),
            )
        return _get(store, int(cur.lastrowid))


def _get(store: Store, reminder_id: int) -> dict[str, Any]:
    row = store.conn.execute("SELECT * FROM reminders WHERE id = ?", (reminder_id,)).fetchone()
    if row is None:
        raise StoreError("No such reminder.")
    return dict(row)


def open_reminders(store: Store, today: str) -> list[dict[str, Any]]:
    """Open reminders, earliest due first. `overdue` is true when the due date has passed."""
    with store.lock:
        rows = store.conn.execute(
            "SELECT * FROM reminders WHERE status = 'open' ORDER BY due_on, id"
        ).fetchall()
    return [dict(row, overdue=row["due_on"] < today) for row in rows]


def complete_reminder(store: Store, reminder_id: int) -> dict[str, Any]:
    with store.lock:
        current = _get(store, reminder_id)
        if current["status"] == "done":
            return current
        with store.conn:
            store.conn.execute(
                "UPDATE reminders SET status = 'done', done_at = CURRENT_TIMESTAMP WHERE id = ?",
                (reminder_id,),
            )
        return _get(store, reminder_id)