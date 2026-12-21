import json

import pytest

from app.parser import parse_utterance
from app.store import Store, StoreError


@pytest.fixture
def store():
    s = Store()
    dist = s.add_distributor("Sharma Traders", phone="9000000000", payment_terms="7 days")
    s.add_product("milk", unit="packet", quantity=0, reorder_level=10, distributor_id=dist)
    s.add_product("rice", unit="kg", quantity=3, reorder_level=5, distributor_id=dist)
    return s


def qty(store, name):
    return store.check_stock(name)["quantity"]


def test_proposing_add_does_not_change_stock(store):
    out = store.propose_from_parse(parse_utterance("20 packets of milk add cheyyi"))
    assert out["status"] == "awaiting_confirmation"
    assert qty(store, "milk") == 0


def test_confirm_add_increases_stock_and_logs_movement(store):
    out = store.propose_from_parse(parse_utterance("20 packets of milk add cheyyi"))
    store.confirm_action(out["action"]["id"])
    assert qty(store, "milk") == 20
    rows = store.conn.execute("SELECT change, reason FROM stock_movements").fetchall()
    assert [(r["change"], r["reason"]) for r in rows] == [(20, "stock_in")]


def test_sale_larger_than_stock_is_rejected_and_nothing_changes(store):
    out = store.propose_from_parse(parse_utterance("rice 5 kg becha"))
    action_id = out["action"]["id"]
    with pytest.raises(StoreError, match="Only 3 kg of rice"):
        store.confirm_action(action_id)
    assert qty(store, "rice") == 3
    assert store.get_action(action_id)["status"] == "pending"


def test_edit_before_confirm_uses_new_quantity(store):
    out = store.propose_from_parse(parse_utterance("20 packets of milk add cheyyi"))
    action_id = out["action"]["id"]
    store.edit_action(action_id, item_index=0, qty=12)
    store.confirm_action(action_id)
    assert qty(store, "milk") == 12


def test_cancel_blocks_confirmation(store):
    out = store.propose_from_parse(parse_utterance("20 packets of milk add cheyyi"))
    action_id = out["action"]["id"]
    store.cancel_action(action_id)
    with pytest.raises(StoreError):
        store.confirm_action(action_id)
    assert qty(store, "milk") == 0


def test_needs_verification_creates_no_action(store):
    out = store.propose_from_parse(parse_utterance("2 or 3 milk add"))
    assert out["status"] == "needs_verification"
    count = store.conn.execute("SELECT COUNT(*) FROM pending_actions").fetchone()[0]
    assert count == 0


def test_check_stock_reports_status(store):
    out = store.propose_from_parse(parse_utterance("rice stock entha undhi"))
    assert out["status"] == "answer"
    assert out["answers"][0] == {"product": "rice", "quantity": 3, "unit": "kg",
                                 "status": "low"}


def test_suggest_orders_is_a_pending_order_grouped_by_distributor(store):
    action = store.suggest_orders()
    assert action["kind"] == "order"
    items = {i["product"]: i["qty"] for i in action["payload"]["items"]}
    assert items == {"milk": 20, "rice": 7}  # reorder*2 - quantity
    assert store.conn.execute("SELECT COUNT(*) FROM orders").fetchone()[0] == 0

    store.confirm_action(action["id"])
    orders = store.conn.execute("SELECT * FROM orders").fetchall()
    assert len(orders) == 1
    assert orders[0]["status"] == "placed"


def test_stock_report_shapes_data_for_charts(store):
    report = {r["product"]: r for r in store.stock_report()}
    assert report["milk"]["status"] == "out"
    assert report["rice"]["status"] == "low"


def test_progress_is_saved_per_step_and_survives_reload(tmp_path):
    db = str(tmp_path / "shop.db")
    s1 = Store(db)
    s1.save_progress("shop-1", "add_stock", {"items": [{"product": "milk", "qty": 5}]})
    s1.conn.close()

    s2 = Store(db)
    progress = s2.load_progress("shop-1")["steps"]
    done = {p["step"]: p["done"] for p in progress}
    assert done["add_stock"] is True
    assert done["check_stock"] is False


def test_receive_against_open_order_is_confirmed_before_changes(store):
    order = store.suggest_orders()
    assert order is not None
    store.confirm_action(order["id"])

    open_order = store.conn.execute(
        "SELECT * FROM orders WHERE status = 'placed' AND distributor_id IS NOT NULL LIMIT 1"
    ).fetchone()
    assert open_order is not None

    receive = store.propose_from_parse(parse_utterance("received 18 packets of milk"))
    assert receive["status"] == "awaiting_confirmation"
    assert "Ordered 20, received 18, short 2: milk" in receive["action"]["preview"]
    assert qty(store, "milk") == 0
    assert store.conn.execute(
        "SELECT status FROM orders WHERE id = ?", (open_order["id"],)
    ).fetchone()["status"] == "placed"

    store.confirm_action(receive["action"]["id"])
    assert qty(store, "milk") == 18
    order_items = store.conn.execute(
        "SELECT items FROM orders WHERE id = ?", (open_order["id"],)
    ).fetchone()["items"]
    assert next(item for item in json.loads(order_items)
                if item["product"] == "milk")["short"] == 2

    store.confirm_action(
        store.propose_from_parse(parse_utterance("received 2 packets of milk"))["action"]["id"]
    )
    store.confirm_action(
        store.propose_from_parse(parse_utterance("received 7 kg rice"))["action"]["id"]
    )
    assert qty(store, "milk") == 20
    assert qty(store, "rice") == 10
    assert store.conn.execute(
        "SELECT status FROM orders WHERE id = ?", (open_order["id"],)
    ).fetchone()["status"] == "received"


def test_new_product_is_flagged_and_preview_warns_before_creation(store):
    out = store.propose_from_parse(parse_utterance("5 packets of tea add"))
    item = out["action"]["payload"]["items"][0]
    assert item["product"] == "tea"
    assert item["is_new"] is True
    assert "NEW product" in out["action"]["preview"]
    assert store.product_names().count("tea") == 0  # nothing created until confirm


def test_known_product_is_not_flagged_as_new(store):
    out = store.propose_from_parse(parse_utterance("2 kg rice add"))
    assert out["action"]["payload"]["items"][0]["is_new"] is False
    assert "NEW product" not in out["action"]["preview"]