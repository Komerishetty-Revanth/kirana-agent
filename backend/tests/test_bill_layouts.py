"""Bills print their columns in different orders, with or without MRP, discount and GST."""

from app.bill_parser import parse_bill


def _only(text, names=()):
    result = parse_bill(text, list(names))
    assert len(result["lines"]) == 1, result
    return result["lines"][0]


def test_qty_rate_amount_order():
    row = _only("PARLE G 10 12.50 125.00", ["PARLE G"])
    assert (row["qty"], row["rate"], row["taxable"]) == (10, 12.5, 125.0)
    assert row["status"] == "ok"


def test_selling_price_column_is_not_taken_as_cost():
    row = _only("TEA 5 45.00 225.00 MRP 60.00", ["TEA"])
    assert (row["qty"], row["rate"], row["taxable"]) == (5, 45.0, 225.0)
    assert row["selling_price"] == 60.0


def test_sp_label_is_selling_price():
    row = _only("SUGAR 25 KG 5 42.00 210.00 SP 55", ["SUGAR"])
    assert row["rate"] == 42.0
    assert row["selling_price"] == 55.0


def test_discount_percent_is_applied():
    row = _only("OIL 10 100.00 5% 950.00", ["OIL"])
    assert (row["qty"], row["rate"]) == (10, 100.0)
    assert row["status"] == "ok"


def test_gst_inclusive_amount_reconciles():
    row = _only("SOAP 12 20.00 283.20 GST 18%", ["SOAP"])
    assert (row["qty"], row["rate"]) == (12, 20.0)
    assert row["status"] == "ok"


def test_cgst_sgst_are_added_together():
    row = _only("RICE 2 500.00 1180.00 CGST 9% SGST 9%", ["RICE"])
    assert (row["qty"], row["rate"]) == (2, 500.0)


def test_unknown_product_is_new_product_not_ok():
    row = _only("MAGGI 4 14.00 56.00 MRP 16")
    assert row["status"] == "new_product"
    assert row["selling_price"] == 16.0


def test_mismatched_line_is_check():
    row = _only("BISCUIT 3 10.00 99.00")
    assert row["status"] == "check"