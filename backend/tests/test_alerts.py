import json

import pytest
from fastapi.testclient import TestClient

from app.alerts import build_alerts
from app.business import Business
from app.main import app
from app.store import Store


@pytest.fixture
def biz():
    store = Store()
    store.add_distributor("Fresh Dairy")
    store.add_product("milk", unit="packet", quantity=2, reorder_level=5,
                      distributor_id=1)
    store.add_product("rice", unit="kg", quantity=50, reorder_level=10)
    store.add_product("curd", unit="cup", quantity=4, reorder_level=4)
    b = Business(store)
    b.set_price("milk", 25)
    b.set_price("rice", 60)
    b.set_cost("milk", 20)
    b.set_cost("rice", 40)
    return b


def test_empty_shop_has_no_alerts(biz):
    fresh = Business(Store())
    result = build_alerts(fresh, day="2026-12-28")
    assert result["has_alerts"] is False
    assert result["counts"] == {"low_stock": 0, "expiring": 0, "supplier_dues": 0, "khata": 0}
    assert result["today"]["bills"] == 0


def test_low_stock_includes_products_at_or_below_reorder_level(biz):
    result = build_alerts(biz, day="2026-12-28")
    names = [row["product"] for row in result["low_stock"]]
    assert names == ["curd", "milk"]  # rice is well above its level
    milk = next(row for row in result["low_stock"] if row["product"] == "milk")
    assert milk["reorder_level"] == 5 and milk["quantity"] == 2
    assert result["has_alerts"] is True


def test_expiring_and_expired_stock_are_reported(biz):
    biz.set_expiry("milk", "2026-12-30")  # within 7 days of 2026-12-28
    biz.set_expiry("rice", "2026-12-01")  # already expired
    result = build_alerts(biz, day="2026-12-28", expiry_days=7)
    statuses = {row["product"]: row["status"] for row in result["expiring"]}
    assert statuses == {"rice": "expired", "milk": "soon"}


def test_supplier_due_is_ordered_at_cost_minus_paid(biz):
    biz.store.conn.execute(
        "INSERT INTO orders (distributor_id, status, items) VALUES (1, 'placed', ?)",
        (json.dumps([{"product": "milk", "qty": 10}, {"product": "rice", "qty": 2}]),),
    )
    biz.store.conn.commit()
    result = build_alerts(biz, day="2026-12-28")
    assert result["supplier_dues"] == [{
        "distributor_id": 1,
        "name": "Fresh Dairy",
        "due_paise": 10 * 2000 + 2 * 4000,
        "items_without_cost": 0,
    }]


def test_khata_balances_are_listed_largest_first(biz):
    small = biz.add_customer("Ravi")
    big = biz.add_customer("Sita")
    biz.confirm(biz.propose_bill([{"product": "milk", "qty": 1}], payment_mode="credit",
                                 customer_id=small)["id"])
    biz.confirm(biz.propose_bill([{"product": "rice", "qty": 3}], payment_mode="credit",
                                 customer_id=big)["id"])
    result = build_alerts(biz, day="2026-12-28")
    assert [row["name"] for row in result["khata"]] == ["Sita", "Ravi"]
    assert result["khata"][0]["balance_paise"] == 3 * 6000


def test_alerts_change_nothing(biz):
    before = biz.store.check_stock("milk")["quantity"], biz.customers(), biz.prices()
    build_alerts(biz, day="2026-12-28")
    after = biz.store.check_stock("milk")["quantity"], biz.customers(), biz.prices()
    assert before == after


@pytest.fixture
def api(tmp_path, monkeypatch):
    monkeypatch.setenv("KIRANA_DB", str(tmp_path / "alerts.db"))
    with TestClient(app) as client:
        yield client


def test_alerts_route_returns_the_same_structure(api):
    response = api.get("/api/alerts", params={"day": "2026-12-28", "expiry_days": 3})
    assert response.status_code == 200
    body = response.json()
    assert set(body) >= {"day", "has_alerts", "counts", "low_stock", "expiring",
                         "supplier_dues", "khata", "today"}
    assert body["day"] == "2026-12-28"


def test_alerts_route_rejects_a_bad_day(api):
    assert api.get("/api/alerts", params={"day": "28-12-2026"}).status_code == 422