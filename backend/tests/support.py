"""Utilidades de prueba del backend, sin cámara."""

from __future__ import annotations

import threading
import time
from dataclasses import dataclass
from datetime import datetime, timezone

from vision.src.models import (
    AlertEvent,
    AlertLevel,
    AlertType,
    Assessment,
    CalibrationStatus,
    FatigueState,
    MetricsSnapshot,
    PipelineUpdate,
    VisionEvent,
    VisionEventType,
)

CAPTURED_AT = datetime(2026, 1, 1, 12, 0, tzinfo=timezone.utc)


def make_snapshot(**overrides) -> MetricsSnapshot:
    """Construye una instantánea con valores válidos por defecto."""

    values = {
        "captured_at": CAPTURED_AT,
        "elapsed_seconds": 30.0,
        "face_present": True,
        "left_ear": 0.30,
        "right_ear": 0.31,
        "average_ear": 0.305,
        "eye_state": "OPEN",
        "blink_count": 4,
        "last_closed_duration": 0.2,
        "mean_closed_duration": 0.18,
        "blink_rate_per_minute": 12.0,
        "time_since_last_blink": 1.0,
        "current_closed_duration": None,
        "prolonged_closure_count": 0,
        "prolonged_active": False,
        "perclos": 0.05,
        "perclos_window_seconds": 60.0,
        "paused": False,
    }
    values.update(overrides)
    return MetricsSnapshot(**values)


def make_calibration(**overrides) -> CalibrationStatus:
    """Construye un estado de calibración completado."""

    values = {
        "completed": True,
        "paused": False,
        "progress": 1.0,
        "sample_count": 60,
        "current_ear": 0.305,
        "reference_ear": 0.31,
        "eye_threshold": 0.217,
    }
    values.update(overrides)
    return CalibrationStatus(**values)


def make_assessment(**overrides) -> Assessment:
    """Construye una evaluación normal por defecto."""

    values = {
        "state": FatigueState.NORMAL,
        "reasons": ("PERCLOS dentro del rango normal.",),
        "changed": False,
        "paused": False,
        "alert_level": AlertLevel.NONE,
    }
    values.update(overrides)
    return Assessment(**values)


def make_update(
    *,
    snapshot: MetricsSnapshot | None = None,
    calibration: CalibrationStatus | None = None,
    events: tuple[VisionEvent, ...] = (),
    assessment: Assessment | None = None,
    alerts: tuple[AlertEvent, ...] = (),
) -> PipelineUpdate:
    """Construye una actualización completa del pipeline."""

    return PipelineUpdate(
        snapshot=snapshot or make_snapshot(),
        calibration=calibration or make_calibration(),
        events=events,
        assessment=assessment or make_assessment(),
        alerts=alerts,
    )


def make_blink_event() -> VisionEvent:
    """Construye un evento de parpadeo."""

    return VisionEvent(
        type=VisionEventType.BLINK,
        occurred_at=CAPTURED_AT,
        message="Parpadeo detectado.",
        duration_seconds=0.2,
    )


def make_warning_alert() -> AlertEvent:
    """Construye una alerta de advertencia."""

    return AlertEvent(
        type=AlertType.FATIGUE_WARNING,
        level=AlertLevel.WARNING,
        message="Se detectó un posible episodio de fatiga.",
        occurred_at=CAPTURED_AT,
    )


@dataclass(frozen=True)
class FakeFrame:
    """Frame mínimo que consume el servicio."""

    update: PipelineUpdate


class FakeEngine:
    """Motor controlado que no utiliza cámara ni MediaPipe."""

    def __init__(
        self,
        updates: list[PipelineUpdate] | None = None,
        *,
        repeat_last: bool = False,
    ) -> None:
        self._updates = list(updates or [])
        self._default = make_update()
        self._repeat_last = repeat_last
        self._last_update: PipelineUpdate | None = None
        self._lock = threading.Lock()
        self.started = threading.Event()
        self.start_calls = 0
        self.stop_calls = 0
        self.step_calls = 0
        self.recalibration_calls = 0

    def start(self) -> None:
        with self._lock:
            self.start_calls += 1
        self.started.set()

    def step(self) -> FakeFrame:
        with self._lock:
            self.step_calls += 1

            if self._updates:
                update = self._updates.pop(0)
            elif self._repeat_last and self._last_update is not None:
                update = self._last_update
            else:
                update = self._default

            self._last_update = update

        return FakeFrame(update)

    def stop(self) -> None:
        with self._lock:
            self.stop_calls += 1

    def restart_calibration(self) -> None:
        with self._lock:
            self.recalibration_calls += 1


def wait_for(condition, timeout: float = 2.0) -> bool:
    """Espera a que se cumpla una condición con un límite de tiempo."""

    deadline = time.monotonic() + timeout

    while time.monotonic() < deadline:
        if condition():
            return True
        time.sleep(0.005)

    return condition()
