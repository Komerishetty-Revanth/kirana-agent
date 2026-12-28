"""Regression tests: purchase unit conversion and float-safe stock quantities."""

import pytest

from app.business import Business
from app.purchases import confirm_business_action, propose_purchase
from app.store import Store, StoreError


@pytest.fixture
def biz():
    store = Store()
    b = Business(store)
    store.add_product("milk", unit="packet", quantity=4, reorder_level=2)
    store.add_product("rice", unit="kg", quantity=0, reorder_level=5)
    b.set_unit_conversion("rice", "bag", 25)
    return b


def _cost(biz, product):
    row = biz.conn.execute(
        "SELECT pc.cost_paise FROM product_costs pc JOIN products p ON p.id = pc.product_id "
        "WHERE p.name = ?", (product,)).fetchone()
    return row["cost_paise"] if row else None


def _price(biz, product):
    row = biz.conn.execute(
        "SELECT pp.price_paise FROM product_prices pp JOIN products p ON p.id = pp.product_id "
        "WHERE p.name = ?", (product,)).fetchone()
    return row["price_paise"] if row else None


# ------------------------------------------------------------ float-safe stock
def test_selling_exactly_the_stock_on_hand_is_allowed_despite_float_residue(biz):
    biz.store.add_product("sugar", unit="kg", quantity=0.3, reorder_level=0)
    biz.store._move_stock("sugar", -0.1, "sale")
    biz.store._move_stock("sugar", -0.2, "sale")  # 0.3 - 0.1 - 0.2 is -2.7e-17 in floats
    assert biz.store._product("sugar")["quantity"] == 0


def test_selling_more_than_stock_is_still_refused(biz):
    biz.store.add_product("sugar", unit="kg", quantity=0.3, reorder_level=0)
    with pytest.raises(StoreError):
        biz.store._move_stock("sugar", -0.31, "sale")
    assert biz.store._product("sugar")["quantity"] == 0.3


# ------------------------------------------------------------ purchase units
def test_purchase_in_bags_adds_kilograms_and_converts_rate_per_kg(biz):
    action = propose_purchase(biz, [{"product": "rice", "qty": 2, "unit": "bag", "rate": 1000}])
    assert "50 kg rice (2 bag on the bill)" in action["preview"]
    confirm_business_action(biz, action["id"])
    assert biz.store._product("rice")["quantity"] == 50  # 2 bags x 25 kg
    assert _cost(biz, "rice") == 4000  # Rs 1000 per bag = Rs 40 per kg


def test_purchase_selling_price_is_converted_to_the_product_unit(biz):
    action = propose_purchase(biz, [{"product": "rice", "qty": 1, "unit": "bag",
                                     "rate": 1000, "selling_price": 1250}])
    confirm_business_action(biz, action["id"])
    assert biz.store._product("rice")["quantity"] == 25
    assert _price(biz, "rice") == 5000  # Rs 1250 per bag = Rs 50 per kg


def test_purchase_in_a_unit_with_no_conversion_is_refused(biz):
    with pytest.raises(StoreError, match="Tell me how many"):
        propose_purchase(biz, [{"product": "rice", "qty": 1, "unit": "box", "rate": 500}])


def test_purchase_with_same_unit_or_no_unit_is_unchanged(biz):
    action = propose_purchase(biz, [{"product": "milk", "qty": 3, "unit": "packet", "rate": 20}])
    confirm_business_action(biz, action["id"])
    assert biz.store._product("milk")["quantity"] == 7
    assert _cost(biz, "milk") == 2000

    action = propose_purchase(biz, [{"product": "milk", "qty": 1, "rate": 22}])
    confirm_business_action(biz, action["id"])
    assert biz.store._product("milk")["quantity"] == 8


def test_unit_name_case_difference_is_not_a_mismatch(biz):
    action = propose_purchase(biz, [{"product": "milk", "qty": 2, "unit": "Packet", "rate": 20}])
    confirm_business_action(biz, action["id"])
    assert biz.store._product("milk")["quantity"] == 6


def test_new_product_keeps_the_unit_given_on_the_bill(biz):
    action = propose_purchase(biz, [{"product": "dal", "qty": 4, "unit": "packet", "rate": 90}])
    confirm_business_action(biz, action["id"])
    row = biz.store._product("dal")
    assert (row["quantity"], row["unit"]) == (4, "packet")