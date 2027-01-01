"""Only the owner may confirm a void, on either confirm route. Staff can still confirm bills."""

import pytest
from fastapi.testclient import TestClient

import app.auth as auth_module
from app.main import app

OWNER_PW = "owner-pass-123"
STAFF_PW = "staff-pass-123"


@pytest.fixture(autouse=True)
def fast_hashing(monkeypatch):
    monkeypatch.setattr(auth_module, "PBKDF2_ITERATIONS", 1000)
    monkeypatch.setattr(auth_module, "_DUMMY_HASH", None)


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("KIRANA_DB", str(tmp_path / "gate.db"))
    monkeypatch.delenv("KIRANA_API_TOKEN", raising=False)
    with TestClient(app) as test_client:
        yield test_client


def sign_in(client, username, password):
    response = client.post("/api/auth/login", json={"username": username, "password": password})
    assert response.status_code == 200, response.text
    return {"Authorization": f"Bearer {response.json()['token']}"}


@pytest.fixture
def people(client):
    client.app.state.accounts.create_user("owner", OWNER_PW)
    owner = sign_in(client, "owner", OWNER_PW)
    client.post("/api/auth/users", headers=owner, json={"username": "helper", "password": STAFF_PW})
    return owner, sign_in(client, "helper", STAFF_PW)


def sell_on_credit(client, headers):
    """A stocked product, a price, a customer, and one credit sale. Returns the sale id."""
    client.post("/api/products", headers=headers,
                json={"name": "milk", "unit": "packet", "quantity": 10, "reorder_level": 2})
    client.post("/api/prices", headers=headers, json={"product": "milk", "price": 25})
    customer = client.post("/api/customers", headers=headers, json={"name": "Ramesh"}).json()["id"]
    bill = client.post("/api/bills", headers=headers, json={
        "lines": [{"product": "milk", "qty": 2}], "payment_mode": "credit", "customer_id": customer,
    }).json()["action"]
    result = client.post(f"/api/business/actions/{bill['id']}/confirm", headers=headers).json()
    return result["result"]["sale_id"]


def test_staff_cannot_confirm_an_owner_proposed_void_on_either_route(people, client):
    owner, staff = people
    sale_id = sell_on_credit(client, owner)
    void = client.post(f"/api/sales/{sale_id}/void", headers=owner).json()["action"]

    assert client.post(f"/api/business/actions/{void['id']}/confirm",
                       headers=staff).status_code == 403
    assert client.post(f"/api/actions/{void['id']}/confirm",
                       headers=staff).status_code == 403

    # Refused, so nothing changed: the owner can still confirm it.
    assert client.post(f"/api/business/actions/{void['id']}/confirm",
                       headers=owner).status_code == 200


def test_owner_confirms_a_void_on_either_route(people, client):
    owner, _ = people
    sale_id = sell_on_credit(client, owner)
    void = client.post(f"/api/sales/{sale_id}/void", headers=owner).json()["action"]
    assert client.post(f"/api/actions/{void['id']}/confirm", headers=owner).status_code == 200


def test_staff_can_still_confirm_a_bill(people, client):
    owner, staff = people
    client.post("/api/products", headers=owner,
                json={"name": "rice", "unit": "kg", "quantity": 5, "reorder_level": 1})
    client.post("/api/prices", headers=owner, json={"product": "rice", "price": 60})
    bill = client.post("/api/bills", headers=staff, json={
        "lines": [{"product": "rice", "qty": 1}], "payment_mode": "cash",
    }).json()["action"]
    assert client.post(f"/api/business/actions/{bill['id']}/confirm",
                       headers=staff).status_code == 200


def test_staff_can_cancel_a_void_proposal(people, client):
    owner, staff = people
    sale_id = sell_on_credit(client, owner)
    void = client.post(f"/api/sales/{sale_id}/void", headers=owner).json()["action"]
    assert client.post(f"/api/business/actions/{void['id']}/cancel",
                       headers=staff).status_code == 200