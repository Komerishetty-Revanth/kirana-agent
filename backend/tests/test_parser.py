import pytest

from app.parser import parse_utterance


def item_for(result, product):
    return next(i for i in result.items if i.product == product)


def test_telugu_stock_check_without_quantity():
    r = parse_utterance("milk stock entha undhi")
    assert r.language == "te"
    assert r.intent == "check"
    assert r.question is None
    assert item_for(r, "milk").qty is None


def test_telugu_add_with_unit_and_quantity():
    r = parse_utterance("20 packets of milk add cheyyi")
    assert r.intent == "add"
    assert r.language == "te"
    assert r.question is None
    milk = item_for(r, "milk")
    assert milk.qty == 20
    assert milk.unit == "packet"
    assert not milk.needs_verification


def test_selected_language_controls_follow_up_prompt_for_romanized_input():
    result = parse_utterance("milk add", language="te")

    assert result.language == "te"
    assert result.question == "పాలు ఎంత కావాలి?"


def test_english_litres_with_unit_attached_to_digit():
    r = parse_utterance("need 1L milk")
    milk = item_for(r, "milk")
    assert milk.qty == 1
    assert milk.unit == "l"


def test_two_or_three_is_flagged_not_guessed():
    r = parse_utterance("2 or 3 milk add")
    milk = item_for(r, "milk")
    assert "unclear_qty" in milk.reasons
    assert r.needs_verification
    assert "3 or 2" in r.question


def test_hindi_sale_with_word_number():
    r = parse_utterance("doodh paanch packet becha")
    assert r.intent == "sale"
    assert r.language == "hi"
    milk = item_for(r, "milk")
    assert milk.qty == 5
    assert milk.unit == "packet"


@pytest.mark.parametrize("text", [
    "remove 2 packets milk",
    "2 packets milk remove",
    "दूध दो packet निकालो",
    "పాలు రెండు packets తీసివేయి",
])
def test_remove_stock_phrases_parse_as_sales(text):
    result = parse_utterance(text)
    assert result.intent == "sale"
    assert item_for(result, "milk").qty == 2


def test_telugu_script_product_and_roman_number_word():
    r = parse_utterance("పాలు rendu ammesanu")
    assert r.intent == "sale"
    assert r.language == "te"
    assert item_for(r, "milk").qty == 2


def test_missing_quantity_asks_user():
    r = parse_utterance("bread add")
    assert "missing_qty" in item_for(r, "bread").reasons
    assert r.question == "How many bread?"


def test_very_large_quantity_is_flagged():
    r = parse_utterance("5000 rice add")
    assert "big_qty" in item_for(r, "rice").reasons
    assert r.needs_verification


def test_multiword_product_cool_drink():
    r = parse_utterance("12 cool drink add")
    assert item_for(r, "cool drink").qty == 12


def test_unknown_intent_with_quantity_asks_what_to_do():
    r = parse_utterance("1 L milk")
    assert r.intent == "unknown"
    assert r.question is not None


@pytest.mark.parametrize("text", ["", "hello there"])
def test_empty_or_chatter_asks_for_intent_or_product(text):
    r = parse_utterance(text)
    assert r.question is not None


SPOKEN_PHRASES = [
    ("add 20 packets of milk", "add", "milk", 20),
    ("20 packets of milk add cheyyi", "add", "milk", 20),
    ("doodh paanch packet add karo", "add", "milk", 5),
    ("పాలు 2 packetlu pettu", "add", "milk", 2),
    ("दूध 8 पैकेट डालो", "add", "milk", 8),
    ("milk 10 packets ammesanu", "sale", "milk", 10),
    ("doodh teen packet becha", "sale", "milk", 3),
    ("బ్రెడ్ నాలుగు packets అమ్మాను", "sale", "bread", 4),
    ("चावल 5 किलो बेचा", "sale", "rice", 5),
    ("received 18 packets of milk", "receive", "milk", 18),
    ("vachindi 7 packetlu bread", "receive", "bread", 7),
    ("पाच पैकेट दूध आया", "receive", "milk", 5),
    ("milk stock entha undhi", "check", "milk", None),
    ("rice stock kitna hai", "check", "rice", None),
    ("చక్కెర ఎంత ఉంది", "check", "sugar", None),
    ("1L milk", "unknown", "milk", 1),
    ("need 1 L milk", "unknown", "milk", 1),
    ("breads 2 add", "add", "bread", 2),
    ("biscuits 12 packets add", "add", "biscuits", 12),
    ("cool drink 6 bottles add", "add", "cool drink", 6),
    ("कोल्ड ड्रिंक 9 bottle जोड़ो", "add", "cool drink", 9),
    ("నూనె 3 litres add", "add", "oil", 3),
    ("rice 2 kg add karo", "add", "rice", 2),
    ("eggs 12 pieces add", "add", "eggs", 12),
    ("anda bees pieces becha", "sale", "eggs", 20),
    ("ఆహారం 15 packets add", "add", None, 15),
    ("bread", "check", "bread", None),
    ("मांगाओ sugar 20 kg", "order", "sugar", 20),
    ("order cheyyi rice 10 kg", "order", "rice", 10),
    ("ఆర్డర్ నూనె ఐదు litres", "order", "oil", 5),
    ("పది packet పాలు జోడించు", "add", "milk", 10),
    ("నూనె ఐదు litres pettu", "add", "oil", 5),
    ("add 12 curd", "add", "curd", 12),
    ("6 bottles thumbs up add", "add", "thumbs up", 6),
    ("maaza 4 bottles add", "add", "maaza", 4),
    ("add 3 coke bottles", "add", "coca cola", 3),
    ("8 Campa Cola add", "add", "campa", 8),
    ("add 10 Dairy Milk", "add", "dairy milk", 10),
    ("add 4 five star", "add", "5 star", 4),
    ("add 12 peark", "add", "perk", 12),
    ("munch 5 add", "add", "munch", 5),
]


@pytest.mark.parametrize("text, intent, product, qty", SPOKEN_PHRASES)
def test_spoken_phrase_table(text, intent, product, qty):
    result = parse_utterance(text)
    assert result.intent == intent
    if product is not None:
        item = item_for(result, product)
        assert item.qty == qty


def test_catalogue_products_match_exact_name_including_multiword_names():
    result = parse_utterance(
        "add 10 Dairy Milk",
        known_products=["Dairy Milk", "Thumbs Up", "Maaza"],
    )

    assert result.intent == "add"
    assert [(item.product, item.qty) for item in result.items] == [("Dairy Milk", 10)]


@pytest.mark.parametrize(("text", "product", "qty", "unit"), [
    ("Please add 10 bottles of mango juice", "mango juice", 10, "bottle"),
    ("पांच बोतल आम का रस जोड़ो", "आम का रस", 5, "bottle"),
    ("రెండు సీసాలు మామిడి జ్యూస్ చేర్చండి", "మామిడి జ్యూస్", 2, "bottle"),
])
def test_unknown_product_name_can_be_confirmed_from_voice_or_text(text, product, qty, unit):
    result = parse_utterance(text, known_products=[])

    assert result.intent == "add"
    assert result.question is None
    assert [(item.product, item.qty, item.unit) for item in result.items] == [
        (product, qty, unit),
    ]


def test_sale_of_untracked_product_asks_before_creating_a_sale():
    result = parse_utterance("sell 2 packets of mango juice", known_products=["milk"])

    assert result.intent == "sale"
    assert result.question == (
        "mango juice isn’t in your stock yet. Add its opening stock before recording a sale."
    )