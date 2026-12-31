import pytest

from app.business import Business
from app.purchases import confirm_business_action, list_purchases, propose_purchase, propose_void_purchase
from app.store import Store, StoreError
from app.voice_business import BUSINESS_KINDS


@pytest.fixture
def biz():
    return Business(Store())


def _buy(biz, qty, rate=None, unit=None):
    line = {"product": "rice", "qty": qty}
    if rate is not None:
        line["rate"] = rate
    if unit:
        line["unit"] = unit
    action = propose_purchase(biz, [line], "Wholesale")
    return confirm_business_action(biz, action["id"])["result"]["purchase_id"]


def _sell(biz, qty):
    biz.set_price("rice", 60)
    action = biz.propose_bill([{"product": "rice", "qty": qty}], 0, "cash")
    biz.confirm(action["id"])


def _cost(biz):
    return [p for p in biz.prices() if p["product"] == "rice"][0]["cost_paise"]


def test_void_is_proposed_and_changes_nothing_until_confirmed(biz):
    purchase_id = _buy(biz, 10, rate=40, unit="kg")
    action = propose_void_purchase(biz, purchase_id)
    assert action["kind"] == "void_purchase"
    assert biz.store.check_stock("rice")["quantity"] == 10


def test_confirmed_void_takes_the_stock_and_the_cost_back(biz):
    purchase_id = _buy(biz, 10, rate=40, unit="kg")
    assert _cost(biz) == 4000
    confirm_business_action(biz, propose_void_purchase(biz, purchase_id)["id"])
    assert biz.store.check_stock("rice")["quantity"] == 0
    assert _cost(biz) is None


def test_void_restores_the_cost_that_was_there_before(biz):
    _buy(biz, 10, rate=40, unit="kg")
    second = _buy(biz, 5, rate=50)
    assert _cost(biz) == 5000
    confirm_business_action(biz, propose_void_purchase(biz, second)["id"])
    assert biz.store.check_stock("rice")["quantity"] == 10
    assert _cost(biz) == 4000


def test_void_is_refused_when_the_stock_was_already_sold(biz):
    purchase_id = _buy(biz, 10, rate=40, unit="kg")
    _sell(biz, 4)
    with pytest.raises(StoreError):
        propose_void_purchase(biz, purchase_id)
    assert biz.store.check_stock("rice")["quantity"] == 6


def test_a_purchase_can_only_be_voided_once(biz):
    purchase_id = _buy(biz, 10, rate=40, unit="kg")
    confirm_business_action(biz, propose_void_purchase(biz, purchase_id)["id"])
    with pytest.raises(StoreError):
        propose_void_purchase(biz, purchase_id)


def test_unknown_purchase_is_refused(biz):
    with pytest.raises(StoreError):
        propose_void_purchase(biz, 999)


def test_recent_list_shows_the_void(biz):
    purchase_id = _buy(biz, 10, rate=40, unit="kg")
    assert list_purchases(biz)[0]["voided_at"] is None
    confirm_business_action(biz, propose_void_purchase(biz, purchase_id)["id"])
    assert list_purchases(biz)[0]["voided_at"] is not None


def test_void_purchase_is_a_business_action_kind():
    assert "void_purchase" in BUSINESS_KINDS