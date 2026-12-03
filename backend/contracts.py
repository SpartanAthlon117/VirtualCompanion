"""Contratos JSON del backend local."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field

from backend.monitoring_service import (
    SIGNAL_ALERT,
    SIGNAL_EVENT,
    MonitoringState,
    Notification,
    SignalNotification,
    StateNotification,
)
from vision.src.models import (
    AlertEvent,
    Assessment,
    CalibrationStatus,
    MetricsSnapshot,
    VisionEvent,
)

MonitoringStatus = Literal[
    "STOPPED",
    "STARTING",
    "RUNNING",
    "STOPPING",
    "ERROR",
]

FatigueStateName = Literal["NORMAL", "WARNING", "FATIGUE"]
AlertLevelName = Literal["NONE", "INFO", "WARNING", "CRITICAL"]
SessionStatusName = Literal["RUNNING", "COMPLETED", "ABORTED"]


class HealthPayload(BaseModel):
    """Respuesta de comprobación del servicio."""

    status: Literal["ok"] = "ok"


class SnapshotPayload(BaseModel):
    """Indicadores visuales observados en un instante."""

    captured_at: datetime
    elapsed_seconds: float
    face_present: bool
    left_ear: float | None = None
    right_ear: float | None = None
    average_ear: float | None = None
    eye_state: str | None = None
    blink_count: int
    last_closed_duration: float | None = None
    mean_closed_duration: float | None = None
    blink_rate_per_minute: float
    time_since_last_blink: float | None = None
    current_closed_duration: float | None = None
    prolonged_closure_count: int
    prolonged_active: bool
    perclos: float | None = None
    perclos_window_seconds: float
    paused: bool


class AssessmentPayload(BaseModel):
    """Evaluación experimental del estado de fatiga."""

    state: FatigueStateName
    reasons: list[str]
    changed: bool
    paused: bool
    alert_level: AlertLevelName


class CalibrationPayload(BaseModel):
    """Estado de la calibración del EAR."""

    completed: bool
    paused: bool
    progress: float
    sample_count: int
    current_ear: float | None = None
    reference_ear: float | None = None
    eye_threshold: float | None = None


class VisionEventPayload(BaseModel):
    """Evento relevante generado por el pipeline de visión."""

    type: str
    occurred_at: datetime
    message: str
    duration_seconds: float | None = None


class AlertPayload(BaseModel):
    """Alerta generada al entrar en un estado elevado."""

    type: str
    level: str
    message: str
    occurred_at: datetime
    id: int | None = None


class MonitoringStatePayload(BaseModel):
    """Estado completo del monitoreo."""

    status: MonitoringStatus
    started_at: datetime | None = None
    updated_at: datetime | None = None
    error: str | None = None
    session_id: int | None = None
    snapshot: SnapshotPayload | None = None
    calibration: CalibrationPayload | None = None
    assessment: AssessmentPayload | None = None


class SessionPayload(BaseModel):
    """Fila de una sesión persistida."""

    id: int
    started_at: datetime
    ended_at: datetime | None = None
    status: SessionStatusName
    notes: str | None = None


class PersistedAssessmentPayload(BaseModel):
    """Evaluación persistida asociada a una sesión."""

    id: int
    session_id: int
    captured_at: datetime
    state: FatigueStateName
    alert_level: AlertLevelName
    ear: float | None = None
    perclos: float | None = None
    blink_rate: float | None = None
    reasons: list[str]


class PersistedEventPayload(BaseModel):
    """Evento persistido asociado a una sesión."""

    id: int
    session_id: int
    occurred_at: datetime
    type: str
    level: AlertLevelName
    message: str
    metrics: dict[str, Any]


class StateMessage(BaseModel):
    """Mensaje WebSocket con el estado completo."""

    type: Literal["state"] = "state"
    sequence: int = Field(ge=0)
    payload: MonitoringStatePayload


class EventMessage(BaseModel):
    """Mensaje WebSocket con un evento de visión."""

    type: Literal["event"] = "event"
    sequence: int = Field(ge=0)
    payload: VisionEventPayload


class AlertMessage(BaseModel):
    """Mensaje WebSocket con una alerta."""

    type: Literal["alert"] = "alert"
    sequence: int = Field(ge=0)
    payload: AlertPayload


def snapshot_payload(snapshot: MetricsSnapshot) -> SnapshotPayload:
    """Convierte una instantánea interna en su contrato JSON."""

    return SnapshotPayload(
        captured_at=snapshot.captured_at,
        elapsed_seconds=snapshot.elapsed_seconds,
        face_present=snapshot.face_present,
        left_ear=snapshot.left_ear,
        right_ear=snapshot.right_ear,
        average_ear=snapshot.average_ear,
        eye_state=snapshot.eye_state,
        blink_count=snapshot.blink_count,
        last_closed_duration=snapshot.last_closed_duration,
        mean_closed_duration=snapshot.mean_closed_duration,
        blink_rate_per_minute=snapshot.blink_rate_per_minute,
        time_since_last_blink=snapshot.time_since_last_blink,
        current_closed_duration=snapshot.current_closed_duration,
        prolonged_closure_count=snapshot.prolonged_closure_count,
        prolonged_active=snapshot.prolonged_active,
        perclos=snapshot.perclos,
        perclos_window_seconds=snapshot.perclos_window_seconds,
        paused=snapshot.paused,
    )


def assessment_payload(assessment: Assessment) -> AssessmentPayload:
    """Convierte una evaluación interna en su contrato JSON."""

    return AssessmentPayload(
        state=assessment.state,
        reasons=list(assessment.reasons),
        changed=assessment.changed,
        paused=assessment.paused,
        alert_level=assessment.alert_level,
    )


def calibration_payload(
    calibration: CalibrationStatus,
) -> CalibrationPayload:
    """Convierte el estado de calibración en su contrato JSON."""

    return CalibrationPayload(
        completed=calibration.completed,
        paused=calibration.paused,
        progress=calibration.progress,
        sample_count=calibration.sample_count,
        current_ear=calibration.current_ear,
        reference_ear=calibration.reference_ear,
        eye_threshold=calibration.eye_threshold,
    )


def event_payload(event: VisionEvent) -> VisionEventPayload:
    """Convierte un evento interno en su contrato JSON."""

    return VisionEventPayload(
        type=event.type,
        occurred_at=event.occurred_at,
        message=event.message,
        duration_seconds=event.duration_seconds,
    )


def alert_payload(alert: AlertEvent) -> AlertPayload:
    """Convierte una alerta interna en su contrato JSON."""

    return AlertPayload(
        type=alert.type,
        level=alert.level,
        message=alert.message,
        occurred_at=alert.occurred_at,
        id=alert.id,
    )


def state_payload(state: MonitoringState) -> MonitoringStatePayload:
    """Convierte el estado del servicio en su contrato JSON."""

    return MonitoringStatePayload(
        status=state.status,
        started_at=state.started_at,
        updated_at=state.updated_at,
        error=state.error,
        session_id=state.session_id,
        snapshot=(
            snapshot_payload(state.snapshot)
            if state.snapshot is not None
            else None
        ),
        calibration=(
            calibration_payload(state.calibration)
            if state.calibration is not None
            else None
        ),
        assessment=(
            assessment_payload(state.assessment)
            if state.assessment is not None
            else None
        ),
    )


def notification_message(notification: Notification) -> dict:
    """Convierte una notificación en un mensaje WebSocket serializable."""

    if isinstance(notification, StateNotification):
        message: StateMessage | EventMessage | AlertMessage = StateMessage(
            sequence=notification.sequence,
            payload=state_payload(notification.state),
        )
    elif notification.kind == SIGNAL_EVENT:
        message = EventMessage(
            sequence=notification.sequence,
            payload=event_payload(notification.payload),
        )
    elif notification.kind == SIGNAL_ALERT:
        message = AlertMessage(
            sequence=notification.sequence,
            payload=alert_payload(notification.payload),
        )
    else:
        raise ValueError(
            f"Tipo de notificación desconocido: {notification.kind}"
        )

    return message.model_dump(mode="json")
