"""Pruebas del shell web local servido por FastAPI."""

from __future__ import annotations

from fastapi.testclient import TestClient

from backend.app import create_app
from backend.monitoring_service import MonitoringService
from backend.tests.support import FakeEngine


def make_client() -> TestClient:
    service = MonitoringService(
        engine_factory=lambda: FakeEngine(),
        state_interval_seconds=0.01,
        poll_interval_seconds=0.001,
    )
    return TestClient(create_app(service), base_url="http://127.0.0.1")


def test_serves_local_index_and_assets_without_shadowing_api():
    with make_client() as client:
        index = client.get("/")
        assert index.status_code == 200
        assert "VirtualCompanion" in index.text
        assert '<script type="module" src="/app.js?v=2"' in index.text

        assert client.get("/styles.css").status_code == 200
        assert client.get("/app.js").status_code == 200
        assert client.get("/api/health").json() == {"status": "ok"}

        missing = client.get("/ruta-inexistente")
        assert missing.status_code == 404


def test_no_external_assets_in_shell():
    with make_client() as client:
        html = client.get("/").text
        css = client.get("/styles.css").text

    assert "http://" not in html
    assert "https://" not in html
    assert "http://" not in css
    assert "https://" not in css


def test_avatar_is_not_wired_into_active_shell():
    with make_client() as client:
        html = client.get("/").text
        script = client.get("/app.js").text

        assert "avatar-container" not in html
        assert "createAvatar" not in script
        assert "avatar.js" not in script
        assert client.get("/avatar.js").status_code == 200
