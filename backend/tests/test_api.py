from concurrent.futures import ThreadPoolExecutor
import sqlite3

import pytest
from fastapi.testclient import TestClient

from app.main import app


@pytest.fixture
def client(tmp_path, monkeypatch):
    db = tmp_path / "api.db"
    monkeypatch.setenv("KIRANA_DB", str(db))
    with TestClient(app) as test_client:
        yield test_client


def test_voice_add_confirm_cancel_edit_and_sale(client):
    add = client.post("/api/voice", json={"text": "20 packets of milk add cheyyi"})
    assert add.status_code == 200
    assert add.json()["status"] == "awaiting_confirmation"
    action_id = add.json()["action"]["id"]
    assert client.get("/api/stock").json() == []

    edit = client.post(
        f"/api/actions/{action_id}/edit",
        json={"item_index": 0, "qty": 12},
    )
    assert edit.status_code == 200
    assert "12" in edit.json()["preview"]
    assert client.get("/api/stock").json() == []

    confirmed = client.post(f"/api/actions/{action_id}/confirm")
    assert confirmed.status_code == 200
    stock = {row["product"]: row["quantity"] for row in client.get("/api/stock").json()}
    assert stock["milk"] == 12

    cancelled_add = client.post("/api/voice", json={"text": "3 packets of milk add cheyyi"})
    cancel_id = cancelled_add.json()["action"]["id"]
    assert client.post(f"/api/actions/{cancel_id}/cancel").status_code == 200
    assert client.post(f"/api/actions/{cancel_id}/confirm").status_code == 400


def test_root_and_api_documentation_routes_are_available(client):
    root = client.get("/")
    docs = client.get("/docs")
    openapi = client.get("/openapi.json")

    assert root.status_code == 200
    assert root.json() == {
        "name": "Kirana Voice Inventory",
        "description": "Kirana Voice Inventory API",
        "docs": "/docs",
        "openapi": "/openapi.json",
        "health": "/api/health",
    }
    assert docs.status_code == 200
    assert "Kirana Voice Inventory" in docs.text
    assert openapi.status_code == 200
    assert "/api/voice" in openapi.json()["paths"]


def test_catalogue_rejects_blank_and_duplicate_names_cleanly(client):
    blank = client.post("/api/products", json={"name": "   ", "unit": "piece"})
    assert blank.status_code == 422

    created = client.post("/api/products", json={"name": "tea", "unit": "packet"})
    duplicate = client.post("/api/products", json={"name": "tea", "unit": "packet"})

    assert created.status_code == 201
    assert duplicate.status_code == 409
    assert "already exists" in duplicate.json()["detail"]


def test_concurrent_confirmation_cannot_apply_stock_twice(client):
    proposed = client.post("/api/voice", json={"text": "add 5 packets milk"}).json()
    action_id = proposed["action"]["id"]

    with ThreadPoolExecutor(max_workers=2) as executor:
        responses = list(executor.map(
            lambda _: client.post(f"/api/actions/{action_id}/confirm"),
            range(2),
        ))

    assert sorted(response.status_code for response in responses) == [200, 400]
    stock = {row["product"]: row["quantity"] for row in client.get("/api/stock").json()}
    assert stock["milk"] == 5


def test_sale_over_stock_returns_400(client):
    client.post("/api/distributors", json={"name": "Sharma"})
    client.post("/api/products", json={
        "name": "rice", "unit": "kg", "quantity": 3, "reorder_level": 5,
        "distributor_id": 1,
    })
    sale = client.post("/api/voice", json={"text": "rice 5 kg becha"})
    action_id = sale.json()["action"]["id"]
    result = client.post(f"/api/actions/{action_id}/confirm")
    assert result.status_code == 400
    assert client.get("/api/stock").json()[0]["quantity"] == 3


def test_typed_stock_adjustment_requires_confirmation_and_history_compares_quantities(client):
    client.post("/api/products", json={
        "name": "rice", "unit": "kg", "quantity": 5, "reorder_level": 2,
    })
    proposal = client.post("/api/stock/adjust", json={
        "product": "rice", "quantity": 2, "direction": "remove", "language": "en",
    })
    assert proposal.status_code == 200
    action_id = proposal.json()["action"]["id"]
    assert client.get("/api/stock").json()[0]["quantity"] == 5
    assert client.get("/api/stock/history").json() == []

    assert client.post(f"/api/actions/{action_id}/confirm").status_code == 200
    removed = client.get("/api/stock/history").json()[0]
    assert removed["previous_quantity"] == 5
    assert removed["quantity"] == 3
    assert removed["change"] == -2
    assert removed["reason"] == "sale"

    added = client.post("/api/stock/adjust", json={
        "product": "rice", "quantity": 4, "direction": "add", "language": "en",
    }).json()["action"]
    assert client.post(f"/api/actions/{added['id']}/confirm").status_code == 200
    history = client.get("/api/stock/history").json()
    assert [(entry["previous_quantity"], entry["quantity"]) for entry in history] == [
        (3, 7), (5, 3),
    ]


def test_progress_save_and_load(client):
    saved = client.put(
        "/api/progress/shop-1/check_stock",
        json={"data": {"last_view": "stock"}},
    )
    assert saved.status_code == 200
    loaded = client.get("/api/progress/shop-1").json()["steps"]
    check = next(step for step in loaded if step["step"] == "check_stock")
    assert check["done"] is True
    assert check["data"] == {"last_view": "stock"}


def test_voice_stock_check_without_product_returns_full_inventory(client):
    client.post("/api/products", json={
        "name": "milk", "unit": "packet", "quantity": 5, "reorder_level": 10,
    })
    client.post("/api/products", json={
        "name": "rice", "unit": "kg", "quantity": 8, "reorder_level": 4,
    })

    response = client.post("/api/voice", json={"text": "show stock"})

    assert response.status_code == 200
    assert response.json()["status"] == "answer"
    assert response.json()["answers"] == [
        {"product": "milk", "quantity": 5, "reorder_level": 10, "unit": "packet", "status": "low"},
        {"product": "rice", "quantity": 8, "reorder_level": 4, "unit": "kg", "status": "ok"},
    ]


def test_voice_uses_selected_interface_language_for_follow_up(client):
    response = client.post("/api/voice", json={"text": "milk add", "language": "te"})

    assert response.status_code == 200
    assert response.json()["status"] == "needs_verification"
    assert response.json()["question"] == "పాలు ఎంత కావాలి?"

    hindi = client.post("/api/voice", json={"text": "milk add", "language": "hi"})
    assert hindi.status_code == 200
    assert "दूध" in hindi.json()["question"]


def test_voice_add_matches_shop_catalogue_names_without_confusing_dairy_milk_with_milk(client):
    client.post("/api/products", json={
        "name": "Dairy Milk", "unit": "piece", "quantity": 0,
    })
    client.post("/api/products", json={
        "name": "Thumbs Up", "unit": "bottle", "quantity": 0,
    })

    dairy = client.post("/api/voice", json={"text": "add 10 Dairy Milk"}).json()
    thumbs_up = client.post("/api/voice", json={"text": "6 bottles Thums Up add"}).json()

    assert dairy["status"] == "awaiting_confirmation"
    assert dairy["action"]["payload"]["items"][0]["product"] == "Dairy Milk"
    assert thumbs_up["status"] == "awaiting_confirmation"
    assert thumbs_up["action"]["payload"]["items"][0]["product"] == "Thumbs Up"
    assert client.get("/api/stock").json() == [
        {
            "product": "Dairy Milk", "quantity": 0, "reorder_level": 0,
            "unit": "piece", "status": "out",
        },
        {
            "product": "Thumbs Up", "quantity": 0, "reorder_level": 0,
            "unit": "bottle", "status": "out",
        },
    ]


def test_chat_can_add_a_new_product_after_showing_a_confirmation_preview(client):
    pending = client.post(
        "/api/voice",
        json={"text": "Please add 10 bottles of mango juice"},
    ).json()

    assert pending["status"] == "awaiting_confirmation"
    assert pending["action"]["payload"]["items"] == [
        {"product": "mango juice", "qty": 10, "unit": "bottle", "is_new": True},
    ]
    assert "NEW product" in pending["action"]["preview"]
    assert client.get("/api/stock").json() == []
    assert client.post(f"/api/actions/{pending['action']['id']}/confirm").status_code == 200
    assert client.get("/api/stock").json()[0]["quantity"] == 10


def test_voice_order_request_suggests_low_stock_without_a_product_name(client):
    client.post("/api/products", json={
        "name": "milk", "unit": "packet", "quantity": 0, "reorder_level": 10,
    })

    pending = client.post("/api/voice", json={"text": "generate low-stock order"}).json()

    assert pending["status"] == "awaiting_confirmation"
    assert pending["action"]["kind"] == "order"
    assert client.get("/api/orders").json() == []
    assert client.post(f"/api/actions/{pending['action']['id']}/confirm").status_code == 200
    orders = client.get("/api/orders")
    assert orders.status_code == 200
    assert orders.json()[0]["items"][0]["product"] == "milk"


def test_catalogue_get_put_and_receive(client):
    dist_id = client.post("/api/distributors", json={"name": "Sharma"}).json()["id"]
    product_id = client.post("/api/products", json={
        "name": "milk", "unit": "packet", "quantity": 0,
        "reorder_level": 10, "distributor_id": dist_id,
    }).json()["id"]

    assert client.get("/api/distributors").json()[0]["name"] == "Sharma"
    assert client.get("/api/products").json()[0]["name"] == "milk"
    updated = client.put(
        f"/api/products/{product_id}",
        json={"reorder_level": 15, "distributor_id": dist_id},
    )
    assert updated.status_code == 200
    assert updated.json()["reorder_level"] == 15


def test_confirmed_low_stock_order_groups_by_distributor(client):
    first = client.post("/api/distributors", json={"name": "North", "phone": "9000000001"}).json()["id"]
    second = client.post("/api/distributors", json={"name": "South", "phone": "9000000002"}).json()["id"]
    client.post("/api/products", json={
        "name": "milk", "unit": "packet", "quantity": 0,
        "reorder_level": 10, "distributor_id": first,
    })
    client.post("/api/products", json={
        "name": "rice", "unit": "kg", "quantity": 0,
        "reorder_level": 5, "distributor_id": second,
    })

    proposal = client.post("/api/orders/suggest").json()
    assert proposal["status"] == "awaiting_confirmation"
    assert client.get("/api/orders").json() == []
    confirmed = client.post(f"/api/actions/{proposal['action']['id']}/confirm")
    assert confirmed.status_code == 200
    grouped = {order["distributor_name"]: order["items"] for order in client.get("/api/orders").json()}
    assert set(grouped) == {"North", "South"}
    assert grouped["North"][0]["product"] == "milk"
    assert grouped["South"][0]["product"] == "rice"


def test_category_supplier_is_shared_and_product_can_have_supplier_alternatives(client):
    dairy = client.post("/api/distributors", json={"name": "Dairy supplier"}).json()["id"]
    alternate = client.post("/api/distributors", json={"name": "Alternate supplier"}).json()["id"]
    category_id = client.post(
        "/api/categories",
        json={"name": "Dairy", "distributor_id": dairy},
    ).json()["id"]
    milk_id = client.post("/api/products", json={
        "name": "milk", "unit": "packet", "quantity": 0, "reorder_level": 10,
        "category_id": category_id,
    }).json()["id"]
    client.post("/api/products", json={
        "name": "curd", "unit": "cup", "quantity": 0, "reorder_level": 8,
        "category_id": category_id,
    })

    updated = client.put(f"/api/products/{milk_id}", json={
        "reorder_level": 10,
        "category_id": category_id,
        "distributor_id": alternate,
        "distributor_ids": [dairy, alternate],
    })
    assert updated.status_code == 200
    assert set(updated.json()["distributor_ids"]) == {dairy, alternate}
    assert updated.json()["effective_distributor_id"] == alternate

    category = client.get("/api/categories").json()[0]
    assert category["product_count"] == 2
    assert category["distributor_id"] == dairy
    suggested = client.post("/api/orders/suggest").json()["action"]
    assert client.post(f"/api/actions/{suggested['id']}/confirm").status_code == 200
    orders = client.get("/api/orders").json()
    grouped = {order["distributor_name"]: {item["product"] for item in order["items"]}
               for order in orders}
    assert grouped == {
        "Dairy supplier": {"curd"},
        "Alternate supplier": {"milk"},
    }


def test_store_migrates_existing_product_distributor_assignments(tmp_path, monkeypatch):
    db = tmp_path / "legacy.db"
    conn = sqlite3.connect(db)
    conn.executescript("""
        CREATE TABLE distributors (
            id INTEGER PRIMARY KEY, name TEXT UNIQUE NOT NULL, phone TEXT, payment_terms TEXT
        );
        CREATE TABLE products (
            id INTEGER PRIMARY KEY, name TEXT UNIQUE NOT NULL,
            unit TEXT NOT NULL DEFAULT 'piece', quantity REAL NOT NULL DEFAULT 0,
            reorder_level REAL NOT NULL DEFAULT 0,
            distributor_id INTEGER REFERENCES distributors(id)
        );
        INSERT INTO distributors (id, name) VALUES (1, 'Existing supplier');
        INSERT INTO products (id, name, distributor_id) VALUES (1, 'milk', 1);
    """)
    conn.close()
    monkeypatch.setenv("KIRANA_DB", str(db))

    with TestClient(app) as migrated_client:
        product = migrated_client.get("/api/products").json()[0]

    assert product["name"] == "milk"
    assert product["distributor_id"] == 1
    assert product["distributor_ids"] == [1]
    assert product["category_id"] is None
