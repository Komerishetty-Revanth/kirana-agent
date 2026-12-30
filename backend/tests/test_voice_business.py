import pytest

from app.business import Business
from app.store import Store
from app.voice_business import BUSINESS_KINDS, handle_business_voice, parse_business


@pytest.fixture
def biz():
    store = Store()
    store.add_product("milk", unit="packet", quantity=10, reorder_level=2)
    store.add_product("rice", unit="kg", quantity=5, reorder_level=1)
    b = Business(store)
    b.set_price("milk", 25)
    b.add_customer("Ramesh")
    return b


def test_stock_sentence_is_not_a_business_intent():
    assert parse_business("2 milk", ["milk"], ["Ramesh"]) is None


def test_bill_on_credit_for_a_known_customer():
    intent = parse_business("Ramesh bill 2 milk credit", ["milk"], ["Ramesh"])
    assert intent.kind == "bill"
    assert intent.mode == "credit"
    assert intent.customer == "Ramesh"
    assert intent.lines == [{"product": "milk", "qty": 2}]
    assert intent.question is None


def test_credit_bill_without_customer_asks_whose_khata():
    intent = parse_business("bill 2 milk credit", ["milk"], ["Ramesh"])
    assert intent.question == "Whose Khata should this go to?"


def test_bill_with_missing_quantity_asks_how_many():
    intent = parse_business("bill milk", ["milk"], ["Ramesh"])
    assert intent.question == "How many milk?"


def test_upi_bill_needs_no_customer():
    intent = parse_business("bill 1 milk upi", ["milk"], ["Ramesh"])
    assert intent.mode == "upi"
    assert intent.customer is None


def test_payment_from_a_known_customer():
    intent = parse_business("Ramesh paid 20", ["milk"], ["Ramesh"])
    assert intent.kind == "khata_payment"
    assert intent.customer == "Ramesh"
    assert intent.amount == 20


def test_payment_without_customer_asks_who_paid():
    intent = parse_business("paid 20", ["milk"], ["Ramesh"])
    assert intent.question == "Which customer paid?"


def test_voice_bill_is_proposed_then_saved_only_on_confirm(biz):
    result = handle_business_voice(biz, "Ramesh bill 2 milk credit")
    assert result["status"] == "awaiting_confirmation"
    assert result["action"]["kind"] in BUSINESS_KINDS
    assert biz.store.check_stock("milk")["quantity"] == 10          # nothing saved yet

    biz.confirm(result["action"]["id"])
    assert biz.store.check_stock("milk")["quantity"] == 8
    assert biz.balance_paise(biz._customer(1)["id"]) == 5000        # 2 x 25.00 owed


def test_voice_payment_is_refused_when_more_than_owed(biz):
    bill = handle_business_voice(biz, "Ramesh bill 1 milk credit")
    biz.confirm(bill["action"]["id"])
    result = handle_business_voice(biz, "Ramesh paid 500")
    assert result["status"] == "needs_verification"
    assert "owes only" in result["question"]


def test_stock_sentence_returns_none_from_handler(biz):
    assert handle_business_voice(biz, "milk 2 packets add") is None


def test_discount_is_read_from_the_bill_sentence():
    intent = parse_business("Ramesh bill 2 milk credit discount 5", ["milk"], ["Ramesh"])
    assert intent.kind == "bill"
    assert intent.lines == [{"product": "milk", "qty": 2}]
    assert intent.discount == 5
    assert intent.question is None


def test_paid_now_is_read_for_a_credit_bill():
    intent = parse_business("Ramesh bill 2 milk credit paid 20", ["milk"], ["Ramesh"])
    assert intent.mode == "credit"
    assert intent.lines == [{"product": "milk", "qty": 2}]
    assert intent.paid == 20
    assert intent.question is None


def test_paid_now_is_ignored_for_a_cash_bill():
    intent = parse_business("bill 2 milk paid 20", ["milk"], [])
    assert intent.mode == "cash"
    assert intent.lines == [{"product": "milk", "qty": 2}]
    assert intent.paid is None


def test_discount_reaches_the_pending_bill(biz):
    result = handle_business_voice(biz, "Ramesh bill 2 milk credit discount 5")
    assert result["status"] == "awaiting_confirmation"