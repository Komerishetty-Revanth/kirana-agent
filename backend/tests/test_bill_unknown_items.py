from app.voice_business import parse_business

PRODUCTS = ["milk", "bread", "rice", "eggs"]
CUSTOMERS = ["Ramesh"]


def test_unknown_product_after_a_known_one_asks_instead_of_dropping():
    intent = parse_business("bill 2 milk 2 unicorn", PRODUCTS, CUSTOMERS, "en")
    assert intent.lines == [] or intent.lines is None
    assert "unicorn" in intent.question


def test_unknown_product_alone_asks_which_product():
    intent = parse_business("bill 2 unicorn", PRODUCTS, CUSTOMERS, "en")
    assert "unicorn" in intent.question


def test_valid_bill_with_units_and_customer_is_not_questioned():
    intent = parse_business("Ramesh bill 2 milk 2 packets 1 bread upi", PRODUCTS, CUSTOMERS, "en")
    assert intent.question is None
    assert [line["product"] for line in intent.lines] == ["milk", "bread"]
    assert intent.mode == "upi"
    assert intent.customer == "Ramesh"


def test_credit_bill_with_known_customer_is_not_questioned():
    intent = parse_business("Ramesh bill 2 milk credit", PRODUCTS, CUSTOMERS, "en")
    assert intent.question is None
    assert intent.mode == "credit"