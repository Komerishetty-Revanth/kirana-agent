"""The API must refuse to run open on a network address, and compose must pass HOST_BIND through."""

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.main import app

REPO_ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture
def fresh_env(tmp_path, monkeypatch):
    monkeypatch.setenv("KIRANA_DB", str(tmp_path / "guard.db"))
    monkeypatch.delenv("KIRANA_API_TOKEN", raising=False)
    monkeypatch.delenv("HOST_BIND", raising=False)
    return monkeypatch


def test_open_api_refuses_to_start_on_a_network_address(fresh_env):
    fresh_env.setenv("HOST_BIND", "0.0.0.0")
    with pytest.raises(RuntimeError, match="HOST_BIND exposes the API"):
        with TestClient(app):
            pass


def test_open_api_starts_on_loopback(fresh_env):
    fresh_env.setenv("HOST_BIND", "127.0.0.1")
    with TestClient(app) as client:
        assert client.get("/api/health").status_code == 200


def test_network_address_is_allowed_once_a_shop_token_is_set(fresh_env):
    fresh_env.setenv("HOST_BIND", "0.0.0.0")
    fresh_env.setenv("KIRANA_API_TOKEN", "a-long-shop-token-value")
    with TestClient(app) as client:
        assert client.get("/api/health").status_code == 200


def test_compose_passes_host_bind_to_the_backend():
    compose = (REPO_ROOT / "docker-compose.yml").read_text(encoding="utf-8")
    backend_block = compose.split("  frontend:")[0]
    assert "HOST_BIND: ${HOST_BIND:-127.0.0.1}" in backend_block