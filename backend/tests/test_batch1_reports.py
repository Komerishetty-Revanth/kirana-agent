import pytest
from fastapi.testclient import TestClient

from app.business import Business
from app.main import app
from app.reports import stock_value
from app.store import Store
from app.voice_reports import handle_cost_or_report


@pytest.fixture
def biz():
    store = Store()
    store.add_product("milk", unit="packet", quantity=10, reorder_level=2)
    store.add_product("rice", unit="kg", quantity=2.5, reorder_level=1)
    b = Business(store)
    b.set_price("milk", 25)
    b.set_cost("milk", 20)
    return b


# ------------------------------------------------------------ stock value
def test_stock_value_is_quantity_times_cost(biz):
    value = stock_value(biz)
    milk = next(item for item in value["items"] if item["product"] == "milk")
    assert milk["value_paise"] == 20000  # 10 packets x Rs 20
    assert value["total_value_paise"] == 20000


def test_product_without_cost_is_counted_not_guessed(biz):
    value = stock_value(biz)
    rice = next(item for item in value["items"] if item["product"] == "rice")
    assert rice["value_paise"] is None
    assert value["products_without_cost"] == 1
    assert value["incomplete"] is True


def test_decimal_quantity_is_valued_exactly(biz):
    biz.set_cost("rice", 40)
    value = stock_value(biz)
    assert value["total_value_paise"] == 20000 + 10000  # 2.5 kg x Rs 40 = Rs 100
    assert value["incomplete"] is False


# ------------------------------------------------------------ cost by voice
def test_cost_by_voice_sets_the_cost_price(biz):
    result = handle_cost_or_report(biz, "rice cost 45", "en")
    assert result["status"] == "report"
    assert result["message"] == "rice cost is set to Rs 45.00."
    assert stock_value(biz)["products_without_cost"] == 0


def test_cost_without_amount_asks_for_it(biz):
    result = handle_cost_or_report(biz, "rice cost", "en")
    assert result["status"] == "needs_verification"
    assert result["question"] == "What is the cost of rice?"


def test_cost_for_unknown_product_asks_which_product(biz):
    result = handle_cost_or_report(biz, "sugar cost 30", "en")
    assert result["status"] == "needs_verification"
    assert result["question"] == "Which product's cost?"


def test_negative_cost_is_refused_as_a_question(biz):
    result = handle_cost_or_report(biz, "rice cost -5", "en")
    assert result["status"] == "needs_verification"


def test_ordinary_stock_sentence_is_not_a_report(biz):
    assert handle_cost_or_report(biz, "2 milk add", "en") is None


# ------------------------------------------------------------ reports by voice
def test_profit_by_voice_after_a_confirmed_sale(biz):
    action = biz.propose_bill([{"product": "milk", "qty": 2}], 0, "cash")
    biz.confirm(action["id"])
    result = handle_cost_or_report(biz, "profit today", "en")
    assert result["status"] == "report"
    assert result["message"] == "Today: sales Rs 50.00, cost Rs 40.00, profit Rs 10.00."


def test_profit_says_when_it_is_an_estimate(biz):
    biz.store.add_product("salt", unit="packet", quantity=5, reorder_level=1)
    biz.set_price("salt", 10)
    action = biz.propose_bill([{"product": "salt", "qty": 1}], 0, "cash")
    biz.confirm(action["id"])
    result = handle_cost_or_report(biz, "profit today", "en")
    assert "estimate" in result["message"]


def test_stock_value_by_voice_lists_missing_costs(biz):
    result = handle_cost_or_report(biz, "stock value", "en")
    assert result["message"] == (
        "Stock value at cost is Rs 200.00. Cost price is missing for 1 product(s)."
    )


def test_report_sentence_is_read_in_hindi(biz):
    result = handle_cost_or_report(biz, "स्टॉक मूल्य", "hi")
    assert result["language"] == "hi"
    assert result["message"].startswith("लागत पर स्टॉक की कीमत")


# ------------------------------------------------------------ HTTP
def test_stock_value_endpoint(tmp_path, monkeypatch):
    monkeypatch.setenv("KIRANA_DB", str(tmp_path / "batch1.db"))
    monkeypatch.delenv("KIRANA_API_TOKEN", raising=False)
    with TestClient(app) as client:
        assert client.post("/api/products", json={"name": "milk", "unit": "packet",
                                                  "quantity": 10}).status_code == 201
        assert client.post("/api/costs", json={"product": "milk", "cost": 20}).status_code == 200
        report = client.get("/api/reports/stock-value").json()
        assert report["total_value_paise"] == 20000
        assert report["incomplete"] is False