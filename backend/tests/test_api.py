"""Pruebas de la API y del WebSocket con un motor simulado."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from backend.app import create_app
from backend.monitoring_service import (
    STATUS_ERROR,
    STATUS_RUNNING,
    STATUS_STOPPED,
    MonitoringService,
)
from backend.tests.support import (
    FakeEngine,
    make_blink_event,
    make_update,
    wait_for,
)


@pytest.fixture
def engine() -> FakeEngine:
    """Motor simulado con un evento inicial."""

    return FakeEngine(
        [
            make_update(events=(make_blink_event(),)),
        ]
    )


@pytest.fixture
def service(engine: FakeEngine) -> MonitoringService:
    """Servicio con intervalos cortos para pruebas rápidas."""

    return MonitoringService(
        engine_factory=lambda: engine,
        state_interval_seconds=0.01,
        poll_interval_seconds=0.001,
    )


@pytest.fixture
def client(service: MonitoringService) -> TestClient:
    """Cliente HTTP local sobre la aplicación FastAPI."""

    app = create_app(service)

    with TestClient(app, base_url="http://127.0.0.1") as test_client:
        yield test_client


def test_health_endpoint(client: TestClient):
    response = client.get("/api/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_monitoring_starts_stopped(client: TestClient):
    response = client.get("/api/monitoring")

    assert response.status_code == 200
    payload = response.json()
    assert payload["status"] == STATUS_STOPPED
    assert payload["snapshot"] is None
    assert payload["assessment"] is None


def test_start_and_stop_session(
    client: TestClient,
    service: MonitoringService,
):
    response = client.post("/api/monitoring/start")

    assert response.status_code == 202
    assert response.json()["status"] in {"STARTING", STATUS_RUNNING}
    assert wait_for(lambda: service.latest_state().status == STATUS_RUNNING)

    response = client.get("/api/monitoring")

    assert response.status_code == 200
    payload = response.json()
    assert payload["status"] == STATUS_RUNNING
    assert payload["snapshot"]["face_present"] is True
    assert payload["calibration"]["completed"] is True
    assert payload["assessment"]["state"] == "NORMAL"

    response = client.post("/api/monitoring/stop")

    assert response.status_code == 200
    assert response.json()["status"] == STATUS_STOPPED
    assert service.latest_state().status == STATUS_STOPPED


def test_start_is_rejected_while_running(
    client: TestClient,
    service: MonitoringService,
):
    assert client.post("/api/monitoring/start").status_code == 202
    assert wait_for(lambda: service.latest_state().status == STATUS_RUNNING)

    response = client.post("/api/monitoring/start")

    assert response.status_code == 409


def test_stop_is_rejected_without_session(client: TestClient):
    response = client.post("/api/monitoring/stop")

    assert response.status_code == 409


def test_recalibration_requests_are_forwarded(
    client: TestClient,
    engine: FakeEngine,
    service: MonitoringService,
):
    assert client.post("/api/monitoring/start").status_code == 202
    assert wait_for(lambda: service.latest_state().status == STATUS_RUNNING)

    response = client.post("/api/monitoring/recalibrate")

    assert response.status_code == 202
    assert wait_for(lambda: engine.recalibration_calls == 1)


def test_recalibration_is_rejected_without_session(client: TestClient):
    response = client.post("/api/monitoring/recalibrate")

    assert response.status_code == 409


def test_engine_failure_is_exposed_by_the_api():
    class FailingStartEngine(FakeEngine):
        def start(self) -> None:
            raise RuntimeError("No se pudo abrir la cámara.")

    failing = FailingStartEngine()
    failing_service = MonitoringService(
        engine_factory=lambda: failing,
        state_interval_seconds=0.01,
        poll_interval_seconds=0.001,
    )

    with TestClient(
        create_app(failing_service),
        base_url="http://127.0.0.1",
    ) as test_client:
        response = test_client.post("/api/monitoring/start")

        assert response.status_code == 202
        assert wait_for(
            lambda: failing_service.latest_state().status == STATUS_ERROR
        )

        payload = test_client.get("/api/monitoring").json()
        assert payload["status"] == STATUS_ERROR
        assert payload["error"] == "No se pudo abrir la cámara."
        assert test_client.post("/api/monitoring/stop").status_code == 409


def test_non_local_host_is_rejected(client: TestClient):
    response = client.get(
        "/api/health",
        headers={"host": "example.com"},
    )

    assert response.status_code == 400


def test_non_local_origin_is_rejected(client: TestClient):
    response = client.get(
        "/api/health",
        headers={"origin": "http://example.com"},
    )

    assert response.status_code == 403


def test_local_origin_is_accepted(client: TestClient):
    response = client.get(
        "/api/health",
        headers={"origin": "http://127.0.0.1:8000"},
    )

    assert response.status_code == 200


def test_websocket_sends_initial_state(client: TestClient):
    with client.websocket_connect(
        "/ws/monitoring",
        headers={"host": "127.0.0.1"},
    ) as websocket:
        message = websocket.receive_json()

    assert message["type"] == "state"
    assert message["payload"]["status"] == STATUS_STOPPED
    assert message["sequence"] >= 0


def test_websocket_streams_state_and_events(
    client: TestClient,
    service: MonitoringService,
):
    with client.websocket_connect(
        "/ws/monitoring",
        headers={"host": "127.0.0.1"},
    ) as websocket:
        initial = websocket.receive_json()
        assert initial["type"] == "state"

        assert client.post("/api/monitoring/start").status_code == 202

        messages = []
        for _ in range(50):
            message = websocket.receive_json()
            messages.append(message)

            if message["type"] == "event":
                break

    assert messages[-1]["type"] == "event"
    assert messages[-1]["payload"]["type"] == "BLINK"
    assert any(
        message["type"] == "state"
        and message["payload"]["status"] == STATUS_RUNNING
        for message in messages
    )

    sequences = [initial["sequence"]] + [
        message["sequence"] for message in messages
    ]
    assert sequences == sorted(sequences)
    assert len(sequences) == len(set(sequences))

    assert service.stop() is True


def test_websocket_rejects_non_local_origin(client: TestClient):
    with pytest.raises(WebSocketDisconnect) as error:
        with client.websocket_connect(
            "/ws/monitoring",
            headers={
                "host": "127.0.0.1",
                "origin": "http://example.com",
            },
        ):
            pass

    assert error.value.code == 1008
