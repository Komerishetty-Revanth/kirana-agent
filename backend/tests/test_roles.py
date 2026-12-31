"""Owner and staff roles, owner-only routes, and account management."""

import pytest
from fastapi.testclient import TestClient

import app.auth as auth_module
from app.auth import Accounts
from app.main import app
from app.store import Store

OWNER_PW = "owner-pass-123"
STAFF_PW = "staff-pass-123"


@pytest.fixture(autouse=True)
def fast_hashing(monkeypatch):
    # Real PBKDF2 cost is for production; tests only need the same code path.
    monkeypatch.setattr(auth_module, "PBKDF2_ITERATIONS", 1000)
    monkeypatch.setattr(auth_module, "_DUMMY_HASH", None)


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("KIRANA_DB", str(tmp_path / "roles.db"))
    monkeypatch.delenv("KIRANA_API_TOKEN", raising=False)
    with TestClient(app) as test_client:
        yield test_client


def sign_in(client, username, password):
    response = client.post("/api/auth/login", json={"username": username, "password": password})
    assert response.status_code == 200, response.text
    return {"Authorization": f"Bearer {response.json()['token']}"}


def user_id_of(client, headers, username):
    return next(u["id"] for u in client.get("/api/auth/users", headers=headers).json()
                if u["username"] == username)


@pytest.fixture
def people(client):
    """An owner and a staff member, both signed in. Returns (owner headers, staff headers)."""
    client.app.state.accounts.create_user("owner", OWNER_PW)  # the first account is an owner
    owner = sign_in(client, "owner", OWNER_PW)
    created = client.post("/api/auth/users", headers=owner,
                          json={"username": "helper", "password": STAFF_PW})
    assert created.status_code == 201
    assert created.json()["role"] == "staff"  # accounts made in the app default to staff
    return owner, sign_in(client, "helper", STAFF_PW)


def test_first_account_is_owner_and_app_accounts_are_staff(people, client):
    owner, _ = people
    roles = {u["username"]: u["role"] for u in client.get("/api/auth/users", headers=owner).json()}
    assert roles == {"owner": "owner", "helper": "staff"}


def test_staff_can_work_but_not_manage_the_shop(people, client):
    _, staff = people
    assert client.get("/api/stock", headers=staff).status_code == 200
    assert client.get("/api/auth/role", headers=staff).json()["role"] == "staff"
    assert client.get("/api/auth/users", headers=staff).status_code == 403
    assert client.post("/api/auth/users", headers=staff,
                       json={"username": "intruder", "password": STAFF_PW}).status_code == 403
    assert client.get("/api/backup", headers=staff).status_code == 403
    assert client.post("/api/sales/1/void", headers=staff).status_code == 403
    assert client.post("/api/khata/entries/1/void", headers=staff).status_code == 403
    assert client.post("/api/purchases/1/void", headers=staff).status_code == 403
    assert client.delete("/api/profile/products/1", headers=staff).status_code == 403


def test_owner_can_use_owner_only_routes(people, client):
    owner, _ = people
    assert client.get("/api/backup", headers=owner).status_code == 200
    assert client.get("/api/purchases/recent", headers=owner).status_code == 200
    assert client.post("/api/sales/999/void", headers=owner).status_code != 403


def test_owner_can_change_a_role_and_it_applies_to_the_next_request(people, client):
    owner, staff = people
    helper = user_id_of(client, owner, "helper")
    changed = client.patch(f"/api/auth/users/{helper}", headers=owner, json={"role": "owner"})
    assert changed.json()["role"] == "owner"
    assert client.get("/api/backup", headers=staff).status_code == 200  # same session, new role


def test_turning_an_account_off_ends_its_sessions_and_blocks_login(people, client):
    owner, staff = people
    helper = user_id_of(client, owner, "helper")
    off = client.patch(f"/api/auth/users/{helper}", headers=owner, json={"disabled": True})
    assert off.json()["disabled"] is True
    assert client.get("/api/stock", headers=staff).status_code == 401

    refused = client.post("/api/auth/login", json={"username": "helper", "password": STAFF_PW})
    assert refused.status_code == 401
    assert "turned off" in refused.json()["detail"]

    client.patch(f"/api/auth/users/{helper}", headers=owner, json={"disabled": False})
    assert client.post("/api/auth/login",
                       json={"username": "helper", "password": STAFF_PW}).status_code == 200


def test_resetting_a_password_ends_the_old_sessions(people, client):
    owner, staff = people
    helper = user_id_of(client, owner, "helper")
    reset = client.post(f"/api/auth/users/{helper}/password", headers=owner,
                        json={"password": "brand-new-pass-1"})
    assert reset.status_code == 200
    assert client.get("/api/stock", headers=staff).status_code == 401
    assert client.post("/api/auth/login",
                       json={"username": "helper", "password": "brand-new-pass-1"}).status_code == 200


def test_the_last_owner_cannot_be_demoted_or_turned_off(client):
    client.app.state.accounts.create_user("owner", OWNER_PW)
    owner = sign_in(client, "owner", OWNER_PW)
    me = client.get("/api/auth/role", headers=owner).json()["id"]
    assert client.patch(f"/api/auth/users/{me}", headers=owner,
                        json={"role": "staff"}).status_code == 400
    assert client.patch(f"/api/auth/users/{me}", headers=owner,
                        json={"disabled": True}).status_code == 400
    assert client.get("/api/auth/role", headers=owner).json()["role"] == "owner"


def test_the_only_owner_login_cannot_be_deleted(client):
    client.app.state.accounts.create_user("owner", OWNER_PW)
    owner = sign_in(client, "owner", OWNER_PW)
    response = client.post("/api/profile/account/delete", headers=owner,
                           json={"password": OWNER_PW, "confirm": "DELETE"})
    assert response.status_code == 400
    assert "only login" in response.json()["detail"]


def test_the_shop_code_acts_as_owner(client, monkeypatch):
    monkeypatch.setenv("KIRANA_API_TOKEN", "shop-code-for-tests-123")
    headers = {"Authorization": "Bearer shop-code-for-tests-123"}
    assert client.get("/api/auth/users", headers=headers).status_code == 200
    assert client.get("/api/auth/role", headers=headers).json()["role"] == "owner"


def test_bad_input_is_refused_with_a_clear_status(people, client):
    owner, _ = people
    helper = user_id_of(client, owner, "helper")
    assert client.post("/api/auth/users", headers=owner,
                       json={"username": "newbie", "password": STAFF_PW,
                             "role": "admin"}).status_code == 422
    assert client.patch("/api/auth/users/999", headers=owner,
                        json={"disabled": True}).status_code == 404
    assert client.patch(f"/api/auth/users/{helper}", headers=owner,
                        json={}).status_code == 400


def test_a_database_from_before_roles_keeps_its_accounts_as_owners(tmp_path):
    store = Store(str(tmp_path / "old.db"))
    store.conn.execute(
        """CREATE TABLE shop_users (
               id INTEGER PRIMARY KEY,
               username TEXT UNIQUE NOT NULL COLLATE NOCASE,
               password_hash TEXT NOT NULL,
               created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%S', 'now')))"""
    )
    store.conn.execute(
        "INSERT INTO shop_users (username, password_hash) VALUES (?, ?)",
        ("owner", auth_module.hash_password(OWNER_PW)),
    )
    store.conn.commit()
    users = Accounts(store).list_users()
    assert [(u["username"], u["role"], u["disabled"]) for u in users] == [("owner", "owner", False)]
    store.conn.close()