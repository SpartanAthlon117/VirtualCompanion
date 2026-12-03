"""Servicio de monitoreo que ejecuta el motor fuera del event loop."""

from __future__ import annotations

import logging
import threading
import time
from dataclasses import dataclass, replace
from datetime import datetime, timezone
from typing import Callable, Protocol

from backend.storage import (
    SESSION_ABORTED,
    SESSION_COMPLETED,
    Storage,
    metrics_payload,
)
from vision.src.models import (
    AlertEvent,
    Assessment,
    CalibrationStatus,
    MetricsSnapshot,
    PipelineUpdate,
    VisionEvent,
)

logger = logging.getLogger(__name__)

STATUS_STOPPED = "STOPPED"
STATUS_STARTING = "STARTING"
STATUS_RUNNING = "RUNNING"
STATUS_STOPPING = "STOPPING"
STATUS_ERROR = "ERROR"

SIGNAL_EVENT = "event"
SIGNAL_ALERT = "alert"

EVENT_RECALIBRATION_REQUESTED = "RECALIBRATION_REQUESTED"


class EngineFrameLike(Protocol):
    """Frame devuelto por el motor de visión."""

    update: PipelineUpdate


class VisionEngineLike(Protocol):
    """Interfaz mínima que el servicio necesita del motor de visión."""

    def start(self) -> None: ...

    def step(self) -> EngineFrameLike: ...

    def stop(self) -> None: ...

    def restart_calibration(self) -> None: ...


@dataclass(frozen=True)
class MonitoringState:
    """Estado interno que se expone a través de la API."""

    status: str
    started_at: datetime | None = None
    updated_at: datetime | None = None
    error: str | None = None
    session_id: int | None = None
    snapshot: MetricsSnapshot | None = None
    calibration: CalibrationStatus | None = None
    assessment: Assessment | None = None


@dataclass(frozen=True)
class StateNotification:
    """Notificación con el estado completo del monitoreo."""

    sequence: int
    state: MonitoringState


@dataclass(frozen=True)
class SignalNotification:
    """Notificación de un evento de visión o de una alerta."""

    sequence: int
    kind: str
    payload: VisionEvent | AlertEvent


Notification = StateNotification | SignalNotification
Listener = Callable[[Notification], None]


def _utc_now() -> datetime:
    """Devuelve la fecha y hora actual en UTC."""

    return datetime.now(timezone.utc)


class MonitoringService:
    """
    Coordina el motor de visión en un hilo de trabajo.

    El motor se ejecuta fuera del event loop de FastAPI. El servicio
    guarda el último estado y distribuye notificaciones a los
    suscriptores, que deben ser seguros entre hilos.
    """

    def __init__(
        self,
        engine_factory: Callable[[], VisionEngineLike],
        *,
        storage: Storage | None = None,
        assessment_interval_seconds: float = 5.0,
        state_interval_seconds: float = 0.25,
        poll_interval_seconds: float = 0.01,
        stop_timeout_seconds: float = 5.0,
        clock: Callable[[], datetime] | None = None,
    ) -> None:
        if assessment_interval_seconds <= 0:
            raise ValueError(
                "assessment_interval_seconds debe ser mayor que cero."
            )

        if state_interval_seconds < 0:
            raise ValueError("state_interval_seconds no puede ser negativo.")

        if poll_interval_seconds <= 0:
            raise ValueError("poll_interval_seconds debe ser mayor que cero.")

        if stop_timeout_seconds <= 0:
            raise ValueError("stop_timeout_seconds debe ser mayor que cero.")

        self._engine_factory = engine_factory
        self._storage = storage
        self._assessment_interval_seconds = assessment_interval_seconds
        self._state_interval_seconds = state_interval_seconds
        self._poll_interval_seconds = poll_interval_seconds
        self._stop_timeout_seconds = stop_timeout_seconds
        self._clock = clock or _utc_now

        self._lock = threading.RLock()
        self._listeners: list[Listener] = []
        self._thread: threading.Thread | None = None
        self._stop_event = threading.Event()
        self._recalibrate_event = threading.Event()
        self._state = MonitoringState(status=STATUS_STOPPED)
        self._sequence = 0
        self._session_id: int | None = None
        self._last_assessment_elapsed: float | None = None

    def start(self) -> bool:
        """
        Inicia el monitoreo en un hilo de trabajo.

        Devuelve False si ya hay una sesión activa o iniciándose. Los
        errores de cámara o del motor se reflejan después en el estado.
        """

        with self._lock:
            if self._thread is not None and self._thread.is_alive():
                return False

            self._stop_event.clear()
            self._recalibrate_event.clear()

            now = self._clock()
            session_id = self._create_session(now)
            self._session_id = session_id
            self._state = MonitoringState(
                status=STATUS_STARTING,
                started_at=now,
                updated_at=now,
                session_id=session_id,
            )
            self._last_assessment_elapsed = None
            self._thread = threading.Thread(
                target=self._run,
                name="virtualcompanion-monitoring",
                daemon=True,
            )
            self._thread.start()

        self._publish_state()
        return True

    def stop(self) -> bool:
        """
        Solicita la detención y espera al hilo de trabajo.

        Devuelve False si no hay una sesión activa.
        """

        with self._lock:
            thread = self._thread

            if thread is None or not thread.is_alive():
                return False

            stopping = self._state.status != STATUS_ERROR

            if stopping:
                self._state = replace(
                    self._state,
                    status=STATUS_STOPPING,
                    updated_at=self._clock(),
                )

        self._stop_event.set()

        if stopping:
            self._publish_state()

        thread.join(self._stop_timeout_seconds)

        if thread.is_alive():
            logger.warning(
                "El hilo de monitoreo no terminó en el tiempo esperado."
            )

        return True

    def request_recalibration(self) -> bool:
        """
        Solicita una recalibración al hilo de trabajo.

        Devuelve False si el monitoreo no está en ejecución. La
        petición se aplica antes del siguiente frame para no modificar
        el pipeline desde dos hilos a la vez.
        """

        with self._lock:
            if self._state.status != STATUS_RUNNING:
                return False

            self._recalibrate_event.set()
            return True

    @property
    def storage(self) -> Storage | None:
        """Repositorio persistente asociado al servicio."""

        return self._storage

    def latest_state(self) -> MonitoringState:
        """Devuelve el último estado conocido."""

        with self._lock:
            return self._state

    def latest_sequence(self) -> int:
        """Devuelve el número de la última notificación emitida."""

        with self._lock:
            return self._sequence

    def subscribe(self, listener: Listener) -> Callable[[], None]:
        """
        Registra un suscriptor de notificaciones.

        Devuelve una función para cancelar la suscripción.
        """

        with self._lock:
            self._listeners.append(listener)

        def unsubscribe() -> None:
            with self._lock:
                if listener in self._listeners:
                    self._listeners.remove(listener)

        return unsubscribe

    def _run(self) -> None:
        """Bucle de trabajo del motor de visión."""

        engine: VisionEngineLike | None = None
        failed = False

        try:
            engine = self._engine_factory()
            engine.start()
            self._set_running()

            last_state_at = 0.0

            while not self._stop_event.is_set():
                if self._recalibrate_event.is_set():
                    self._recalibrate_event.clear()
                    engine.restart_calibration()
                    self._last_assessment_elapsed = None
                    self._record_recalibration()
                    logger.info("Recalibración solicitada.")

                frame = engine.step()
                update = frame.update
                self._apply_update(update)

                now = time.monotonic()
                publish_due = (
                    now - last_state_at >= self._state_interval_seconds
                )

                if (
                    update.events
                    or update.alerts
                    or update.assessment.changed
                    or publish_due
                ):
                    self._publish_state()
                    last_state_at = now

                self._stop_event.wait(self._poll_interval_seconds)

        except Exception as error:
            # El motor es un componente externo: cualquier fallo se
            # informa por la API y se registra, en lugar de dejar el
            # hilo muerto sin explicación.
            failed = True
            logger.exception("El monitoreo se detuvo por un error.")
            self._fail(error)

        finally:
            if engine is not None:
                try:
                    engine.stop()
                except Exception:
                    logger.exception(
                        "No fue posible liberar el motor de visión."
                    )

            with self._lock:
                self._thread = None
                session_id = self._session_id
                error = self._state.error if failed else None
                self._session_id = None
                self._last_assessment_elapsed = None
                self._state = replace(
                    self._state,
                    status=(STATUS_ERROR if failed else STATUS_STOPPED),
                    updated_at=self._clock(),
                )

            self._finish_session(session_id, failed, error)
            self._publish_state()

    def _set_running(self) -> None:
        """Marca el servicio como en ejecución."""

        with self._lock:
            self._state = replace(
                self._state,
                status=STATUS_RUNNING,
                error=None,
                updated_at=self._clock(),
            )

        self._publish_state()

    def _fail(self, error: Exception) -> None:
        """Guarda el error que detuvo el monitoreo."""

        detail = str(error) or error.__class__.__name__

        with self._lock:
            self._state = replace(
                self._state,
                status=STATUS_ERROR,
                error=detail,
                updated_at=self._clock(),
            )

        self._publish_state()

    def _apply_update(self, update: PipelineUpdate) -> None:
        """Guarda la actualización y emite eventos y alertas."""

        with self._lock:
            self._state = replace(
                self._state,
                snapshot=update.snapshot,
                calibration=update.calibration,
                assessment=update.assessment,
                updated_at=self._clock(),
            )

        self._persist_assessment(update)

        for event in update.events:
            self._persist_event(update, event)
            self._publish_signal(SIGNAL_EVENT, event)

        for alert in update.alerts:
            published = self._persist_alert(update, alert)
            self._publish_signal(SIGNAL_ALERT, published)

    def _persist_assessment(self, update: PipelineUpdate) -> None:
        """Guarda una evaluación periódica o por cambio de estado."""

        if self._storage is None or self._session_id is None:
            return

        if update.snapshot.paused:
            return

        if not self._should_persist_assessment(update):
            return

        try:
            self._storage.record_assessment(
                self._session_id,
                update.snapshot,
                update.assessment,
            )
        except Exception:
            logger.exception("No se pudo guardar la evaluación.")

    def _should_persist_assessment(self, update: PipelineUpdate) -> bool:
        """Decide si la evaluación actual debe guardarse."""

        elapsed = float(update.snapshot.elapsed_seconds)

        if update.assessment.changed:
            self._last_assessment_elapsed = elapsed
            return True

        if self._last_assessment_elapsed is None:
            self._last_assessment_elapsed = elapsed
            return True

        # La recalibración reinicia el tiempo de observación efectiva.
        if elapsed < self._last_assessment_elapsed:
            self._last_assessment_elapsed = elapsed
            return True

        if (
            elapsed - self._last_assessment_elapsed
            >= self._assessment_interval_seconds
        ):
            self._last_assessment_elapsed = elapsed
            return True

        return False

    def _persist_event(
        self,
        update: PipelineUpdate,
        event: VisionEvent,
    ) -> None:
        """Guarda un evento de visión junto con sus métricas."""

        if self._storage is None or self._session_id is None:
            return

        try:
            self._storage.record_event(
                self._session_id,
                event,
                metrics=metrics_payload(
                    update.snapshot,
                    update.assessment,
                ),
            )
        except Exception:
            logger.exception(
                "No se pudo guardar el evento %s.",
                event.type,
            )

    def _persist_alert(
        self,
        update: PipelineUpdate,
        alert: AlertEvent,
    ) -> AlertEvent:
        """Guarda una alerta y devuelve su versión con identificador."""

        if self._storage is None or self._session_id is None:
            return alert

        try:
            alert_id = self._storage.record_alert(
                self._session_id,
                alert,
                update.snapshot,
                update.assessment,
            )
        except Exception:
            logger.exception(
                "No se pudo guardar la alerta %s.",
                alert.type,
            )
            return alert

        return replace(alert, id=alert_id)

    def _create_session(self, started_at: datetime) -> int | None:
        """Crea la sesión persistente al iniciar el monitoreo."""

        if self._storage is None:
            return None

        try:
            return self._storage.start_session(started_at)
        except Exception:
            logger.exception("No se pudo crear la sesión en SQLite.")
            return None

    def _finish_session(
        self,
        session_id: int | None,
        failed: bool,
        error: str | None,
    ) -> None:
        """Cierra la sesión persistente al terminar el hilo."""

        if self._storage is None or session_id is None:
            return

        status = SESSION_ABORTED if failed else SESSION_COMPLETED

        try:
            self._storage.finish_session(
                session_id,
                self._clock(),
                status=status,
                notes=error if failed else None,
            )
        except Exception:
            logger.exception("No se pudo cerrar la sesión en SQLite.")

    def _record_recalibration(self) -> None:
        """Registra y difunde la solicitud de recalibración."""

        event = VisionEvent(
            type=EVENT_RECALIBRATION_REQUESTED,
            occurred_at=self._clock(),
            message="Recalibración solicitada.",
        )

        if self._storage is not None and self._session_id is not None:
            try:
                self._storage.record_event(
                    self._session_id,
                    event,
                )
            except Exception:
                logger.exception("No se pudo guardar la recalibración.")

        self._publish_signal(SIGNAL_EVENT, event)

    def _publish_state(self) -> None:
        """Envía el estado actual a los suscriptores."""

        with self._lock:
            self._sequence += 1
            notification = StateNotification(
                sequence=self._sequence,
                state=self._state,
            )
            listeners = tuple(self._listeners)

        self._dispatch(listeners, notification)

    def _publish_signal(
        self,
        kind: str,
        payload: VisionEvent | AlertEvent,
    ) -> None:
        """Envía un evento o una alerta a los suscriptores."""

        with self._lock:
            self._sequence += 1
            notification = SignalNotification(
                sequence=self._sequence,
                kind=kind,
                payload=payload,
            )
            listeners = tuple(self._listeners)

        self._dispatch(listeners, notification)

    def _dispatch(
        self,
        listeners: tuple[Listener, ...],
        notification: Notification,
    ) -> None:
        """Invoca a los suscriptores sin propagar sus fallos."""

        for listener in listeners:
            try:
                listener(notification)
            except Exception:
                # Un suscriptor defectuoso no debe detener el monitoreo.
                logger.exception(
                    "Un suscriptor falló al recibir una notificación."
                )
