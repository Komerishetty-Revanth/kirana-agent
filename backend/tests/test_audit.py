import pytest
from fastapi.testclient import TestClient

from app import audit
from app.business import Business
from app.store import Store, StoreError


@pytest.fixture
def store():
    s = Store()
    s.add_product("milk", unit="packet", quantity=10, reorder_level=2)
    return s


def test_confirm_is_recorded(store):
    action = store._propose("add", {"items": [{"product": "milk", "qty": 5, "unit": "packet"}]}, "Add 5 milk")
    audit.perform(store, action["id"], "confirm", lambda: store.confirm_action(action["id"]))
    row = audit.recent(store)[0]
    assert (row["action_id"], row["outcome"], row["kind"]) == (action["id"], "confirmed", "add")
    assert row["preview"] == "Add 5 milk"


def test_cancel_is_recorded(store):
    action = store._propose("add", {"items": [{"product": "milk", "qty": 1, "unit": "packet"}]}, "Add 1 milk")
    audit.perform(store, action["id"], "cancel", lambda: store.cancel_action(action["id"]))
    assert audit.recent(store)[0]["outcome"] == "cancelled"


def test_failed_confirm_is_recorded_and_still_raises(store):
    action = store._propose("sale", {"items": [{"product": "milk", "qty": 99, "unit": "packet"}]}, "Sale 99 milk")
    with pytest.raises(StoreError, match="Only 10 packet of milk"):
        audit.perform(store, action["id"], "confirm", lambda: store.confirm_action(action["id"]))
    row = audit.recent(store)[0]
    assert row["outcome"] == "failed"
    assert "Only 10" in row["detail"]
    assert store.get_action(action["id"])["status"] == "pending"


def test_second_confirm_is_recorded_as_failed(store):
    action = store._propose("add", {"items": [{"product": "milk", "qty": 1, "unit": "packet"}]}, "Add 1 milk")
    audit.perform(store, action["id"], "confirm", lambda: store.confirm_action(action["id"]))
    with pytest.raises(StoreError, match="already confirmed"):
        audit.perform(store, action["id"], "confirm", lambda: store.confirm_action(action["id"]))
    outcomes = [row["outcome"] for row in audit.recent(store)]
    assert outcomes == ["failed", "confirmed"]


def test_unknown_action_is_not_recorded(store):
    with pytest.raises(StoreError, match="No such pending action"):
        audit.perform(store, 999, "confirm", lambda: None)
    assert audit.recent(store) == []


def test_business_bill_confirm_is_recorded():
    store = Store()
    store.add_product("milk", unit="packet", quantity=10)
    biz = Business(store)
    biz.set_price("milk", 25)
    action = biz.propose_bill([{"product": "milk", "qty": 2}])
    audit.perform(store, action["id"], "confirm", lambda: biz.confirm(action["id"]))
    row = audit.recent(store)[0]
    assert (row["kind"], row["outcome"]) == ("bill", "confirmed")


def test_audit_endpoint_lists_actions_over_the_api(tmp_path, monkeypatch):
    monkeypatch.setenv("KIRANA_DB", str(tmp_path / "audit.db"))
    monkeypatch.delenv("KIRANA_API_TOKEN", raising=False)
    from app.main import app

    with TestClient(app) as client:
        client.post("/api/products", json={"name": "milk", "unit": "packet", "quantity": 10, "reorder_level": 2})
        proposal = client.post("/api/voice", json={"text": "milk 3 packets add"}).json()
        action_id = proposal["action"]["id"]
        assert client.post(f"/api/actions/{action_id}/confirm").status_code == 200
        assert client.post(f"/api/actions/{action_id}/confirm").status_code == 400  # second try

        rows = client.get("/api/audit").json()
        assert [r["outcome"] for r in rows] == ["failed", "confirmed"]