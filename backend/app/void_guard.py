"""Owner-only confirmation for voids.

Any signed-in person can see a pending void, but only the owner can confirm one.
The check runs before the confirm on both confirm routes:
    POST /api/business/actions/{id}/confirm
    POST /api/actions/{id}/confirm
Cancelling a void is allowed for everyone, because a cancel changes nothing.
"""

from __future__ import annotations

from fastapi import HTTPException, Request

from .routes_auth import current_user
from .store import Store, StoreError

VOID_KINDS = frozenset({"void_sale", "void_khata_payment", "void_purchase"})


def owner_must_confirm_void(request: Request, store: Store, action_id: int) -> None:
    """Raise 403 when the action is a void and the caller is not the owner."""
    with store.lock:
        try:
            kind = store.get_action(action_id)["kind"]
        except StoreError:
            return  # unknown action: the confirm itself reports "No such pending action"
    if kind not in VOID_KINDS:
        return
    if current_user(request)["role"] != "owner":
        raise HTTPException(status_code=403, detail="Only the owner can confirm a void.")