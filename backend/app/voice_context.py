"""Short memory for voice requests, with controlled follow-ups.

For each signed-in person (or the shop code), for 30 minutes after their last request, the
app remembers:
  * the customer named in the last bill or Khata payment, so "same customer 2 milk credit"
    works without naming them again;
  * the last proposal the app showed, so "ok", "confirm" or "cancel that" can act on it.

Limits that speech cannot get around:
  * A yes or no word acts only on the last proposal shown to this person, and only while it
    is still pending. It never acts on anything else.
  * Speech never names an action by number. A sentence with a number in it is not a yes or no.
  * Confirm and cancel go through the same functions as the buttons, so the owner check for
    voids and the audit log still apply.
  * A customer carried over from before is shown in the reply, so it is never silent.
"""

from __future__ import annotations

import json
import time
from typing import Any, Callable

from fastapi import HTTPException

from .business import Business
from .parser import tokenize
from .store import Store, StoreError
from .voice_business import BILL_WORDS, CREDIT_WORDS, PAY_WORDS, _find_customer

CONTEXT_TTL_SECONDS = 30 * 60

CONFIRM_WORDS = {"ok", "okay", "confirm", "yes", "sare", "cheyyi", "cheyyandi", "haan", "హా",
                 "సరే", "हाँ", "हां", "ठीक", "theek"}
CANCEL_WORDS = {"cancel", "vaddu", "వద్దు", "nahi", "नहीं", "రద్దు", "रद्द"}
# Words that may sit beside a yes or no without changing its meaning.
FILLER_WORDS = {"that", "it", "this", "the", "ade", "adi", "athe", "adhe", "ithe", "bill", "karo",
                "kar", "do", "please", "pani", "chey", "cheyandi"}
FOLLOW_WORDS = {"same", "athe", "adhe", "ithe", "usi", "उसी", "వారికే"}

Base = Callable[[str, str | None], dict[str, Any]]


def context_key(principal: dict[str, Any]) -> str:
    """One memory per signed-in person. Shop-code use shares one memory."""
    if principal.get("id") is None:
        return "shop-code"
    return f"user:{principal['id']}"


def _empty() -> dict[str, Any]:
    return {"customer": None, "action_id": None, "action_kind": None, "updated": 0.0}


def _clock(now: float | None) -> float:
    return time.time() if now is None else now


def ensure_table(store: Store) -> None:
    with store.lock:
        store.conn.execute(
            "CREATE TABLE IF NOT EXISTS voice_context (key TEXT PRIMARY KEY, state TEXT NOT NULL)")
        store.conn.commit()


def load_state(store: Store, key: str, now: float | None = None) -> dict[str, Any]:
    ensure_table(store)
    with store.lock:
        row = store.conn.execute("SELECT state FROM voice_context WHERE key = ?", (key,)).fetchone()
    if row is None:
        return _empty()
    state = json.loads(row["state"])
    if _clock(now) - float(state.get("updated", 0.0)) > CONTEXT_TTL_SECONDS:
        return _empty()
    return state


def save_state(store: Store, key: str, state: dict[str, Any], now: float | None = None) -> None:
    ensure_table(store)
    state = {**state, "updated": _clock(now)}
    with store.lock, store.conn:
        store.conn.execute(
            "INSERT INTO voice_context (key, state) VALUES (?, ?) "
            "ON CONFLICT(key) DO UPDATE SET state = excluded.state",
            (key, json.dumps(state)),
        )


def remember(biz: Business, state: dict[str, Any], result: dict[str, Any]) -> dict[str, Any]:
    """Update memory from what the app just showed or did."""
    status = result.get("status")
    if status == "awaiting_confirmation" and result.get("action"):
        action = result["action"]
        state["action_id"] = action["id"]
        state["action_kind"] = action["kind"]
        customer_id = (action.get("payload") or {}).get("customer_id")
        if customer_id is not None:
            row = biz.conn.execute("SELECT name FROM customers WHERE id = ?", (customer_id,)).fetchone()
            if row is not None:
                state["customer"] = row["name"]
    elif status in ("confirmed", "cancelled"):
        state["action_id"] = None
        state["action_kind"] = None
    return state


def _pending_last_action(store: Store, state: dict[str, Any]) -> dict[str, Any] | None:
    action_id = state.get("action_id")
    if action_id is None:
        return None
    try:
        action = store.get_action(int(action_id))
    except StoreError:
        return None
    return action if action["status"] == "pending" else None


def run_turn(biz: Business, key: str, text: str, language: str | None, base: Base,
             confirm_fn: Callable[[int], Any], cancel_fn: Callable[[int], Any],
             customer_names: list[str], now: float | None = None) -> dict[str, Any]:
    """Handle one spoken or typed request with memory and controlled follow-ups.

    `base` is the normal voice pipeline (business, reports, reminders, stock). Memory only
    adds to it: it never replaces a request that names its own customer or items."""
    store = biz.store
    state = load_state(store, key, now)
    tokens = tokenize(text)
    words = set(tokens)

    # 1. A bare yes or no acts on the last proposal, and nothing else.
    yes_no = words & (CONFIRM_WORDS | CANCEL_WORDS)
    if tokens and yes_no and words <= (CONFIRM_WORDS | CANCEL_WORDS | FILLER_WORDS):
        action = _pending_last_action(store, state)
        if action is None:
            return {"status": "nothing_to_confirm",
                    "question": "There is no pending bill or payment to confirm. Say it again.",
                    "heard": text}
        if words & CONFIRM_WORDS and words & CANCEL_WORDS:
            return {"status": "needs_verification",
                    "question": "Did you mean confirm or cancel? Say one of them.", "heard": text}
        try:
            if words & CANCEL_WORDS:
                cancel_fn(action["id"])
                state = remember(biz, state, {"status": "cancelled"})
                result = {"status": "cancelled", "action": action}
            else:
                outcome = confirm_fn(action["id"])
                state = remember(biz, state, {"status": "confirmed"})
                result = {"status": "confirmed", "action": action, "result": outcome}
        except HTTPException as exc:
            return {"status": "refused", "question": str(exc.detail), "heard": text}
        except StoreError as exc:
            return {"status": "refused", "question": str(exc), "heard": text}
        save_state(store, key, state, now)
        return result

    # 2. "same customer ..." with no customer named: use the one from the last bill or payment.
    carried = None
    if (state.get("customer") and words & FOLLOW_WORDS
            and _find_customer(tokens, customer_names) is None
            and words & (BILL_WORDS | PAY_WORDS | CREDIT_WORDS)):
        carried = state["customer"]
        text = f"{text} {carried}"

    result = base(text, language)
    if carried and result.get("action"):
        result["context"] = {"customer": carried}
        result["action"]["preview"] = (
            f"{result['action']['preview']} Customer {carried} was taken from your last bill.")

    state = remember(biz, state, result)
    save_state(store, key, state, now)
    return result