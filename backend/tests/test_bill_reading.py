import pytest
from fastapi.testclient import TestClient

from app import bill_reader
from app.bill_parser import parse_bill
from app.bill_reader import PhotoError, decode_base64, open_photo
from app.business import Business
from app.main import app
from app.purchases import confirm_business_action, propose_purchase
from app.store import Store, StoreError

# Lines as a bill reader would return them for the sample invoice (SLN Traders, 17/12/2026).
SAMPLE_TEXT = """\
SLN TRADERS
Details of Consignee (Shipped to)
SR  Description        HSN       Batch    MRP   UOM  Qty  FR  Rate   DISC  Taxable  CGST  Net Amt
1   CDM 20.2G RS.20    18063200  1161114  20.0  PCS  5    1   17.01  0     85.03    2.13  89.2
2   PERK RS.10 20.6G   19053211  1J61129  10.0  PCS  30   0   8.66   0     259.74   6.49  272.7
TAXABLE AMT 344.77 CGST AMT 8.62 SGST AMT 8.62
NET AMOUNT 362.00
"""


# ------------------------------------------------------------ bill parsing
def test_sample_bill_lines_are_read_from_their_numbers():
    result = parse_bill(SAMPLE_TEXT, product_names=[])
    first, second = result["lines"][0], result["lines"][1]
    assert (first["qty"], first["rate"], first["taxable"]) == (5, 17.01, 85.03)
    assert (second["qty"], second["rate"], second["taxable"]) == (30, 8.66, 259.74)
    assert first["product"] == "CDM"
    assert second["product"] == "PERK"
    assert first["status"] == "new_product"


def test_totals_and_tax_lines_are_not_stock():
    result = parse_bill(SAMPLE_TEXT, product_names=[])
    names = [row["product"] for row in result["lines"]]
    assert all("TAXABLE" not in (name or "").upper() for name in names)
    # OCR noise may still be shown for review, but it must never be counted as a clean line.
    assert result["ok"] == 0


def test_known_product_is_marked_ok():
    result = parse_bill(SAMPLE_TEXT, product_names=["CDM"])
    assert result["lines"][0]["status"] == "ok"
    assert result["ok"] == 1


def test_line_whose_numbers_do_not_agree_is_left_for_checking():
    text = "Milk 2 25.00 90.00"  # 2 x 25 = 50, not 90
    result = parse_bill(text, product_names=["milk"])
    row = result["lines"][0]
    assert row["status"] == "check"
    assert row["qty"] is None
    assert "do not agree" in row["reasons"][0]


def test_unknown_product_name_is_kept_for_checking():
    text = "  12 2 20.00 40.00"
    result = parse_bill(text, product_names=[])
    assert result["lines"][0]["status"] == "check"


def test_telugu_digits_are_read_as_numbers():
    text = "పాలు ౨ 25.00 50.00"  # Telugu digits: 2 and 25.00 and 50.00 -> 2 x 25 = 50
    result = parse_bill(text, product_names=["పాలు"])
    row = result["lines"][0]
    assert row["status"] == "ok"
    assert row["qty"] == 2


# ------------------------------------------------------------ photo handling
def test_bad_base64_is_refused():
    with pytest.raises(PhotoError):
        decode_base64("!!!not base64!!!")


def test_data_url_prefix_is_accepted():
    assert decode_base64("data:image/png;base64,aGVsbG8=") == b"hello"


def test_file_that_is_not_an_image_is_refused():
    with pytest.raises(PhotoError, match="not a photo"):
        open_photo(b"hello world")


def test_empty_photo_is_refused():
    with pytest.raises(PhotoError, match="empty"):
        open_photo(b"")


def test_photo_endpoint_refuses_a_non_photo(tmp_path, monkeypatch):
    monkeypatch.setenv("KIRANA_DB", str(tmp_path / "bills.db"))
    monkeypatch.delenv("KIRANA_API_TOKEN", raising=False)
    with TestClient(app) as client:
        response = client.post("/api/purchases/read", json={"image_base64": "aGVsbG8gd29ybGQ="})
        assert response.status_code == 400


def _ocr_ready() -> bool:
    """True only when Tesseract is installed with English. Never raises, so collection cannot fail."""
    try:
        return "eng" in bill_reader.tesseract_languages()
    except PhotoError:
        return False


@pytest.mark.skipif(not _ocr_ready(), reason="Tesseract with English is not installed here")
def test_reading_a_rendered_line_of_text():
    import io

    from PIL import Image, ImageDraw, ImageFont

    image = Image.new("L", (1400, 200), 255)
    draw = ImageDraw.Draw(image)
    draw.text((20, 60), "Milk 2 25.00 50.00", fill=0, font=ImageFont.load_default(size=56))
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    text = bill_reader.read_text(buffer.getvalue())
    assert "Milk" in text


# ------------------------------------------------------------ purchases
@pytest.fixture
def biz():
    store = Store()
    b = Business(store)
    store.add_product("milk", unit="packet", quantity=4, reorder_level=2)
    return b


def _cost(biz, product):
    row = biz.conn.execute(
        "SELECT pc.cost_paise FROM product_costs pc JOIN products p ON p.id = pc.product_id "
        "WHERE p.name = ?", (product,)).fetchone()
    return row["cost_paise"] if row else None


def test_confirming_a_purchase_adds_stock_and_sets_cost(biz):
    action = propose_purchase(biz, [{"product": "CDM", "qty": 5, "rate": 17.01, "unit": "piece"}],
                              supplier="SLN Traders")
    assert action["status"] == "pending"
    assert biz.store._product("CDM") is None  # nothing changes until confirmed

    confirm_business_action(biz, action["id"])
    assert biz.store._product("CDM")["quantity"] == 5
    assert _cost(biz, "CDM") == 1701


def test_purchase_without_rate_keeps_the_existing_cost(biz):
    biz.set_cost("milk", 20)
    action = propose_purchase(biz, [{"product": "milk", "qty": 3, "rate": None}])
    confirm_business_action(biz, action["id"])
    assert biz.store._product("milk")["quantity"] == 7
    assert _cost(biz, "milk") == 2000


def test_purchase_with_new_rate_updates_the_cost(biz):
    biz.set_cost("milk", 20)
    action = propose_purchase(biz, [{"product": "milk", "qty": 2, "rate": 22.5}])
    confirm_business_action(biz, action["id"])
    assert _cost(biz, "milk") == 2250


def test_purchase_cannot_be_confirmed_twice(biz):
    action = propose_purchase(biz, [{"product": "milk", "qty": 1, "rate": 20}])
    confirm_business_action(biz, action["id"])
    with pytest.raises(StoreError):
        confirm_business_action(biz, action["id"])


def test_zero_quantity_is_refused(biz):
    with pytest.raises(StoreError):
        propose_purchase(biz, [{"product": "milk", "qty": 0, "rate": 20}])


def test_purchase_endpoints_propose_and_confirm(tmp_path, monkeypatch):
    monkeypatch.setenv("KIRANA_DB", str(tmp_path / "purchase.db"))
    monkeypatch.delenv("KIRANA_API_TOKEN", raising=False)
    with TestClient(app) as client:
        proposed = client.post("/api/purchases", json={
            "lines": [{"product": "rice", "qty": 10, "rate": 40}],
            "supplier": "Test Traders",
        })
        assert proposed.status_code == 200
        action_id = proposed.json()["action"]["id"]
        confirmed = client.post(f"/api/business/actions/{action_id}/confirm")
        assert confirmed.status_code == 200
        stock = client.get("/api/stock").json()
        rice = next(row for row in stock if row["product"] == "rice")
        assert rice["quantity"] == 10