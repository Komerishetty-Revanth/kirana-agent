import pytest

from app.business import Business
from app.store import Store, StoreError


@pytest.fixture
def biz():
    store = Store()
    dist = store.add_distributor("Ravi Traders")
    store.add_product("milk", unit="packet", quantity=10, reorder_level=2, distributor_id=dist)
    store.add_product("rice", unit="kg", quantity=5, reorder_level=1, distributor_id=dist)
    store.add_product("soap", unit="piece", quantity=4, reorder_level=1, distributor_id=dist)
    b = Business(store)
    b.set_price("milk", 25)
    b.set_price("rice", 60)
    b.set_cost("milk", 20)
    return b


def confirm_order(b, items):
    action = b.store._propose("order", {"items": items}, "Order")
    b.store.confirm_action(action["id"])


def test_profit_uses_recorded_cost_and_flags_missing_costs(biz):
    action = biz.propose_bill([{"product": "milk", "qty": 2}, {"product": "rice", "qty": 1}])
    biz.confirm(action["id"])
    report = biz.profit_report()
    assert report["revenue_paise"] == 2 * 2500 + 6000
    assert report["cost_paise"] == 2 * 2000          # rice has no cost price
    assert report["gross_profit_paise"] == report["revenue_paise"] - report["cost_paise"]
    assert report["lines_without_cost"] == 1
    assert report["estimated"] is True


def test_unit_conversion_turns_bags_into_kg(biz):
    biz.set_unit_conversion("rice", "bag", 25)
    qty, unit = biz.store.to_base_quantity("rice", 2, "bag")
    assert (qty, unit) == (50, "kg")
    assert biz.unit_conversions()[0]["factor"] == 25


def test_unit_conversion_rejects_same_unit_and_bad_factor(biz):
    with pytest.raises(StoreError, match="already the unit"):
        biz.set_unit_conversion("rice", "kg", 1)
    with pytest.raises(StoreError, match="more than zero"):
        biz.set_unit_conversion("rice", "bag", 0)


def test_alias_is_recognised_as_the_product(biz):
    biz.store.add_alias("dudh", "milk")
    assert biz.store.canonical_name("dudh") == "milk"
    with pytest.raises(StoreError):
        biz.store.add_alias("rice", "milk")  # clashes with an existing product name


def test_expiry_reports_soon_then_expired(biz):
    biz.set_expiry("milk", "2026-12-25")
    soon = biz.expiring(7, today="2026-12-21")
    assert [(r["product"], r["status"]) for r in soon] == [("milk", "soon")]
    expired = biz.expiring(7, today="2026-12-30")
    assert expired[0]["status"] == "expired"
    assert biz.expiring(2, today="2026-12-21") == []


def test_expiry_rejects_bad_date(biz):
    with pytest.raises(StoreError, match="Expiry must be a date"):
        biz.set_expiry("milk", "31/12/2026")


def test_supplier_due_and_payment(biz):
    dist_id = biz.store._product("milk")["distributor_id"]
    confirm_order(biz, [{"product": "milk", "qty": 10, "unit": "packet"}])
    summary = {s["distributor_id"]: s for s in biz.supplier_summary()}[dist_id]
    assert summary["ordered_paise"] == 10 * 2000
    assert summary["due_paise"] == 20000

    action = biz.propose_supplier_payment(dist_id, 120)
    with pytest.raises(StoreError, match="owed only"):
        biz.propose_supplier_payment(dist_id, 300)
    biz.confirm(action["id"])
    summary = {s["distributor_id"]: s for s in biz.supplier_summary()}[dist_id]
    assert summary["paid_paise"] == 12000
    assert summary["due_paise"] == 8000


def test_supplier_payment_cancel_changes_nothing(biz):
    dist_id = biz.store._product("milk")["distributor_id"]
    confirm_order(biz, [{"product": "milk", "qty": 5, "unit": "packet"}])
    action = biz.propose_supplier_payment(dist_id, 50)
    biz.store.cancel_action(action["id"])
    summary = {s["distributor_id"]: s for s in biz.supplier_summary()}[dist_id]
    assert summary["paid_paise"] == 0


def test_top_and_slow_moving_products(biz):
    biz.confirm(biz.propose_bill([{"product": "milk", "qty": 3}])["id"])
    biz.confirm(biz.propose_bill([{"product": "rice", "qty": 2}])["id"])
    top = biz.top_products()
    assert top[0]["product"] == "rice"          # 120.00 beats 75.00
    assert top[1]["product"] == "milk"
    slow = [p["product"] for p in biz.slow_moving()]
    assert slow == ["soap"]                     # only soap is in stock and never sold