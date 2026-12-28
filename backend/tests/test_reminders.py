import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.reminders import add_reminder, complete_reminder, open_reminders
from app.store import Store, StoreError


@pytest.fixture
def store():
    return Store()


def test_add_then_list_shows_the_reminder(store):
    add_reminder(store, "Pay Fresh Dairy", "2026-12-30")
    rows = open_reminders(store, "2026-12-28")
    assert [r["text"] for r in rows] == ["Pay Fresh Dairy"]
    assert rows[0]["status"] == "open"
    assert rows[0]["overdue"] is False


def test_overdue_reminders_are_flagged_and_listed_first(store):
    add_reminder(store, "Later", "2026-12-31")
    add_reminder(store, "Missed", "2026-12-20")
    rows = open_reminders(store, "2026-12-28")
    assert [r["text"] for r in rows] == ["Missed", "Later"]
    assert rows[0]["overdue"] is True and rows[1]["overdue"] is False


def test_text_is_trimmed_and_empty_text_is_refused(store):
    saved = add_reminder(store, "  Call Ravi  ", "2026-12-30")
    assert saved["text"] == "Call Ravi"
    with pytest.raises(StoreError):
        add_reminder(store, "   ", "2026-12-30")


def test_long_text_and_bad_dates_are_refused(store):
    with pytest.raises(StoreError):
        add_reminder(store, "x" * 201, "2026-12-30")
    with pytest.raises(StoreError):
        add_reminder(store, "Pay", "31-12-2026")
    with pytest.raises(StoreError):
        add_reminder(store, "Pay", "2026-02-30")


def test_completing_a_reminder_removes_it_from_the_open_list(store):
    saved = add_reminder(store, "Order dal", "2026-12-29")
    done = complete_reminder(store, saved["id"])
    assert done["status"] == "done"
    assert done["done_at"] is not None
    assert open_reminders(store, "2026-12-28") == []


def test_completing_twice_is_harmless(store):
    saved = add_reminder(store, "Order dal", "2026-12-29")
    first = complete_reminder(store, saved["id"])
    second = complete_reminder(store, saved["id"])
    assert first == second


def test_completing_an_unknown_reminder_fails(store):
    with pytest.raises(StoreError):
        complete_reminder(store, 999)


@pytest.fixture
def api(tmp_path, monkeypatch):
    monkeypatch.setenv("KIRANA_DB", str(tmp_path / "reminders.db"))
    with TestClient(app) as client:
        yield client


def test_route_create_list_and_complete(api):
    created = api.post("/api/reminders", json={"text": "Pay Fresh Dairy", "due_on": "2026-12-30"})
    assert created.status_code == 201
    reminder_id = created.json()["id"]

    listed = api.get("/api/reminders", params={"day": "2026-12-28"}).json()
    assert listed["day"] == "2026-12-28"
    assert [r["id"] for r in listed["reminders"]] == [reminder_id]

    assert api.post(f"/api/reminders/{reminder_id}/done").status_code == 200
    assert api.get("/api/reminders", params={"day": "2026-12-28"}).json()["reminders"] == []


def test_route_rejects_bad_input(api):
    assert api.post("/api/reminders", json={"text": "", "due_on": "2026-12-30"}).status_code == 422
    assert api.post("/api/reminders", json={"text": "Pay", "due_on": "tomorrow"}).status_code == 422
    assert api.post("/api/reminders", json={"text": "   ", "due_on": "2026-12-30"}).status_code == 400


def test_route_unknown_reminder_is_404(api):
    assert api.post("/api/reminders/999/done").status_code == 404