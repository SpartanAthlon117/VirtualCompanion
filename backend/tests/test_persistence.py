"""Pruebas de integración entre el servicio y la persistencia SQLite."""

from __future__ import annotations

import pytest

from backend.monitoring_service import (
    EVENT_RECALIBRATION_REQUESTED,
    SIGNAL_ALERT,
    SIGNAL_EVENT,
    STATUS_ERROR,
    STATUS_RUNNING,
    MonitoringService,
    SignalNotification,
)
from backend.storage import (
    SESSION_ABORTED,
    SESSION_COMPLETED,
    SESSION_RUNNING,
    Storage,
)
from backend.tests.support import (
    FakeEngine,
    make_assessment,
    make_blink_event,
    make_snapshot,
    make_update,
    make_warning_alert,
    wait_for,
)
from vision.src.models import AlertLevel, FatigueState


@pytest.fixture
def storage(tmp_path) -> Storage:
    """Repositorio temporal inicializado."""

    repository = Storage(tmp_path / "virtualcompanion.db")
    repository.initialize()
    return repository


def make_service(
    engine: FakeEngine,
    storage: Storage,
    *,
    assessment_interval_seconds: float = 5.0,
) -> MonitoringService:
    """Crea un servicio con persistencia y tiempos cortos de prueba."""

    return MonitoringService(
        engine_factory=lambda: engine,
        storage=storage,
        assessment_interval_seconds=assessment_interval_seconds,
        state_interval_seconds=0.01,
        poll_interval_seconds=0.001,
    )


def current_session_id(storage: Storage) -> int:
    """Devuelve el identificador de la sesión más reciente."""

    sessions = storage.list_sessions()
    assert sessions
    return int(sessions[0]["id"])


def test_start_creates_running_session(storage: Storage):
    engine = FakeEngine(repeat_last=True)
    service = make_service(engine, storage)

    assert service.start() is True

    try:
        assert wait_for(
            lambda: service.latest_state().status == STATUS_RUNNING
        )
        session = storage.list_sessions()[0]
        assert session["status"] == SESSION_RUNNING
        assert session["ended_at"] is None
    finally:
        service.stop()


def test_stop_completes_session(storage: Storage):
    engine = FakeEngine(repeat_last=True)
    service = make_service(engine, storage)

    service.start()
    assert wait_for(lambda: service.latest_state().status == STATUS_RUNNING)
    assert service.stop() is True

    session = storage.list_sessions()[0]
    assert session["status"] == SESSION_COMPLETED
    assert session["ended_at"] is not None
    assert session["notes"] is None


def test_start_after_stop_creates_a_new_session(storage: Storage):
    engine = FakeEngine(repeat_last=True)
    service = make_service(engine, storage)

    for _ in range(2):
        service.start()
        assert wait_for(
            lambda: service.latest_state().status == STATUS_RUNNING
        )
        assert service.stop() is True

    sessions = storage.list_sessions()

    assert len(sessions) == 2
    assert {session["status"] for session in sessions} == {
        SESSION_COMPLETED
    }


def test_engine_error_aborts_session(storage: Storage):
    class FailingStartEngine(FakeEngine):
        def start(self) -> None:
            raise RuntimeError("No se pudo abrir la cámara.")

        def step(self):
            raise AssertionError("No debería llamarse a step().")

    service = make_service(FailingStartEngine(), storage)

    assert service.start() is True
    assert wait_for(
        lambda: service.latest_state().status == STATUS_ERROR
    )
    assert wait_for(
        lambda: storage.list_sessions()[0]["status"] == SESSION_ABORTED
    )

    session = storage.list_sessions()[0]
    assert session["status"] == SESSION_ABORTED
    assert session["ended_at"] is not None
    assert session["notes"] == "No se pudo abrir la cámara."


def test_events_alerts_and_assessments_are_persisted(storage: Storage):
    engine = FakeEngine(
        [
            make_update(
                events=(make_blink_event(),),
                alerts=(make_warning_alert(),),
                assessment=make_assessment(
                    state=FatigueState.WARNING,
                    changed=True,
                    alert_level=AlertLevel.WARNING,
                ),
            )
        ]
    )
    service = make_service(engine, storage)
    notifications = []
    service.subscribe(notifications.append)

    service.start()

    try:
        assert wait_for(
            lambda: len(
                storage.list_events(current_session_id(storage))
            )
            >= 2
        )
    finally:
        service.stop()

    session_id = current_session_id(storage)
    events = storage.list_events(session_id)
    event_types = {event["type"] for event in events}

    assert "BLINK" in event_types
    assert "FATIGUE_WARNING" in event_types

    alerts = [
        event
        for event in events
        if event["type"] in {"FATIGUE_WARNING", "FATIGUE_CRITICAL"}
    ]
    assert len(alerts) == 1
    assert alerts[0]["level"] == AlertLevel.WARNING
    assert alerts[0]["metrics"]["state"] == FatigueState.WARNING

    alert_signals = [
        notification
        for notification in notifications
        if isinstance(notification, SignalNotification)
        and notification.kind == SIGNAL_ALERT
    ]
    assert alert_signals
    assert alert_signals[-1].payload.id == alerts[0]["id"]

    assessments = storage.list_assessments(session_id)
    assert any(
        assessment["state"] == FatigueState.WARNING
        for assessment in assessments
    )


def test_assessment_sampling_uses_effective_elapsed_time(storage: Storage):
    updates = [
        make_update(
            snapshot=make_snapshot(elapsed_seconds=elapsed),
        )
        for elapsed in (1.0, 2.0, 3.0, 6.0, 7.0)
    ]
    engine = FakeEngine(updates, repeat_last=True)
    service = make_service(
        engine,
        storage,
        assessment_interval_seconds=5.0,
    )

    service.start()

    try:
        assert wait_for(lambda: engine.step_calls >= 7)
    finally:
        service.stop()

    session_id = current_session_id(storage)
    assessments = storage.list_assessments(session_id)

    assert len(assessments) == 2


def test_paused_assessments_are_not_persisted(storage: Storage):
    updates = [
        make_update(
            snapshot=make_snapshot(
                elapsed_seconds=float(index),
                paused=True,
            ),
            assessment=make_assessment(paused=True),
        )
        for index in range(1, 4)
    ]
    engine = FakeEngine(updates, repeat_last=True)
    service = make_service(engine, storage)

    service.start()

    try:
        assert wait_for(lambda: engine.step_calls >= 4)
    finally:
        service.stop()

    session_id = current_session_id(storage)

    assert storage.list_assessments(session_id) == []


def test_recalibration_is_persisted_and_broadcast(storage: Storage):
    engine = FakeEngine(repeat_last=True)
    service = make_service(engine, storage)
    notifications = []
    service.subscribe(notifications.append)

    service.start()

    try:
        assert wait_for(
            lambda: service.latest_state().status == STATUS_RUNNING
        )
        assert service.request_recalibration() is True
        assert wait_for(lambda: engine.recalibration_calls == 1)

        session_id = current_session_id(storage)
        assert wait_for(
            lambda: any(
                event["type"] == EVENT_RECALIBRATION_REQUESTED
                for event in storage.list_events(session_id)
            )
        )
    finally:
        service.stop()

    session_id = current_session_id(storage)
    events = storage.list_events(session_id)

    assert any(
        event["type"] == EVENT_RECALIBRATION_REQUESTED
        for event in events
    )

    recalibration_signals = [
        notification
        for notification in notifications
        if isinstance(notification, SignalNotification)
        and notification.kind == SIGNAL_EVENT
        and notification.payload.type == EVENT_RECALIBRATION_REQUESTED
    ]
    assert recalibration_signals


def test_storage_failure_does_not_stop_monitoring():
    class FailingStorage:
        def start_session(self, started_at):
            return 1

        def finish_session(self, *args, **kwargs):
            return None

        def record_assessment(self, *args, **kwargs):
            raise RuntimeError("Fallo de escritura simulado.")

        def record_event(self, *args, **kwargs):
            raise RuntimeError("Fallo de escritura simulado.")

        def record_alert(self, *args, **kwargs):
            raise RuntimeError("Fallo de escritura simulado.")

    engine = FakeEngine(
        [
            make_update(
                events=(make_blink_event(),),
                alerts=(make_warning_alert(),),
                assessment=make_assessment(changed=True),
            )
        ],
        repeat_last=True,
    )
    service = MonitoringService(
        engine_factory=lambda: engine,
        storage=FailingStorage(),
        state_interval_seconds=0.01,
        poll_interval_seconds=0.001,
    )

    service.start()

    try:
        assert wait_for(lambda: engine.step_calls >= 5)
        assert service.latest_state().status == STATUS_RUNNING
    finally:
        service.stop()


def test_invalid_assessment_interval_is_rejected():
    with pytest.raises(ValueError, match="assessment_interval_seconds"):
        MonitoringService(
            lambda: FakeEngine(),
            assessment_interval_seconds=0.0,
        )
