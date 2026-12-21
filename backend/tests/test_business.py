import pytest
from fastapi.testclient import TestClient

from app.business import Business, to_paise
from app.store import Store, StoreError


@pytest.fixture
def biz():
    store = Store()
    store.add_product("milk", unit="packet", quantity=10, reorder_level=2)
    store.add_product("rice", unit="kg", quantity=5, reorder_level=1)
    b = Business(store)
    b.set_price("milk", 25)
    b.set_price("rice", 60.5)
    return b


def stock(b, name):
    return b.store.check_stock(name)["quantity"]


def test_to_paise_is_exact():
    assert to_paise(0.1) * 3 == 30  # no 0.30000000000000004
    assert to_paise("60.50") == 6050


def test_proposing_a_bill_changes_nothing(biz):
    action = biz.propose_bill([{"product": "milk", "qty": 2}])
    assert action["kind"] == "bill"
    assert stock(biz, "milk") == 10
    assert biz.sales() == []


def test_cash_bill_totals_reduces_stock_and_records_sale(biz):
    action = biz.propose_bill(
        [{"product": "milk", "qty": 2}, {"product": "rice", "qty": 1.5}],
        discount=5, payment_mode="cash",
    )
    # 2 x 25.00 = 50.00; 1.5 x 60.50 = 90.75; subtotal 140.75; discount 5.00 -> 135.75
    out = biz.confirm(action["id"])
    sale = biz.sales()[0]
    assert sale["subtotal_paise"] == 14075
    assert sale["total_paise"] == 13575
    assert sale["paid_paise"] == 13575
    assert stock(biz, "milk") == 8
    assert stock(biz, "rice") == 3.5
    assert out["result"]["sale_id"] == sale["id"]


def test_bill_larger_than_stock_is_rejected_and_nothing_changes(biz):
    action = biz.propose_bill([{"product": "rice", "qty": 9}])
    with pytest.raises(StoreError, match="Only 5 kg of rice"):
        biz.confirm(action["id"])
    assert stock(biz, "rice") == 5
    assert biz.sales() == []
    assert biz.store.get_action(action["id"])["status"] == "pending"


def test_missing_price_is_explained(biz):
    biz.store.add_product("bread", unit="packet", quantity=3)
    with pytest.raises(StoreError, match="Set a price for bread first"):
        biz.propose_bill([{"product": "bread", "qty": 1}])


def test_discount_cannot_exceed_the_bill(biz):
    with pytest.raises(StoreError, match="Discount"):
        biz.propose_bill([{"product": "milk", "qty": 1}], discount=100)


def test_credit_bill_records_khata_balance_and_payment_reduces_it(biz):
    cust = biz.add_customer("Ramesh")
    action = biz.propose_bill(
        [{"product": "milk", "qty": 4}], payment_mode="credit", customer_id=cust, paid=30,
    )
    # total 100.00, paid 30.00 -> owes 70.00
    biz.confirm(action["id"])
    assert biz.balance_paise(cust) == 7000

    pay = biz.propose_payment(cust, 20, note="cash")
    biz.confirm(pay["id"])
    assert biz.balance_paise(cust) == 5000
    statement = biz.statement(cust)
    assert [e["running_balance_paise"] for e in statement["entries"]] == [7000, 5000]


def test_payment_more_than_owed_is_refused(biz):
    cust = biz.add_customer("Ramesh")
    action = biz.propose_bill([{"product": "milk", "qty": 1}], payment_mode="credit", customer_id=cust)
    biz.confirm(action["id"])
    with pytest.raises(StoreError, match="owes only Rs 25.00"):
        biz.propose_payment(cust, 30)


def test_credit_needs_a_customer(biz):
    with pytest.raises(StoreError, match="Credit needs a customer"):
        biz.propose_bill([{"product": "milk", "qty": 1}], payment_mode="credit")


def test_cancelled_bill_changes_nothing(biz):
    action = biz.propose_bill([{"product": "milk", "qty": 2}])
    biz.store.cancel_action(action["id"])
    with pytest.raises(StoreError):
        biz.confirm(action["id"])
    assert stock(biz, "milk") == 10
    assert biz.sales() == []


    with pytest.raises(StoreError, match="not a sales, Khata or supplier action"):
        biz.store.cancel_action(action["id"])
    action = biz.store._propose("add", {"items": [{"product": "milk", "qty": 5}]}, "Add 5 milk")
    with pytest.raises(StoreError, match="not a sales or Khata"):
        biz.confirm(action["id"])
    assert stock(biz, "milk") == 10


def test_day_summary_counts_cash_upi_and_credit(biz):
    cust = biz.add_customer("Ramesh")
    biz.confirm(biz.propose_bill([{"product": "milk", "qty": 2}], payment_mode="cash")["id"])
    biz.confirm(biz.propose_bill([{"product": "milk", "qty": 1}], payment_mode="upi")["id"])
    biz.confirm(biz.propose_bill(
        [{"product": "milk", "qty": 1}], payment_mode="credit", customer_id=cust)["id"])

    summary = biz.day_summary()
    assert summary["bills"] == 3
    assert summary["total_paise"] == 10000
    assert summary["by_mode_paise"] == {"cash": 5000, "upi": 2500, "credit": 2500}
    assert summary["outstanding_credit_paise"] == 2500


def test_bills_and_khata_over_the_api(tmp_path, monkeypatch):
    monkeypatch.setenv("KIRANA_DB", str(tmp_path / "business.db"))
    monkeypatch.delenv("KIRANA_API_TOKEN", raising=False)
    from app.main import app

    with TestClient(app) as client:
        client.post("/api/products", json={"name": "milk", "unit": "packet", "quantity": 10, "reorder_level": 2})
        client.post("/api/prices", json={"product": "milk", "price": 25})
        customer = client.post("/api/customers", json={"name": "Ramesh"}).json()["id"]
        proposal = client.post("/api/bills", json={
            "lines": [{"product": "milk", "qty": 2}],
            "payment_mode": "credit", "customer_id": customer, "paid": 10,
        }).json()["action"]
        assert client.post(f"/api/business/actions/{proposal['id']}/confirm").status_code == 200

        statement = client.get(f"/api/customers/{customer}/statement").json()
        assert statement["balance_paise"] == 4000
        assert client.get("/api/sales").json()[0]["total_paise"] == 5000
        assert client.get("/api/sales/summary").json()["bills"] == 1
            