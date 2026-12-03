"""Pruebas de la API de historial persistido."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from backend.app import create_app
from backend.monitoring_service import MonitoringService
from backend.storage import Storage
from backend.tests.support import (
    CAPTURED_AT,
    FakeEngine,
    make_assessment,
    make_blink_event,
    make_snapshot,
    wait_for,
)


@pytest.fixture
def storage(tmp_path) -> Storage:
    """Repositorio temporal con una sesión persistida."""

    repository = Storage(tmp_path / "history.db")
    repository.initialize()
    return repository


@pytest.fixture
def client(storage: Storage) -> TestClient:
    """Cliente local con persistencia temporal."""

    service = MonitoringService(
        engine_factory=lambda: FakeEngine(),
        storage=storage,
        state_interval_seconds=0.01,
        poll_interval_seconds=0.001,
    )
    app = create_app(service)
    with TestClient(app, base_url="http://127.0.0.1") as test_client:
        yield test_client


def test_monitoring_exposes_session_id(storage: Storage):
    service = MonitoringService(
        engine_factory=lambda: FakeEngine(),
        storage=storage,
        state_interval_seconds=0.01,
        poll_interval_seconds=0.001,
    )
    app = create_app(service)

    with TestClient(app, base_url="http://127.0.0.1") as test_client:
        assert test_client.get("/api/monitoring").json()["session_id"] is None

        assert test_client.post("/api/monitoring/start").status_code == 202
        assert wait_for(lambda: service.latest_state().status == "RUNNING")

        running = test_client.get("/api/monitoring").json()
        assert running["session_id"] is not None

        assert test_client.post("/api/monitoring/stop").status_code == 200
        stopped = test_client.get("/api/monitoring").json()
        assert stopped["status"] == "STOPPED"
        assert stopped["session_id"] == running["session_id"]


def test_list_sessions_returns_recent_50(storage: Storage, client: TestClient):
    for _ in range(51):
        storage.start_session(CAPTURED_AT)

    response = client.get("/api/sessions")

    assert response.status_code == 200
    sessions = response.json()
    assert len(sessions) == 50
    assert [s["id"] for s in sessions] == list(range(51, 1, -1))


def test_list_sessions_limit_is_validated(storage: Storage, client: TestClient):
    assert client.get("/api/sessions", params={"limit": 1}).status_code == 200
    assert client.get("/api/sessions", params={"limit": 50}).status_code == 200
    assert client.get("/api/sessions", params={"limit": 0}).status_code == 422
    assert client.get("/api/sessions", params={"limit": 51}).status_code == 422
    assert client.get("/api/sessions", params={"limit": "x"}).status_code == 422


def test_get_session(client: TestClient, storage: Storage):
    session_id = storage.start_session(CAPTURED_AT)

    response = client.get(f"/api/sessions/{session_id}")

    assert response.status_code == 200
    payload = response.json()
    assert payload["id"] == session_id
    assert payload["status"] == "RUNNING"
    assert payload["ended_at"] is None
    assert payload["notes"] is None


def test_unknown_session_returns_404(client: TestClient):
    assert client.get("/api/sessions/999").status_code == 404
    assert client.get("/api/sessions/999/assessments").status_code == 404
    assert client.get("/api/sessions/999/events").status_code == 404


def test_session_assessments_are_returned_in_order(client: TestClient, storage: Storage):
    session_id = storage.start_session(CAPTURED_AT)
    storage.record_assessment(
        session_id,
        make_snapshot(),
        make_assessment(reasons=("motivo",)),
    )

    response = client.get(f"/api/sessions/{session_id}/assessments")

    assert response.status_code == 200
    assessments = response.json()
    assert len(assessments) == 1
    assert assessments[0]["session_id"] == session_id
    assert assessments[0]["state"] == "NORMAL"
    assert assessments[0]["alert_level"] == "NONE"
    assert assessments[0]["reasons"] == ["motivo"]


def test_session_events_are_returned_in_order(client: TestClient, storage: Storage):
    session_id = storage.start_session(CAPTURED_AT)
    storage.record_event(session_id, make_blink_event())

    response = client.get(f"/api/sessions/{session_id}/events")

    assert response.status_code == 200
    events = response.json()
    assert len(events) == 1
    assert events[0]["session_id"] == session_id
    assert events[0]["type"] == "BLINK"
    assert events[0]["level"] == "INFO"
    assert events[0]["metrics"]["duration_seconds"] == 0.2


def test_history_requires_storage():
    service = MonitoringService(
        engine_factory=lambda: FakeEngine(),
        state_interval_seconds=0.01,
        poll_interval_seconds=0.001,
    )
    app = create_app(service)

    with TestClient(app, base_url="http://127.0.0.1") as test_client:
        assert test_client.get("/api/sessions").status_code == 503
