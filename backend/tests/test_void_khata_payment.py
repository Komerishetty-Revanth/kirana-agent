import pytest

from app.business import Business
from app.store import Store, StoreError


@pytest.fixture
def biz():
    store = Store()
    store.add_product("milk", unit="packet", quantity=10, reorder_level=2)
    b = Business(store)
    b.set_price("milk", 25)
    b.add_customer("Ramesh")
    action = b.propose_bill([{"product": "milk", "qty": 2}], 0, "credit", 1, 0)
    b.confirm(action["id"])  # owes Rs 50
    return b


def _payment(biz, amount=20):
    action = biz.propose_payment(1, amount)
    biz.confirm(action["id"])
    return biz.conn.execute(
        "SELECT id FROM khata_entries WHERE kind = 'payment' ORDER BY id DESC LIMIT 1").fetchone()["id"]


def test_void_payment_is_proposed_and_changes_nothing_until_confirmed(biz):
    entry_id = _payment(biz)
    action = biz.propose_void_khata_payment(entry_id)
    assert action["kind"] == "void_khata_payment"
    assert biz.balance_paise(1) == 3000


def test_confirmed_void_puts_the_amount_back_on_the_khata(biz):
    entry_id = _payment(biz)
    biz.confirm(biz.propose_void_khata_payment(entry_id)["id"])
    assert biz.balance_paise(1) == 5000


def test_a_payment_can_only_be_voided_once(biz):
    entry_id = _payment(biz)
    biz.confirm(biz.propose_void_khata_payment(entry_id)["id"])
    with pytest.raises(StoreError):
        biz.propose_void_khata_payment(entry_id)


def test_a_credit_entry_is_not_voided_as_a_payment(biz):
    credit_id = biz.conn.execute(
        "SELECT id FROM khata_entries WHERE kind = 'credit' LIMIT 1").fetchone()["id"]
    with pytest.raises(StoreError):
        biz.propose_void_khata_payment(credit_id)


def test_unknown_entry_is_refused(biz):
    with pytest.raises(StoreError):
        biz.propose_void_khata_payment(999)


def test_statement_skips_the_voided_payment_in_the_running_balance(biz):
    entry_id = _payment(biz)
    biz.confirm(biz.propose_void_khata_payment(entry_id)["id"])
    statement = biz.statement(1)
    assert statement["balance_paise"] == 5000
    voided = [e for e in statement["entries"] if e["id"] == entry_id][0]
    assert voided["voided"] == 1