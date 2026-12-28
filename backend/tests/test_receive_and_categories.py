import pytest

from app.store import Store, StoreError


@pytest.fixture
def store(tmp_path):
    s = Store(str(tmp_path / "rc.db"))
    yield s
    s.conn.close()


def test_receive_for_a_deleted_order_is_refused_and_changes_nothing(store):
    store.add_distributor("Sharma")
    store.add_product("milk", "packet", 1, 5, 1)
    before = store.product_names()
    before_qty = store.conn.execute("SELECT quantity FROM products WHERE name='milk'").fetchone()[0]

    payload = {"items": [{
        "product": "milk", "qty": 4, "received": 4, "order_id": 999,
        "previously_received": 0, "ordered": 4, "short": 0,
    }]}
    with pytest.raises(StoreError, match="no longer on record"):
        with store.conn:
            store._apply_receive(payload)

    after_qty = store.conn.execute("SELECT quantity FROM products WHERE name='milk'").fetchone()[0]
    assert after_qty == before_qty
    assert before == store.product_names()


def test_categories_takes_no_unused_parameter():
    import inspect
    from app import main

    assert list(inspect.signature(main.categories).parameters) == []