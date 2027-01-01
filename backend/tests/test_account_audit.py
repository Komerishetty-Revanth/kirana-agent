"""Account changes are written to the account log, done or refused, and never contain passwords."""

import pytest
from fastapi.testclient import TestClient

import app.auth as auth_module
from app.main import app

OWNER_PW = "owner-pass-123"
STAFF_PW = "staff-pass-123"
NEW_PW = "fresh-pass-456"


@pytest.fixture(autouse=True)
def fast_hashing(monkeypatch):
    # Real PBKDF2 cost is for production; tests only need the same code path.
    monkeypatch.setattr(auth_module, "PBKDF2_ITERATIONS", 1000)
    monkeypatch.setattr(auth_module, "_DUMMY_HASH", None)


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("KIRANA_DB", str(tmp_path / "account_audit.db"))
    monkeypatch.delenv("KIRANA_API_TOKEN", raising=False)
    with TestClient(app) as test_client:
        yield test_client


def sign_in(client, username, password):
    response = client.post("/api/auth/login", json={"username": username, "password": password})
    assert response.status_code == 200, response.text
    return {"Authorization": f"Bearer {response.json()['token']}"}


@pytest.fixture
def owner(client):
    client.app.state.accounts.create_user("owner", OWNER_PW)  # the first account is an owner
    return sign_in(client, "owner", OWNER_PW)


@pytest.fixture
def helper_id(client, owner):
    response = client.post("/api/auth/users", headers=owner,
                           json={"username": "helper", "password": STAFF_PW})
    assert response.status_code == 201, response.text
    return response.json()["id"]


def account_log(client, owner):
    response = client.get("/api/auth/audit", headers=owner)
    assert response.status_code == 200, response.text
    return response.json()


def test_creating_an_account_is_recorded(client, owner, helper_id):
    [row] = [r for r in account_log(client, owner) if r["action"] == "create"]
    assert row["outcome"] == "done"
    assert row["actor_name"] == "owner"
    assert row["target_name"] == "helper"
    assert row["detail"] == f"Account {helper_id} created as staff."


def test_refused_creation_is_recorded_with_the_reason(client, owner, helper_id):
    response = client.post("/api/auth/users", headers=owner,
                           json={"username": "helper", "password": STAFF_PW})
    assert response.status_code == 400
    [row] = [r for r in account_log(client, owner) if r["outcome"] == "refused"]
    assert row["action"] == "create"
    assert row["detail"] == "That username is already taken."


def test_role_change_records_from_and_to(client, owner, helper_id):
    response = client.patch(f"/api/auth/users/{helper_id}", headers=owner, json={"role": "owner"})
    assert response.status_code == 200
    [row] = [r for r in account_log(client, owner) if r["action"] == "role"]
    assert row["outcome"] == "done"
    assert row["target_id"] == helper_id
    assert row["target_name"] == "helper"
    assert row["detail"] == "staff -> owner"


def test_turning_off_and_on_are_recorded_newest_first(client, owner, helper_id):
    client.patch(f"/api/auth/users/{helper_id}", headers=owner, json={"disabled": True})
    client.patch(f"/api/auth/users/{helper_id}", headers=owner, json={"disabled": False})
    actions = [r["action"] for r in account_log(client, owner)
               if r["action"] in ("turn_off", "turn_on")]
    assert actions == ["turn_on", "turn_off"]


def test_refused_last_owner_change_is_recorded(client, owner):
    owner_id = next(u["id"] for u in client.get("/api/auth/users", headers=owner).json()
                    if u["username"] == "owner")
    response = client.patch(f"/api/auth/users/{owner_id}", headers=owner, json={"role": "staff"})
    assert response.status_code == 400
    [row] = [r for r in account_log(client, owner) if r["action"] == "role"]
    assert row["outcome"] == "refused"
    assert row["detail"] == "Keep at least one owner. Make someone else an owner first."


def test_change_to_a_missing_account_is_recorded_as_refused(client, owner):
    response = client.patch("/api/auth/users/999", headers=owner, json={"disabled": True})
    assert response.status_code == 404
    [row] = [r for r in account_log(client, owner) if r["action"] == "turn_off"]
    assert row["outcome"] == "refused"
    assert row["target_id"] == 999
    assert row["target_name"] is None


def test_password_reset_is_recorded_without_the_password(client, owner, helper_id):
    response = client.post(f"/api/auth/users/{helper_id}/password", headers=owner,
                           json={"password": NEW_PW})
    assert response.status_code == 200
    log = account_log(client, owner)
    [row] = [r for r in log if r["action"] == "password"]
    assert row["outcome"] == "done"
    assert row["target_name"] == "helper"
    assert NEW_PW not in repr(log)


def test_refused_password_reset_is_recorded_with_the_reason(client, owner, helper_id):
    response = client.post(f"/api/auth/users/{helper_id}/password", headers=owner,
                           json={"password": "short"})
    assert response.status_code == 400
    [row] = [r for r in account_log(client, owner) if r["action"] == "password"]
    assert row["outcome"] == "refused"
    assert row["detail"] == "The password must be 8 to 200 characters."


def test_staff_cannot_read_or_write_the_account_log(client, owner, helper_id):
    staff = sign_in(client, "helper", STAFF_PW)
    assert client.get("/api/auth/audit", headers=staff).status_code == 403
    response = client.post("/api/auth/users", headers=staff,
                           json={"username": "sneaky", "password": NEW_PW})
    assert response.status_code == 403
    assert "sneaky" not in [r["target_name"] for r in account_log(client, owner)]