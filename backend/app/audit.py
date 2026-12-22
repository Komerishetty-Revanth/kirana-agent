"""Audit log of confirmed, cancelled and failed pending actions.

Every confirm or cancel goes through `perform`, so nothing changes without a record.
A failed attempt (for example a second Confirm on the same action, or stock too low) is
recorded too, so the owner can see what was tried. Rows are never edited or deleted.
"""

from __future__ import annotations

from typing import Any, Callable

from .store import Store, StoreError

SCHEMA = """
CREATE TABLE IF NOT EXISTS audit_log (
    id          INTEGER PRIMARY KEY,
    action_id   INTEGER NOT NULL,
    kind        TEXT NOT NULL,
    outcome     TEXT NOT NULL CHECK (outcome IN ('confirmed', 'cancelled', 'failed')),
    preview     TEXT NOT NULL,
    detail      TEXT,
    created_at  TEXT DEFAULT CURRENT_TIMESTAMP
)
"""

_OUTCOME_FOR_VERB = {"confirm": "confirmed", "cancel": "cancelled"}


def _ensure_table(store: Store) -> None:
    with store.conn:
        store.conn.execute(SCHEMA)


def _write(store: Store, action: dict[str, Any], outcome: str, detail: str | None) -> None:
    _ensure_table(store)
    with store.conn:
        store.conn.execute(
            "INSERT INTO audit_log (action_id, kind, outcome, preview, detail) VALUES (?, ?, ?, ?, ?)",
            (action["id"], action["kind"], outcome, action["preview"], detail),
        )


def perform(store: Store, action_id: int, verb: str, fn: Callable[[], Any]) -> Any:
    """Run `fn` (a confirm or cancel) and record the outcome.

    A failure is recorded and then re-raised, so the caller still gets the error.
    An unknown action is not recorded, because there is nothing to attach the row to."""
    if verb not in _OUTCOME_FOR_VERB:
        raise ValueError(f"Unknown audit verb: {verb}")
    with store.lock:
        action = store.get_action(action_id)
        try:
            result = fn()
        except StoreError as exc:
            _write(store, action, "failed", str(exc))
            raise
        _write(store, action, _OUTCOME_FOR_VERB[verb], None)
        return result


def recent(store: Store, limit: int = 100) -> list[dict[str, Any]]:
    _ensure_table(store)
    with store.lock:
        rows = store.conn.execute(
            "SELECT * FROM audit_log ORDER BY id DESC LIMIT ?", (limit,)
        ).fetchall()
        return [dict(row) for row in rows]