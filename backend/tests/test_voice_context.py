"""Voice memory: follow-ups, yes/no on the last proposal, and its limits."""

import pytest
from fastapi import HTTPException

from app.business import Business
from app.store import Store
from app.voice_business import handle_business_voice
from app.voice_context import CONTEXT_TTL_SECONDS, context_key, run_turn

KEY = "user:1"
T0 = 1_000_000.0


@pytest.fixture
def biz():
    store = Store()
    store.add_product("milk", unit="packet", quantity=10, reorder_level=2)
    store.add_product("rice", unit="kg", quantity=5, reorder_level=1)
    b = Business(store)
    b.set_price("milk", 25)
    b.set_price("rice", 60.5)
    b.add_customer("Ramesh", "9876543210")
    return b


class Calls:
    """Records what the confirm and cancel functions were asked to do."""

    def __init__(self, biz, raise_on_confirm=None):
        self.confirmed = []
        self.cancelled = []
        self.biz = biz
        self.raise_on_confirm = raise_on_confirm

    def confirm(self, action_id):
        if self.raise_on_confirm:
            raise self.raise_on_confirm
        self.confirmed.append(action_id)
        return self.biz.confirm(action_id)

    def cancel(self, action_id):
        self.cancelled.append(action_id)
        return self.biz.store.cancel_action(action_id)


def _turn(biz, calls, text, key=KEY, now=T0):
    names = [row["name"] for row in biz.customers()]

    def base(t, language):
        return handle_business_voice(biz, t, language) or {"status": "none"}

    return run_turn(biz, key, text, None, base, calls.confirm, calls.cancel, names, now=now)


def _stock(biz, name):
    return biz.store.check_stock(name)["quantity"]


def test_a_yes_confirms_the_last_bill(biz):
    calls = Calls(biz)
    shown = _turn(biz, calls, "Ramesh bill 2 milk credit")
    assert shown["status"] == "awaiting_confirmation"
    result = _turn(biz, calls, "ok", now=T0 + 5)
    assert result["status"] == "confirmed"
    assert calls.confirmed == [shown["action"]["id"]]
    assert _stock(biz, "milk") == 8


def test_a_yes_with_other_items_is_not_a_confirmation(biz):
    calls = Calls(biz)
    shown = _turn(biz, calls, "Ramesh bill 2 milk credit")
    result = _turn(biz, calls, "ok 2 milk", now=T0 + 5)
    assert result["status"] != "confirmed"
    assert calls.confirmed == []
    assert _stock(biz, "milk") == 10
    assert biz.store.get_action(shown["action"]["id"])["status"] == "pending"


def test_cancel_that_drops_the_last_bill(biz):
    calls = Calls(biz)
    shown = _turn(biz, calls, "Ramesh bill 2 milk credit")
    result = _turn(biz, calls, "cancel that", now=T0 + 5)
    assert result["status"] == "cancelled"
    assert biz.store.get_action(shown["action"]["id"])["status"] == "cancelled"
    assert _stock(biz, "milk") == 10


def test_a_number_in_a_yes_is_never_an_action_id(biz):
    calls = Calls(biz)
    _turn(biz, calls, "Ramesh bill 2 milk credit")
    result = _turn(biz, calls, "confirm 1", now=T0 + 5)
    assert result["status"] != "confirmed"
    assert calls.confirmed == []


def test_a_yes_with_nothing_pending_does_nothing(biz):
    calls = Calls(biz)
    result = _turn(biz, calls, "ok")
    assert result["status"] == "nothing_to_confirm"
    assert calls.confirmed == []


def test_memory_expires_after_thirty_minutes(biz):
    calls = Calls(biz)
    _turn(biz, calls, "Ramesh bill 2 milk credit", now=T0)
    result = _turn(biz, calls, "ok", now=T0 + CONTEXT_TTL_SECONDS + 1)
    assert result["status"] == "nothing_to_confirm"
    assert calls.confirmed == []
    assert _stock(biz, "milk") == 10


def test_each_person_has_their_own_memory(biz):
    calls = Calls(biz)
    _turn(biz, calls, "Ramesh bill 2 milk credit", key="user:1")
    result = _turn(biz, calls, "ok", key="user:2", now=T0 + 5)
    assert result["status"] == "nothing_to_confirm"
    assert calls.confirmed == []


def test_the_shop_code_has_its_own_memory():
    assert context_key({"id": None, "username": "shop-code"}) == "shop-code"
    assert context_key({"id": 4, "username": "owner"}) == "user:4"


def test_the_customer_carries_over_and_is_shown(biz):
    calls = Calls(biz)
    _turn(biz, calls, "Ramesh bill 2 milk credit", now=T0)
    _turn(biz, calls, "ok", now=T0 + 5)
    shown = _turn(biz, calls, "same bill 1 milk credit", now=T0 + 10)
    assert shown["status"] == "awaiting_confirmation"
    assert shown["context"] == {"customer": "Ramesh"}
    assert "taken from your last bill" in shown["action"]["preview"]
    ramesh = next(row["id"] for row in biz.customers() if row["name"] == "Ramesh")
    assert shown["action"]["payload"]["customer_id"] == ramesh


def test_a_refused_confirm_is_reported_not_raised(biz):
    calls = Calls(biz, raise_on_confirm=HTTPException(status_code=403, detail="Only the owner can void."))
    _turn(biz, calls, "Ramesh bill 2 milk credit")
    result = _turn(biz, calls, "ok", now=T0 + 5)
    assert result["status"] == "refused"
    assert result["question"] == "Only the owner can void."
    assert _stock(biz, "milk") == 10


# ------------------------------------------------------------------ the /api/voice route

from fastapi.testclient import TestClient  # noqa: E402

from app.main import app  # noqa: E402


@pytest.fixture
def api(tmp_path, monkeypatch):
    monkeypatch.setenv("KIRANA_DB", str(tmp_path / "voice.db"))
    with TestClient(app) as client:
        yield client


def _seed_api(client):
    store = client.app.state.store
    store.add_product("milk", unit="packet", quantity=10, reorder_level=2)
    Business(store).set_price("milk", 25)
    Business(store).add_customer("Ramesh", "9876543210")


def test_route_confirms_with_a_yes_after_a_bill(api):
    _seed_api(api)
    shown = api.post("/api/voice", json={"text": "Ramesh bill 2 milk credit"}).json()
    assert shown["status"] == "awaiting_confirmation"
    result = api.post("/api/voice", json={"text": "ok"}).json()
    assert result["status"] == "confirmed"
    assert result["heard"] == "ok"
    assert api.get("/api/sales").json()[0]["items"][0]["product"] == "milk"


def test_route_cancel_does_not_change_stock(api):
    _seed_api(api)
    api.post("/api/voice", json={"text": "Ramesh bill 2 milk credit"})
    assert api.post("/api/voice", json={"text": "cancel that"}).json()["status"] == "cancelled"
    assert api.get("/api/sales").json() == []