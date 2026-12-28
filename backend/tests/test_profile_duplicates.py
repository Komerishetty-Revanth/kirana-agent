"""Regression tests: renaming a distributor or customer to a taken name gives a clear error, not a 500."""

import pytest

from app import profile
from app.business import Business
from app.store import Store, StoreError


@pytest.fixture
def biz():
    store = Store()
    return Business(store)


def test_renaming_a_customer_to_a_taken_name_is_refused(biz):
    biz.add_customer("Ramesh")
    second = biz.add_customer("Suresh")
    with pytest.raises(StoreError, match="already exists"):
        profile.update_customer(biz, second, "Ramesh", None)
    names = [row["name"] for row in biz.customers()]
    assert names == ["Ramesh", "Suresh"]  # nothing changed


def test_renaming_a_distributor_to_a_taken_name_is_refused(biz):
    biz.store.add_distributor("Sri Lakshmi Traders")
    second = biz.store.add_distributor("Venkateswara Beverages")
    with pytest.raises(StoreError, match="already exists"):
        profile.update_distributor(biz, second, "Sri Lakshmi Traders", None, None)
    names = [row["name"] for row in biz.store.distributors()]
    assert sorted(names) == ["Sri Lakshmi Traders", "Venkateswara Beverages"]


def test_renaming_to_a_free_name_still_works(biz):
    customer = biz.add_customer("Ramesh")
    result = profile.update_customer(biz, customer, "Ramesh Kumar", "9100000000")
    assert result == {"id": customer, "name": "Ramesh Kumar"}