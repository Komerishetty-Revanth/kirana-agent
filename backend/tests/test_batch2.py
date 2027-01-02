"""Batch 2: bill receipts, shop expenses and Khata payment reminders."""

from datetime import timedelta

import pytest
from fastapi.testclient import TestClient

from app.business import Business, _today_ist
from app.expenses import Expenses
from app.khata_reminders import due_reminders, message_for, whatsapp_link
from app.main import app
from app.receipts import receipt_text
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


def _confirm_bill(b, lines, **kwargs):
    action = b.propose_bill(lines, **kwargs)
    return b.confirm(action["id"])["result"]["sale_id"]


# ------------------------------------------------------------------ receipts

def test_receipt_lists_items_totals_and_payment(biz):
    sale_id = _confirm_bill(biz, [{"product": "milk", "qty": 2}], discount=5, payment_mode="cash")
    text = receipt_text(biz, sale_id)
    assert f"BILL #{sale_id}" in text
    assert "2 packet milk" in text
    assert "Rs 25.00 x 2 = Rs 50.00" in text
    assert "Discount: Rs 5.00" in text
    assert "Total: Rs 45.00" in text
    assert "Paid (Cash): Rs 45.00" in text
    assert "Khata" not in text  # no customer, no Khata lines


def test_credit_receipt_shows_owed_and_balance(biz):
    customer_id = biz.add_customer("Ravi", "9876543210")
    sale_id = _confirm_bill(biz, [{"product": "rice", "qty": 2}], payment_mode="credit",
                            customer_id=customer_id, paid=20)
    text = receipt_text(biz, sale_id)
    assert "Customer: Ravi" in text
    assert "Total: Rs 121.00" in text
    assert "Added to Khata: Rs 101.00" in text
    assert "Khata balance now: Rs 101.00" in text


def test_voided_bill_is_marked_on_its_receipt(biz):
    sale_id = _confirm_bill(biz, [{"product": "milk", "qty": 1}])
    biz.store.conn.execute("UPDATE sales SET voided_at = '2027-01-02 08:00:00' WHERE id = ?", (sale_id,))
    assert "*** VOIDED ***" in receipt_text(biz, sale_id)


def test_receipt_for_unknown_bill_is_refused(biz):
    with pytest.raises(StoreError):
        receipt_text(biz, 999)


# ------------------------------------------------------------------ expenses

@pytest.fixture
def exp(biz):
    return Expenses(biz)


def test_proposing_an_expense_saves_nothing(exp):
    action = exp.propose("Electricity", 1250.5, "2027-01-02", "December bill")
    assert action["kind"] == "expense"
    assert exp.for_day("2027-01-02")["expenses"] == []


def test_confirming_an_expense_saves_it_once(exp):
    action = exp.propose("Rent", 8000, "2027-01-02")
    result = exp.confirm(action["id"])
    assert result["result"]["expense_id"] > 0
    day = exp.for_day("2027-01-02")
    assert day["total_paise"] == 800000
    assert day["expenses"][0]["category"] == "Rent"
    with pytest.raises(StoreError):
        exp.confirm(action["id"])  # second confirm is refused
    assert len(exp.for_day("2027-01-02")["expenses"]) == 1


def test_expense_does_not_touch_stock_or_khata(biz, exp):
    before = biz.store.check_stock("milk")["quantity"]
    exp.confirm(exp.propose("Transport", 120)["id"])
    assert biz.store.check_stock("milk")["quantity"] == before
    assert biz.outstanding_paise() == 0


@pytest.mark.parametrize("category, amount, day, message", [
    ("", 10, None, "Say what"),
    ("x" * 41, 10, None, "at most 40"),
    ("Rent", 0, None, "more than zero"),
    ("Rent", 10, "02-01-2027", "must look like"),
])
def test_bad_expense_input_is_refused(exp, category, amount, day, message):
    with pytest.raises(StoreError, match=message):
        exp.propose(category, amount, day)


def test_a_bill_action_cannot_be_confirmed_as_an_expense(biz, exp):
    bill = biz.propose_bill([{"product": "milk", "qty": 1}])
    with pytest.raises(StoreError, match="not an expense"):
        exp.confirm(bill["id"])


# ------------------------------------------------------------------ reminders

def test_reminders_list_only_customers_who_owe(biz):
    ravi = biz.add_customer("Ravi", "9876543210")
    asha = biz.add_customer("Asha")
    _confirm_bill(biz, [{"product": "milk", "qty": 2}], payment_mode="credit",
                  customer_id=ravi, paid=0)
    _confirm_bill(biz, [{"product": "milk", "qty": 1}], payment_mode="credit",
                  customer_id=asha, paid=0)
    biz.confirm(biz.propose_payment(asha, 25)["id"])  # Asha has paid up
    names = [row["name"] for row in due_reminders(biz)]
    assert names == ["Ravi"]


def test_days_waiting_counts_from_first_credit_when_never_paid(biz):
    ravi = biz.add_customer("Ravi", "9876543210")
    _confirm_bill(biz, [{"product": "milk", "qty": 2}], payment_mode="credit",
                  customer_id=ravi, paid=0)
    later = (_today_ist() + timedelta(days=9)).isoformat()
    row = due_reminders(biz, today=later)[0]
    assert row["days_waiting"] == 9
    assert row["waiting_since"] == "first credit"
    assert due_reminders(biz, min_days=10, today=later) == []


def test_reminder_message_and_link_use_the_chosen_language(biz):
    ravi = biz.add_customer("Ravi", "9876543210")
    _confirm_bill(biz, [{"product": "milk", "qty": 2}], payment_mode="credit",
                  customer_id=ravi, paid=0)
    row = due_reminders(biz, lang="hi")[0]
    assert row["message"] == message_for("Ravi", 5000, "hi")
    assert "Rs 50.00" in row["message"]
    assert row["whatsapp_url"].startswith("https://wa.me/919876543210?text=")


def test_whatsapp_link_rules():
    assert whatsapp_link(None, "hi") is None
    assert whatsapp_link("12345", "hi") is None
    assert whatsapp_link("98765 43210", "hi").startswith("https://wa.me/919876543210?")
    assert whatsapp_link("+91 98765 43210", "hi").startswith("https://wa.me/919876543210?")


def test_unknown_language_falls_back_to_english(biz):
    ravi = biz.add_customer("Ravi")
    _confirm_bill(biz, [{"product": "milk", "qty": 1}], payment_mode="credit",
                  customer_id=ravi, paid=0)
    assert due_reminders(biz, lang="fr")[0]["message"] == message_for("Ravi", 2500, "en")


# ------------------------------------------------------------------ API

@pytest.fixture
def api(tmp_path, monkeypatch):
    monkeypatch.setenv("KIRANA_DB", str(tmp_path / "batch2.db"))
    with TestClient(app) as client:
        yield client


def _seed_api(client):
    store = client.app.state.store
    store.add_product("milk", unit="packet", quantity=10, reorder_level=2)
    Business(store).set_price("milk", 25)


def test_api_receipt_is_plain_text(api):
    _seed_api(api)
    sale = api.post("/api/bills", json={"lines": [{"product": "milk", "qty": 2}],
                                        "payment_mode": "cash"}).json()["action"]
    assert api.post(f"/api/business/actions/{sale['id']}/confirm").status_code == 200
    sale_id = api.get("/api/sales").json()[0]["id"]
    response = api.get(f"/api/sales/{sale_id}/receipt")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/plain")
    assert "Total: Rs 50.00" in response.text
    assert api.get("/api/sales/999/receipt").status_code == 400


def test_api_expense_needs_a_confirm(api):
    proposed = api.post("/api/expenses", json={"category": "Rent", "amount": 8000,
                                               "expense_on": "2027-01-02"}).json()
    assert proposed["status"] == "awaiting_confirmation"
    assert api.get("/api/expenses", params={"day": "2027-01-02"}).json()["total_paise"] == 0
    action_id = proposed["action"]["id"]
    assert api.post(f"/api/expenses/actions/{action_id}/confirm").status_code == 200
    day = api.get("/api/expenses", params={"day": "2027-01-02"}).json()
    assert day["total_paise"] == 800000
    assert api.post(f"/api/expenses/actions/{action_id}/confirm").status_code == 400


def test_api_cancelled_expense_is_never_saved(api):
    action = api.post("/api/expenses", json={"category": "Tea", "amount": 40,
                                             "expense_on": "2027-01-02"}).json()["action"]
    assert api.post(f"/api/business/actions/{action['id']}/cancel").status_code == 200
    assert api.get("/api/expenses", params={"day": "2027-01-02"}).json()["expenses"] == []


def test_api_rejects_bad_expense_input(api):
    assert api.post("/api/expenses", json={"category": "", "amount": 10}).status_code == 422
    assert api.post("/api/expenses", json={"category": "Rent", "amount": -1}).status_code == 422
    assert api.post("/api/expenses", json={"category": "Rent", "amount": 10,
                                           "expense_on": "yesterday"}).status_code == 422


def test_api_reminders_return_message_and_link(api):
    _seed_api(api)
    customer = api.post("/api/customers", json={"name": "Ravi", "phone": "9876543210"})
    assert customer.status_code == 201
    api.post("/api/bills", json={"lines": [{"product": "milk", "qty": 1}],
                                 "payment_mode": "credit", "customer_id": customer.json()["id"],
                                 "paid": 0})
    store = api.app.state.store
    pending = store.conn.execute("SELECT id FROM pending_actions WHERE kind = 'bill'").fetchone()[0]
    api.post(f"/api/business/actions/{pending}/confirm")
    rows = api.get("/api/khata/reminders", params={"lang": "te"}).json()
    assert rows[0]["name"] == "Ravi"
    assert rows[0]["whatsapp_url"].startswith("https://wa.me/919876543210?text=")
    assert api.get("/api/khata/reminders", params={"lang": "xx"}).status_code == 422