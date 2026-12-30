import sqlite3

import pytest
from fastapi.testclient import TestClient

from app.backup import snapshot_bytes
from app.main import app
from app.store import Store

SQLITE_HEADER = b"SQLite format 3\x00"


@pytest.fixture
def api(tmp_path, monkeypatch):
    monkeypatch.setenv("KIRANA_DB", str(tmp_path / "backup.db"))
    with TestClient(app) as client:
        yield client


def test_snapshot_is_a_sqlite_file_with_the_same_products(tmp_path):
    store = Store()
    store.add_product("milk", unit="packet", quantity=10, reorder_level=2)
    data = snapshot_bytes(store)
    assert data[:16] == SQLITE_HEADER

    path = tmp_path / "copy.db"
    path.write_bytes(data)
    conn = sqlite3.connect(path)
    names = [row[0] for row in conn.execute("SELECT name FROM products")]
    conn.close()
    assert names == ["milk"]


def test_backup_route_returns_a_downloadable_database(api):
    response = api.get("/api/backup")
    assert response.status_code == 200
    assert response.headers["content-type"] == "application/octet-stream"
    assert response.headers["content-disposition"].startswith('attachment; filename="kirana-backup-')
    assert response.content[:16] == SQLITE_HEADER