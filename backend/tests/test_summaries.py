import pytest
from fastapi.testclient import TestClient

from app.business import Business, _today_ist
from app.main import app
from app.store import Store
from app.summaries import build_summary


@pytest.fixture
def biz():
    store = Store()
    store.add_product("milk", unit="packet", quantity=10, reorder_level=3)
    b = Business(store)
    b.set_price("milk", 25)
    b.set_cost("milk", 20)
    return b


def test_morning_reports_yesterday_and_the_attention_list(biz):
    day = "2026-12-28"
    result = build_summary(biz, "morning", day)
    assert result["kind"] == "morning"
    assert result["day"] == day
    assert result["yesterday"]["day"] == "2026-12-27"
    assert result["yesterday"]["bills"] == 0
    assert "attention" in result and result["attention"]["day"] == day


def test_closing_reports_today_sales_and_profit(biz):
    today = _today_ist().isoformat()
    action = biz.propose_bill([{"product": "milk", "qty": 2}], payment_mode="cash")
    biz.confirm(action["id"])

    result = build_summary(biz, "closing")
    assert result["kind"] == "closing"
    assert result["day"] == today
    assert result["today"]["bills"] == 1
    assert result["today"]["total_paise"] == 2 * 2500
    assert result["profit"]["gross_profit_paise"] == 2 * (2500 - 2000)
    assert result["profit"]["estimated"] is False


def test_closing_marks_profit_as_estimate_without_cost(biz):
    biz.store.add_product("bread", unit="packet", quantity=5, reorder_level=1)
    biz.set_price("bread", 40)  # no cost price on purpose
    action = biz.propose_bill([{"product": "bread", "qty": 1}], payment_mode="cash")
    biz.confirm(action["id"])
    result = build_summary(biz, "closing")
    assert result["profit"]["estimated"] is True
    assert result["profit"]["lines_without_cost"] == 1


def test_summaries_change_nothing(biz):
    before = biz.store.check_stock("milk")["quantity"], biz.customers()
    build_summary(biz, "morning")
    build_summary(biz, "closing")
    assert before == (biz.store.check_stock("milk")["quantity"], biz.customers())


@pytest.fixture
def api(tmp_path, monkeypatch):
    monkeypatch.setenv("KIRANA_DB", str(tmp_path / "summaries.db"))
    with TestClient(app) as client:
        yield client


def test_summary_route_returns_morning_and_closing(api):
    morning = api.get("/api/summaries/morning", params={"day": "2026-12-28"})
    assert morning.status_code == 200
    assert morning.json()["yesterday"]["day"] == "2026-12-27"

    closing = api.get("/api/summaries/closing", params={"day": "2026-12-28"})
    assert closing.status_code == 200
    assert set(closing.json()) >= {"kind", "day", "today", "profit", "attention"}


def test_summary_route_rejects_unknown_kind(api):
    assert api.get("/api/summaries/weekly").status_code == 422