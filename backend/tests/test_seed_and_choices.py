from app.parser import parse_utterance
from app.seed import seed
from app.store import Store


def test_unclear_quantity_returns_tap_choices():
    store = Store(":memory:")
    store.add_product("milk", "packet", 5, 2)
    result = store.propose_from_parse(parse_utterance("2 or 3 milk add", store.product_names()))
    assert result["status"] == "needs_verification"
    assert result["choices"] == [{"label": "2", "value": 2.0}, {"label": "3", "value": 3.0}]


def test_other_verification_questions_have_no_choices():
    store = Store(":memory:")
    result = store.propose_from_parse(parse_utterance("milk add", []))
    assert result["status"] == "needs_verification"
    assert result["choices"] == []


def test_seed_is_idempotent_and_records_opening_stock():
    store = Store(":memory:")
    first = seed(store)
    assert first["products"] == 9 and first["distributors"] == 2
    second = seed(store)
    assert second == {"distributors": 0, "groups": 0, "products": 0}
    milk = next(p for p in store.products() if p["name"] == "milk")
    assert milk["quantity"] == 20
    assert any(entry["product"] == "milk" and entry["reason"] == "stock_in"
               for entry in store.stock_history(500))
    assert [p for p in store.low_stock() if p["name"] == "cool drink"]