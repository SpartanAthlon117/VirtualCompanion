"""Pruebas del servicio de monitoreo con un motor simulado."""

from __future__ import annotations

import pytest

from backend.monitoring_service import (
    SIGNAL_ALERT,
    SIGNAL_EVENT,
    STATUS_ERROR,
    STATUS_RUNNING,
    STATUS_STOPPED,
    MonitoringService,
    SignalNotification,
    StateNotification,
)
from backend.tests.support import (
    FakeEngine,
    make_assessment,
    make_blink_event,
    make_update,
    make_warning_alert,
    wait_for,
)
from vision.src.models import FatigueState


class FailingStartEngine(FakeEngine):
    """Motor que falla al iniciar."""

    def start(self) -> None:
        raise RuntimeError("No se pudo abrir la cámara.")

    def step(self):
        raise AssertionError("No debería llamarse a step().")


class FailingStepEngine(FakeEngine):
    """Motor que falla al procesar un frame."""

    def step(self):
        raise RuntimeError("No se pudo leer un frame.")


def make_service(engine: FakeEngine) -> MonitoringService:
    """Crea un servicio con intervalos cortos para las pruebas."""

    return MonitoringService(
        engine_factory=lambda: engine,
        state_interval_seconds=0.01,
        poll_interval_seconds=0.001,
    )


def test_start_runs_engine_and_publishes_state():
    engine = FakeEngine()
    service = make_service(engine)
    notifications = []
    service.subscribe(notifications.append)

    assert service.start() is True

    try:
        assert wait_for(
            lambda: service.latest_state().status == STATUS_RUNNING
        )
        assert wait_for(
            lambda: service.latest_state().snapshot is not None
        )
        assert engine.start_calls == 1
        assert engine.step_calls > 0
        assert any(
            isinstance(item, StateNotification) for item in notifications
        )
    finally:
        service.stop()


def test_start_is_rejected_while_running():
    engine = FakeEngine()
    service = make_service(engine)

    assert service.start() is True

    try:
        assert wait_for(
            lambda: service.latest_state().status == STATUS_RUNNING
        )
        assert service.start() is False
    finally:
        service.stop()


def test_stop_releases_engine_and_marks_stopped():
    engine = FakeEngine()
    service = make_service(engine)

    service.start()
    assert wait_for(lambda: service.latest_state().status == STATUS_RUNNING)

    assert service.stop() is True

    assert service.latest_state().status == STATUS_STOPPED
    assert engine.stop_calls == 1
    assert service.stop() is False


def test_events_and_alerts_are_broadcast_in_order():
    engine = FakeEngine(
        [
            make_update(
                events=(make_blink_event(),),
                alerts=(make_warning_alert(),),
                assessment=make_assessment(
                    state=FatigueState.WARNING,
                    changed=True,
                ),
            )
        ]
    )
    service = make_service(engine)
    notifications = []
    service.subscribe(notifications.append)

    service.start()

    try:
        assert wait_for(
            lambda: sum(
                isinstance(item, SignalNotification)
                for item in notifications
            )
            >= 2
        )
    finally:
        service.stop()

    signals = [
        item
        for item in notifications
        if isinstance(item, SignalNotification)
    ]

    assert [signal.kind for signal in signals] == [
        SIGNAL_EVENT,
        SIGNAL_ALERT,
    ]
    assert signals[0].payload.type == "BLINK"
    assert signals[1].payload.level == "WARNING"

    sequences = [signal.sequence for signal in notifications]
    assert sequences == sorted(sequences)
    assert len(sequences) == len(set(sequences))


def test_recalibration_is_applied_by_the_worker():
    engine = FakeEngine()
    service = make_service(engine)

    service.start()

    try:
        assert wait_for(
            lambda: service.latest_state().status == STATUS_RUNNING
        )
        assert service.request_recalibration() is True
        assert wait_for(lambda: engine.recalibration_calls == 1)
    finally:
        service.stop()


def test_recalibration_is_rejected_without_session():
    engine = FakeEngine()
    service = make_service(engine)

    assert service.request_recalibration() is False


def test_engine_start_failure_sets_error_state():
    engine = FailingStartEngine()
    service = make_service(engine)

    assert service.start() is True

    assert wait_for(lambda: service.latest_state().status == STATUS_ERROR)
    assert wait_for(lambda: engine.stop_calls == 1)

    state = service.latest_state()
    assert state.status == STATUS_ERROR
    assert state.error == "No se pudo abrir la cámara."
    assert service.stop() is False


def test_engine_step_failure_sets_error_state():
    engine = FailingStepEngine()
    service = make_service(engine)

    assert service.start() is True

    assert wait_for(lambda: service.latest_state().status == STATUS_ERROR)
    assert wait_for(lambda: engine.stop_calls == 1)
    assert service.latest_state().error == "No se pudo leer un frame."


def test_failing_listener_does_not_stop_monitoring():
    engine = FakeEngine()
    service = make_service(engine)
    received = []

    def broken_listener(_notification):
        raise RuntimeError("Suscriptor defectuoso.")

    service.subscribe(broken_listener)
    service.subscribe(received.append)

    service.start()

    try:
        assert wait_for(lambda: len(received) > 0)
        assert wait_for(
            lambda: service.latest_state().status == STATUS_RUNNING
        )
    finally:
        service.stop()


@pytest.mark.parametrize(
    ("argument", "value"),
    [
        ("state_interval_seconds", -0.1),
        ("poll_interval_seconds", 0.0),
        ("stop_timeout_seconds", 0.0),
    ],
)
def test_invalid_intervals_are_rejected(argument, value):
    with pytest.raises(ValueError):
        MonitoringService(
            FakeEngine,
            **{argument: value},
        )
