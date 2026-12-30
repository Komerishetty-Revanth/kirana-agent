import pytest

from app.business import Business
from app.store import Store, StoreError
from app.voice_business import BUSINESS_KINDS


@pytest.fixture
def biz():
    store = Store()
    store.add_product("milk", unit="packet", quantity=10, reorder_level=2)
    b = Business(store)
    b.set_price("milk", 25)
    b.add_customer("Ramesh")
    return b


def _sell_on_credit(biz):
    action = biz.propose_bill([{"product": "milk", "qty": 2}], 0, "credit", 1, 0)
    result = biz.confirm(action["id"])
    return result["result"]["sale_id"]


def test_void_is_proposed_and_changes_nothing_until_confirmed(biz):
    sale_id = _sell_on_credit(biz)
    action = biz.propose_void_sale(sale_id)
    assert action["kind"] == "void_sale"
    assert biz.store.check_stock("milk")["quantity"] == 8
    assert biz.balance_paise(1) == 5000


def test_confirmed_void_puts_stock_back_and_clears_the_khata(biz):
    sale_id = _sell_on_credit(biz)
    action = biz.propose_void_sale(sale_id)
    biz.confirm(action["id"])
    assert biz.store.check_stock("milk")["quantity"] == 10
    assert biz.balance_paise(1) == 0
    assert biz.day_summary()["bills"] == 0
    row = biz.conn.execute("SELECT voided_at FROM sales WHERE id = ?", (sale_id,)).fetchone()
    assert row["voided_at"] is not None


def test_a_sale_can_only_be_voided_once(biz):
    sale_id = _sell_on_credit(biz)
    biz.confirm(biz.propose_void_sale(sale_id)["id"])
    with pytest.raises(StoreError):
        biz.propose_void_sale(sale_id)


def test_statement_running_balance_skips_the_voided_credit(biz):
    sale_id = _sell_on_credit(biz)
    biz.confirm(biz.propose_void_sale(sale_id)["id"])
    assert biz.statement(1)["balance_paise"] == 0


def test_unknown_sale_is_refused(biz):
    with pytest.raises(StoreError):
        biz.propose_void_sale(999)


def test_void_is_a_business_action_kind():
    assert "void_sale" in BUSINESS_KINDS