import pytest
from fastapi.testclient import TestClient

from app import profile
from app.business import Business
from app.main import app
from app.store import Store, StoreError


@pytest.fixture
def biz():
    store = Store()
    b = Business(store)
    store.add_distributor("Sri Traders", "9000000001", "30 days")
    store.add_product("milk", unit="packet", quantity=4, reorder_level=2,
                      distributor_id=store.distributors()[0]["id"])
    b.set_price("milk", 10)
    b.add_customer("Ramesh", "9000000002")
    return b


def _id(biz, table, name_col, name):
    return biz.conn.execute(f"SELECT id FROM {table} WHERE {name_col} = ?", (name,)).fetchone()[0]


def test_edit_distributor_name_and_terms(biz):
    did = _id(biz, "distributors", "name", "Sri Traders")
    profile.update_distributor(biz, did, "Sri Traders Ltd", "9000000001", "15 days")
    row = biz.conn.execute("SELECT name, payment_terms FROM distributors WHERE id = ?", (did,)).fetchone()
    assert (row["name"], row["payment_terms"]) == ("Sri Traders Ltd", "15 days")


def test_deleting_product_removes_its_stock_history_and_price(biz):
    pid = _id(biz, "products", "name", "milk")
    result = profile.delete_product(biz, pid)
    assert result["name"] == "milk"
    assert biz.conn.execute("SELECT COUNT(*) FROM stock_movements WHERE product_id = ?", (pid,)).fetchone()[0] == 0
    assert biz.conn.execute("SELECT COUNT(*) FROM product_prices WHERE product_id = ?", (pid,)).fetchone()[0] == 0


def test_deleting_distributor_keeps_products_but_drops_supplier_payments(biz):
    did = _id(biz, "distributors", "name", "Sri Traders")
    biz.conn.execute("INSERT INTO supplier_payments (distributor_id, amount_paise) VALUES (?, 500)", (did,))
    biz.conn.commit()
    profile.delete_distributor(biz, did)
    product = biz.conn.execute("SELECT distributor_id FROM products WHERE name = 'milk'").fetchone()
    assert product["distributor_id"] is None
    assert biz.conn.execute("SELECT COUNT(*) FROM supplier_payments").fetchone()[0] == 0


def test_deleting_category_keeps_its_products(biz):
    cid = biz.store.add_category("Dairy")
    pid = _id(biz, "products", "name", "milk")
    biz.conn.execute("UPDATE products SET category_id = ? WHERE id = ?", (cid, pid))
    biz.conn.commit()
    profile.delete_category(biz, cid)
    assert biz.conn.execute("SELECT category_id FROM products WHERE id = ?", (pid,)).fetchone()[0] is None


def test_deleting_customer_removes_khata_and_keeps_sales(biz):
    cid = _id(biz, "customers", "name", "Ramesh")
    action = biz.propose_bill([{"product": "milk", "qty": 1}], 0, "credit", cid)
    biz.confirm(action["id"])
    assert biz.conn.execute("SELECT COUNT(*) FROM khata_entries WHERE customer_id = ?", (cid,)).fetchone()[0] > 0
    profile.delete_customer(biz, cid)
    assert biz.conn.execute("SELECT COUNT(*) FROM khata_entries").fetchone()[0] == 0
    assert biz.conn.execute("SELECT COUNT(*) FROM sales").fetchone()[0] == 1
    assert biz.conn.execute("SELECT customer_id FROM sales").fetchone()[0] is None


def test_deleting_a_missing_record_says_so(biz):
    with pytest.raises(StoreError):
        profile.delete_product(biz, 9999)


# ------------------------------------------------------------ account deletion over HTTP
@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("KIRANA_DB", str(tmp_path / "profile.db"))
    monkeypatch.delenv("KIRANA_API_TOKEN", raising=False)
    with TestClient(app) as c:
        app.state.accounts.create_user("owner", "a-good-password")
        app.state.accounts.create_user("helper", "another-password")
        yield c


def _sign_in(client):
    response = client.post("/api/auth/login", json={"username": "owner", "password": "a-good-password"})
    assert response.status_code == 200
    return {"Authorization": f"Bearer {response.json()['token']}"}


def test_account_delete_needs_the_word_and_password(client):
    headers = _sign_in(client)
    wrong_word = client.post("/api/profile/account/delete", headers=headers,
                             json={"password": "a-good-password", "confirm": "yes"})
    assert wrong_word.status_code == 400
    wrong_password = client.post("/api/profile/account/delete", headers=headers,
                                 json={"password": "nope", "confirm": "DELETE"})
    assert wrong_password.status_code == 400
    assert client.get("/api/profile", headers=headers).json()["username"] == "owner"


def test_account_delete_removes_login_and_sessions(client):
    headers = _sign_in(client)
    done = client.post("/api/profile/account/delete", headers=headers,
                       json={"password": "a-good-password", "confirm": "DELETE"})
    assert done.status_code == 200
    assert client.get("/api/profile", headers=headers).status_code == 401
    again = client.post("/api/auth/login", json={"username": "owner", "password": "a-good-password"})
    assert again.status_code == 401


def test_shop_code_alone_cannot_delete_an_account(client, monkeypatch):
    monkeypatch.setenv("KIRANA_API_TOKEN", "shop-code-123")
    response = client.post("/api/profile/account/delete", headers={"Authorization": "Bearer shop-code-123"},
                           json={"password": "a-good-password", "confirm": "DELETE"})
    assert response.status_code == 401


def test_last_login_cannot_be_deleted_without_a_shop_code(tmp_path, monkeypatch):
    monkeypatch.setenv("KIRANA_DB", str(tmp_path / "last.db"))
    monkeypatch.delenv("KIRANA_API_TOKEN", raising=False)
    with TestClient(app) as c:
        app.state.accounts.create_user("solo", "a-good-password")
        login = c.post("/api/auth/login", json={"username": "solo", "password": "a-good-password"})
        headers = {"Authorization": f"Bearer {login.json()['token']}"}
        response = c.post("/api/profile/account/delete", headers=headers,
                          json={"password": "a-good-password", "confirm": "DELETE"})
        assert response.status_code == 400
        assert "only login" in response.json()["detail"]