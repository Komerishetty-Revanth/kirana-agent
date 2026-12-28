"""Regression tests: a zero quantity must be questioned, never proposed for confirmation."""

import pytest

from app.lang import PROMPTS
from app.parser import parse_utterance
from app.store import Store


@pytest.mark.parametrize("text", ["0 milk add cheyyi", "add 0 milk", "0 milk add"])
def test_zero_quantity_is_flagged_for_verification(text):
    parsed = parse_utterance(text, known_products=["milk"], language="en")
    assert parsed.intent == "add"
    assert parsed.question is not None
    assert "milk" in parsed.question
    assert "more than zero" in parsed.question


def test_zero_quantity_creates_no_pending_action():
    store = Store()
    store.add_product("milk", unit="litre", quantity=2, reorder_level=1)
    parsed = parse_utterance("0 milk add", known_products=store.product_names(), language="en")

    result = store.propose_from_parse(parsed)

    assert result["status"] == "needs_verification"
    count = store.conn.execute("SELECT COUNT(*) FROM pending_actions").fetchone()[0]
    assert count == 0


@pytest.mark.parametrize("language", ["en", "hi", "te"])
def test_every_language_has_the_bad_quantity_prompt(language):
    assert "bad_qty" in PROMPTS[language]
    assert "{product}" in PROMPTS[language]["bad_qty"]


def test_valid_quantity_still_proposes_an_action():
    store = Store()
    store.add_product("milk", unit="litre", quantity=2, reorder_level=1)
    parsed = parse_utterance("2 milk add cheyyi", known_products=store.product_names(), language="en")

    result = store.propose_from_parse(parsed)

    assert result["status"] == "awaiting_confirmation"