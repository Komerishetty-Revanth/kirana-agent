import sqlite3

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.store import Store

TOKEN = "test-shop-token-123"


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("KIRANA_DB", str(tmp_path / "secure.db"))
    monkeypatch.delenv("KIRANA_API_TOKEN", raising=False)
    monkeypatch.delenv("KIRANA_MAX_BODY_BYTES", raising=False)
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture
def locked_client(client, monkeypatch):
    monkeypatch.setenv("KIRANA_API_TOKEN", TOKEN)
    return client


def auth(token=TOKEN):
    return {"Authorization": f"Bearer {token}"}


def test_open_mode_when_no_token_is_configured(client):
    assert client.get("/api/stock").status_code == 200


def test_api_requires_the_shop_token_when_configured(locked_client):
    assert locked_client.get("/api/stock").status_code == 401
    assert locked_client.get("/api/stock", headers=auth("wrong")).status_code == 401
    assert locked_client.get(
        "/api/stock", headers={"Authorization": f"Basic {TOKEN}"}
    ).status_code == 401
    assert locked_client.get("/api/stock", headers=auth()).status_code == 200


def test_every_api_route_is_protected_but_health_and_root_stay_open(locked_client):
    assert locked_client.get("/api/health").status_code == 200
    assert locked_client.get("/").status_code == 200
    assert locked_client.post("/api/voice", json={"text": "milk"}).status_code == 401
    assert locked_client.get("/api/orders").status_code == 401
    assert locked_client.get("/api/progress/shop-1").status_code == 401
    # With the right token the request gets past auth; "milk" alone is a bad request (400).
    assert locked_client.post(
        "/api/voice", json={"text": "milk"}, headers=auth()
    ).status_code != 401


def test_oversized_request_body_is_refused(client, monkeypatch):
    monkeypatch.setenv("KIRANA_MAX_BODY_BYTES", "200")
    response = client.post("/api/voice", json={"text": "milk " * 100})
    assert response.status_code == 413
    assert "too large" in response.json()["detail"]


def test_progress_must_be_small_and_user_id_must_be_plain(client):
    ok = client.put("/api/progress/shop-1/check_stock", json={"data": {"note": "ok"}})
    assert ok.status_code == 200

    too_big = client.put(
        "/api/progress/shop-1/check_stock",
        json={"data": {"blob": "x" * 25_000}},
    )
    assert too_big.status_code == 422

    bad_user = client.get("/api/progress/shop%201")
    assert bad_user.status_code == 422
    long_user = client.get("/api/progress/" + "a" * 65)
    assert long_user.status_code == 422


def test_new_orders_are_placed_not_sent(client):
    client.post("/api/distributors", json={"name": "Sharma"})
    client.post("/api/products", json={
        "name": "milk", "unit": "packet", "quantity": 1, "reorder_level": 5,
        "distributor_id": 1,
    })
    proposal = client.post("/api/orders/suggest").json()["action"]
    client.post(f"/api/actions/{proposal['id']}/confirm")
    assert client.get("/api/orders").json()[0]["status"] == "placed"


def test_existing_sent_orders_are_migrated_to_placed(tmp_path):
    db = str(tmp_path / "old.db")
    first = Store(db)
    first.add_distributor("Sharma")
    first.conn.execute(
        "INSERT INTO orders (distributor_id, status, items) VALUES (1, 'sent', '[]')"
    )
    first.conn.commit()
    first.conn.close()

    reopened = Store(db)
    statuses = [row["status"] for row in reopened.conn.execute("SELECT status FROM orders")]
    assert statuses == ["placed"]
    reopened.conn.close()

    raw = sqlite3.connect(db)
    assert raw.execute("SELECT COUNT(*) FROM orders WHERE status = 'sent'").fetchone()[0] == 0
    raw.close()


def test_chunked_request_body_without_content_length_is_refused(client, monkeypatch):
    monkeypatch.setenv("KIRANA_MAX_BODY_BYTES", "200")

    def chunks():
        for _ in range(20):
            yield b"x" * 50

    response = client.post(
        "/api/voice",
        content=chunks(),
        headers={"Content-Type": "text/plain"},
    )
    assert response.status_code == 413
    assert "too large" in response.json()["detail"]


def test_small_chunked_request_body_is_not_refused_by_size(client, monkeypatch):
    monkeypatch.setenv("KIRANA_MAX_BODY_BYTES", "200")

    def chunks():
        yield b'{"text": "milk"}'

    response = client.post(
        "/api/voice",
        content=chunks(),
        headers={"Content-Type": "application/json"},
    )
    assert response.status_code != 413