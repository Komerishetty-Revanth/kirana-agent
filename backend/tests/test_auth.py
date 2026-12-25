import pytest
from fastapi.testclient import TestClient

import app.auth as auth_module
from app.auth import Accounts, AuthError, LockedOut, hash_password, verify_password
from app.main import app
from app.store import Store

PASSWORD = "correct-horse-1"


@pytest.fixture(autouse=True)
def fast_hashing(monkeypatch):
    # Real PBKDF2 cost is for production; tests only need the same code path.
    monkeypatch.setattr(auth_module, "PBKDF2_ITERATIONS", 1000)
    monkeypatch.setattr(auth_module, "_DUMMY_HASH", None)


@pytest.fixture
def store(tmp_path):
    shop_store = Store(str(tmp_path / "auth.db"))
    yield shop_store
    shop_store.conn.close()


@pytest.fixture
def accounts(store):
    return Accounts(store)


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("KIRANA_DB", str(tmp_path / "api.db"))
    monkeypatch.delenv("KIRANA_API_TOKEN", raising=False)
    monkeypatch.delenv("KIRANA_MAX_BODY_BYTES", raising=False)
    with TestClient(app) as test_client:
        yield test_client


def bearer(token):
    return {"Authorization": f"Bearer {token}"}


def login(client, username="owner", password=PASSWORD):
    return client.post("/api/auth/login", json={"username": username, "password": password})


# ------------------------------------------------------------ passwords
def test_password_hash_round_trip():
    stored = hash_password(PASSWORD)
    assert verify_password(PASSWORD, stored)
    assert not verify_password("wrong-password", stored)
    assert not verify_password(PASSWORD, "not-a-real-hash")


def test_same_password_gets_a_different_salt_each_time():
    assert hash_password(PASSWORD) != hash_password(PASSWORD)


def test_password_is_stored_only_as_a_hash(accounts, store):
    accounts.create_user("owner", PASSWORD)
    stored = store.conn.execute("SELECT password_hash FROM shop_users").fetchone()[0]
    assert PASSWORD not in stored
    assert stored.startswith("pbkdf2_sha256$")


# ------------------------------------------------------------ accounts
def test_create_user_checks_username_and_password_length(accounts):
    with pytest.raises(AuthError, match="username"):
        accounts.create_user("bad name!", PASSWORD)
    with pytest.raises(AuthError, match="username"):
        accounts.create_user("ab", PASSWORD)
    with pytest.raises(AuthError, match="password"):
        accounts.create_user("owner", "short")


def test_usernames_are_unique_ignoring_case(accounts):
    accounts.create_user("Owner", PASSWORD)
    with pytest.raises(AuthError, match="already taken"):
        accounts.create_user("owner", PASSWORD)


def test_has_users_turns_true_after_first_account(accounts):
    assert accounts.has_users() is False
    accounts.create_user("owner", PASSWORD)
    assert accounts.has_users() is True


# ------------------------------------------------------------ login and sessions
def test_login_gives_a_token_that_resolves_to_the_user(accounts):
    accounts.create_user("owner", PASSWORD)
    token = accounts.login("OWNER", PASSWORD)
    assert len(token) > 30
    assert accounts.user_for_token(token)["username"] == "owner"


def test_wrong_password_and_unknown_user_get_the_same_message(accounts):
    accounts.create_user("owner", PASSWORD)
    with pytest.raises(AuthError) as wrong_password:
        accounts.login("owner", "not-the-password")
    with pytest.raises(AuthError) as unknown_user:
        accounts.login("nobody", PASSWORD)
    assert str(wrong_password.value) == str(unknown_user.value) == "Wrong username or password."


def test_session_token_is_stored_only_as_a_hash(accounts, store):
    accounts.create_user("owner", PASSWORD)
    token = accounts.login("owner", PASSWORD)
    stored = [row[0] for row in store.conn.execute("SELECT token_hash FROM login_sessions")]
    assert stored and token not in stored


def test_logout_ends_the_session(accounts):
    accounts.create_user("owner", PASSWORD)
    token = accounts.login("owner", PASSWORD)
    accounts.logout(token)
    assert accounts.user_for_token(token) is None


def test_expired_session_is_refused(accounts, store):
    accounts.create_user("owner", PASSWORD)
    token = accounts.login("owner", PASSWORD)
    store.conn.execute("UPDATE login_sessions SET expires_at = '2000-01-01T00:00:00'")
    store.conn.commit()
    assert accounts.user_for_token(token) is None


def test_lockout_after_repeated_wrong_passwords(accounts):
    accounts.create_user("owner", PASSWORD)
    for _ in range(auth_module.MAX_FAILED_LOGINS):
        with pytest.raises(AuthError):
            accounts.login("owner", "wrong-guess")
    with pytest.raises(LockedOut):
        accounts.login("owner", PASSWORD)
    # Another username is not affected by this lockout.
    accounts.create_user("staff", PASSWORD)
    assert accounts.login("staff", PASSWORD)


# ------------------------------------------------------------ HTTP
def test_api_stays_open_until_an_account_exists(client):
    assert client.get("/api/stock").status_code == 200


def test_once_an_account_exists_the_api_needs_sign_in(client):
    client.app.state.accounts.create_user("owner", PASSWORD)

    assert client.get("/api/stock").status_code == 401
    assert client.get("/api/stock", headers=bearer("made-up")).status_code == 401

    token = login(client).json()["token"]
    assert client.get("/api/stock", headers=bearer(token)).status_code == 200
    assert client.get("/api/auth/me", headers=bearer(token)).json() == {
        "id": 1,
        "username": "owner",
    }


def test_wrong_password_is_401_and_repeated_failures_are_429(client):
    client.app.state.accounts.create_user("owner", PASSWORD)
    for _ in range(auth_module.MAX_FAILED_LOGINS):
        response = login(client, password="wrong-guess")
        assert response.status_code == 401
    assert login(client, password="wrong-guess").status_code == 429


def test_logout_revokes_the_token(client):
    client.app.state.accounts.create_user("owner", PASSWORD)
    token = login(client).json()["token"]
    assert client.post("/api/auth/logout", headers=bearer(token)).status_code == 200
    assert client.get("/api/stock", headers=bearer(token)).status_code == 401
    assert client.get("/api/auth/me", headers=bearer(token)).status_code == 401


def test_shop_code_still_works_alongside_accounts(client, monkeypatch):
    monkeypatch.setenv("KIRANA_API_TOKEN", "shared-code-123")
    client.app.state.accounts.create_user("owner", PASSWORD)
    assert client.get("/api/stock", headers=bearer("shared-code-123")).status_code == 200
    assert client.get("/api/stock", headers=bearer("shared-code-000")).status_code == 401


def test_health_and_login_routes_stay_reachable_without_a_session(client):
    client.app.state.accounts.create_user("owner", PASSWORD)
    assert client.get("/api/health").status_code == 200
    assert login(client, password="wrong-guess").status_code == 401
    assert client.post("/api/auth/logout").status_code == 200