"""Real-shop style sentences in English, Hindi, Telugu and mixed speech.

Each case states the intent, the product, the quantity and the unit we expect.
Add a line here whenever a shopkeeper's sentence is misread in the field.
"""

import pytest

from app.parser import parse_utterance

KNOWN = ["milk", "bread", "cool drink", "eggs", "sugar", "rice", "oil", "biscuits", "curd"]

CORPUS = [
    # (utterance, intent, product, qty, unit)
    ("1 l milk add", "add", "milk", 1.0, "l"),
    ("20 packets of milk add cheyyi", "add", "milk", 20.0, "packet"),
    ("paalu 5 pettandi", "add", "milk", 5.0, None),
    ("ఐదు పాలు పెట్టండి", "add", "milk", 5.0, None),
    ("ఐదు పాలు పెట్టు", "add", "milk", 5.0, None),
    ("दूध 4 पैकेट डालो", "add", "milk", 4.0, "packet"),
    ("दस ब्रेड जोड़ो", "add", "bread", 10.0, None),
    ("bread 3 sold", "sale", "bread", 3.0, None),
    ("milk 12 sale", "sale", "milk", 12.0, None),
    ("cool drink 2 receive", "receive", "cool drink", 2.0, None),
    ("milk entha undhi", "check", "milk", None, None),
    ("ఎంత పాలు ఉంది", "check", "milk", None, None),
    ("दूध कितना है", "check", "milk", None, None),
    ("do packet milk add", "add", "milk", 2.0, "packet"),
    ("order cheyyi", "order", None, None, None),
    ("ఆర్డర్ చేయండి", "order", None, None, None),
    ("eggs 30 pieces add", "add", "eggs", 30.0, "piece"),
    ("sugar 2 kg add", "add", "sugar", 2.0, "kg"),
    ("oil 500 ml sale", "sale", "oil", 500.0, "ml"),
]


@pytest.mark.parametrize("utterance,intent,product,qty,unit", CORPUS)
def test_shop_sentences(utterance, intent, product, qty, unit):
    result = parse_utterance(utterance, KNOWN)
    assert result.intent == intent, utterance
    if product is None:
        return
    assert result.items, utterance
    item = result.items[0]
    assert item.product == product, utterance
    assert item.qty == qty, utterance
    assert item.unit == unit, utterance


def test_unclear_quantity_asks_before_anything_is_proposed():
    result = parse_utterance("2 or 3 milk add", KNOWN)
    assert result.needs_verification
    assert result.question is not None