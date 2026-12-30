from datetime import timedelta

import pytest

from app.business import Business, _today_ist
from app.store import Store
from app.voice_business import handle_business_voice
from app.voice_remainders import parse_reminder


@pytest.fixture
def biz():
    store = Store()
    store.add_product("milk", unit="packet", quantity=10, reorder_level=3)
    return Business(store)


def test_iso_date_and_text_are_read_from_the_sentence():
    intent = parse_reminder("remind me to pay Fresh Dairy on 2026-12-31", "en")
    assert intent.text == "pay Fresh Dairy"
    assert intent.due_on == "2026-12-31"
    assert intent.question is None


def test_tomorrow_means_the_next_india_day():
    intent = parse_reminder("remind me tomorrow to call Ravi", "en")
    assert intent.due_on == (_today_ist() + timedelta(days=1)).isoformat()
    assert intent.text == "call Ravi"


def test_missing_date_is_asked_for_and_nothing_is_saved_yet():
    intent = parse_reminder("remind me to call Ravi", "en")
    assert intent.text == "call Ravi"
    assert intent.due_on is None
    assert "When should I remind you" in intent.question


def test_missing_text_is_asked_for():
    intent = parse_reminder("remind me on 2026-12-31", "en")
    assert intent.question == "What should I remind you about?"


def test_an_invalid_date_is_kept_as_text_and_the_date_is_asked_for():
    intent = parse_reminder("remind me to pay on 2026-02-30", "en")
    assert intent.due_on is None
    assert "2026-02-30" in intent.text


def test_a_sentence_without_a_reminder_word_is_not_a_reminder():
    assert parse_reminder("2 milk add cheyyi", "en") is None


def test_voice_saves_a_reminder_and_reports_it(biz):
    result = handle_business_voice(biz, "remind me to pay Fresh Dairy on 2026-12-31", "en")
    assert result["status"] == "reminder_saved"
    assert result["reminder"]["text"] == "pay Fresh Dairy"
    assert result["reminder"]["due_on"] == "2026-12-31"
    assert result["reminder"]["status"] == "open"


def test_voice_asks_when_the_date_is_missing_and_saves_nothing(biz):
    result = handle_business_voice(biz, "remind me to call Ravi", "en")
    assert result["status"] == "needs_verification"
    assert biz.store.conn.execute("SELECT COUNT(*) FROM reminders").fetchone()[0] == 0


def test_telugu_tomorrow_reminder(biz):
    result = handle_business_voice(biz, "రేపు గుర్తు చేయి పాలు కొనాలి", "te")
    assert result["status"] == "reminder_saved"
    assert result["reminder"]["text"] == "పాలు కొనాలి"
    assert result["reminder"]["due_on"] == (_today_ist() + timedelta(days=1)).isoformat()


def test_a_reminder_never_changes_stock_or_money(biz):
    before = biz.store.check_stock("milk")["quantity"], biz.customers()
    handle_business_voice(biz, "remind me tomorrow to order milk", "en")
    after = biz.store.check_stock("milk")["quantity"], biz.customers()
    assert before == after
    assert biz.store.conn.execute("SELECT COUNT(*) FROM pending_actions").fetchone()[0] == 0


def test_ordinary_stock_sentence_still_goes_to_the_normal_path(biz):
    result = handle_business_voice(biz, "2 milk add cheyyi", "en")
    assert result is None or result.get("status") != "reminder_saved"