"""Aplicación FastAPI del backend local."""

from __future__ import annotations

import asyncio
import contextlib
import ipaddress
import logging
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from fastapi import FastAPI, HTTPException, Query, WebSocket, WebSocketDisconnect
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from backend.contracts import (
    HealthPayload,
    MonitoringStatePayload,
    PersistedAssessmentPayload,
    PersistedEventPayload,
    SessionPayload,
    StateMessage,
    notification_message,
    state_payload,
)
from backend.monitoring_service import (
    MonitoringService,
    Notification,
    StateNotification,
)
from backend.storage import Storage

logger = logging.getLogger(__name__)

_WEBSOCKET_QUEUE_SIZE = 64
_WEBSOCKET_POLL_SECONDS = 0.25
_WEB_DIR = Path(__file__).resolve().parents[1] / "web"


def create_app(service: MonitoringService) -> FastAPI:
    """Crea la aplicación con el servicio de monitoreo indicado."""

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        yield
        await asyncio.to_thread(service.stop)

    app = FastAPI(
        title="VirtualCompanion API",
        description=(
            "API local para iniciar el monitoreo, consultar el estado "
            "y recibir eventos. No almacena imágenes ni video."
        ),
        version="0.1.0",
        lifespan=lifespan,
    )
    app.state.monitoring_service = service

    @app.middleware("http")
    async def restrict_to_local(request, call_next):
        """Rechaza solicitudes con Host u Origin que no sean locales."""

        if not _host_is_local(request.headers.get("host")):
            return JSONResponse(
                status_code=400,
                content={
                    "detail": "El servicio solo acepta conexiones locales."
                },
            )

        if not _origin_is_local(request.headers.get("origin")):
            return JSONResponse(
                status_code=403,
                content={"detail": "El origen de la solicitud no es local."},
            )

        return await call_next(request)

    @app.get("/api/health", response_model=HealthPayload)
    def health() -> HealthPayload:
        """Comprueba que el servicio responde."""

        return HealthPayload()

    @app.get(
        "/api/monitoring",
        response_model=MonitoringStatePayload,
    )
    def monitoring_state() -> MonitoringStatePayload:
        """Devuelve el último estado conocido del monitoreo."""

        return state_payload(service.latest_state())

    @app.post(
        "/api/monitoring/start",
        response_model=MonitoringStatePayload,
        status_code=202,
    )
    def start_monitoring() -> MonitoringStatePayload:
        """Inicia una sesión de monitoreo."""

        if not service.start():
            raise HTTPException(
                status_code=409,
                detail="El monitoreo ya está en ejecución.",
            )

        return state_payload(service.latest_state())

    @app.post(
        "/api/monitoring/stop",
        response_model=MonitoringStatePayload,
    )
    def stop_monitoring() -> MonitoringStatePayload:
        """Detiene la sesión de monitoreo y libera la cámara."""

        if not service.stop():
            raise HTTPException(
                status_code=409,
                detail="El monitoreo no está en ejecución.",
            )

        return state_payload(service.latest_state())

    @app.post(
        "/api/monitoring/recalibrate",
        response_model=MonitoringStatePayload,
        status_code=202,
    )
    def recalibrate_monitoring() -> MonitoringStatePayload:
        """Solicita una recalibración durante la sesión activa."""

        if not service.request_recalibration():
            raise HTTPException(
                status_code=409,
                detail="El monitoreo no está en ejecución.",
            )

        return state_payload(service.latest_state())

    @app.get("/api/sessions", response_model=list[SessionPayload])
    def list_sessions(
        limit: int = Query(default=50, ge=1, le=50),
    ) -> list[dict]:
        """Devuelve hasta 50 sesiones recientes."""

        storage = _storage_or_503(service)
        return storage.list_sessions(limit=limit)

    @app.get("/api/sessions/{session_id}", response_model=SessionPayload)
    def get_session(session_id: int) -> dict:
        """Devuelve una sesión persistida."""

        storage = _storage_or_503(service)
        return _session_or_404(storage, session_id)

    @app.get(
        "/api/sessions/{session_id}/assessments",
        response_model=list[PersistedAssessmentPayload],
    )
    def list_session_assessments(session_id: int) -> list[dict]:
        """Devuelve las evaluaciones de una sesión en orden temporal."""

        storage = _storage_or_503(service)
        _session_or_404(storage, session_id)
        return storage.list_assessments(session_id)

    @app.get(
        "/api/sessions/{session_id}/events",
        response_model=list[PersistedEventPayload],
    )
    def list_session_events(session_id: int) -> list[dict]:
        """Devuelve los eventos de una sesión en orden temporal."""

        storage = _storage_or_503(service)
        _session_or_404(storage, session_id)
        return storage.list_events(session_id)

    @app.websocket("/ws/monitoring")
    async def monitoring_stream(websocket: WebSocket) -> None:
        """Envía el estado, los eventos y las alertas en tiempo real."""

        if not _host_is_local(websocket.headers.get("host")):
            await websocket.close(code=1008, reason="Host no local.")
            return

        if not _origin_is_local(websocket.headers.get("origin")):
            await websocket.close(code=1008, reason="Origen no local.")
            return

        await websocket.accept()

        broadcaster = _WebSocketBroadcaster(
            websocket,
            asyncio.get_running_loop(),
        )
        unsubscribe = service.subscribe(broadcaster.publish)
        disconnected = asyncio.Event()
        watcher = asyncio.create_task(
            _watch_disconnect(websocket, disconnected)
        )

        try:
            initial = StateNotification(
                sequence=service.latest_sequence(),
                state=service.latest_state(),
            )
            await websocket.send_json(
                StateMessage(
                    sequence=initial.sequence,
                    payload=state_payload(initial.state),
                ).model_dump(mode="json")
            )
            await broadcaster.stream(disconnected)
        except (WebSocketDisconnect, RuntimeError):
            pass
        finally:
            unsubscribe()
            watcher.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await watcher

    if not _WEB_DIR.is_dir():
        raise RuntimeError(f"No se encontró el directorio web local: {_WEB_DIR}")

    app.mount(
        "/",
        StaticFiles(directory=_WEB_DIR, html=True),
        name="web",
    )

    return app


class _WebSocketBroadcaster:
    """Puente entre el hilo del motor y una conexión WebSocket."""

    def __init__(
        self,
        websocket: WebSocket,
        loop: asyncio.AbstractEventLoop,
    ) -> None:
        self._websocket = websocket
        self._loop = loop
        self._queue: asyncio.Queue[dict[str, Any]] = asyncio.Queue(
            maxsize=_WEBSOCKET_QUEUE_SIZE
        )

    def publish(self, notification: Notification) -> None:
        """Recibe notificaciones desde el hilo del motor."""

        try:
            self._loop.call_soon_threadsafe(
                self._enqueue,
                notification,
            )
        except RuntimeError:
            # El bucle ya se cerró porque el cliente se desconectó.
            pass

    def _enqueue(self, notification: Notification) -> None:
        """Convierte y encola la notificación en el hilo del event loop."""

        try:
            message = notification_message(notification)
        except Exception:
            logger.exception("No se pudo serializar una notificación.")
            return

        if self._queue.full():
            with contextlib.suppress(asyncio.QueueEmpty):
                self._queue.get_nowait()

        self._queue.put_nowait(message)

    async def stream(self, disconnected: asyncio.Event) -> None:
        """Envía los mensajes encolados hasta que el cliente se va."""

        while not disconnected.is_set():
            try:
                message = await asyncio.wait_for(
                    self._queue.get(),
                    timeout=_WEBSOCKET_POLL_SECONDS,
                )
            except TimeoutError:
                continue

            await self._websocket.send_json(message)


async def _watch_disconnect(
    websocket: WebSocket,
    disconnected: asyncio.Event,
) -> None:
    """Detecta el cierre de la conexión mientras se envían mensajes."""

    try:
        while True:
            await websocket.receive_text()
    except (WebSocketDisconnect, RuntimeError):
        pass
    finally:
        disconnected.set()


def _storage_or_503(service: MonitoringService) -> Storage:
    """Devuelve el repositorio persistente o responde 503."""

    storage = service.storage

    if storage is None:
        raise HTTPException(
            status_code=503,
            detail="Persistencia SQLite no disponible.",
        )

    return storage


def _session_or_404(storage: Storage, session_id: int) -> dict:
    """Devuelve una sesión o responde 404."""

    session = storage.get_session(session_id)

    if session is None:
        raise HTTPException(
            status_code=404,
            detail="Sesión no encontrada.",
        )

    return session


def _host_is_local(value: str | None) -> bool:
    """Comprueba que el encabezado Host apunte al equipo local."""

    if not value:
        return False

    try:
        parsed = urlsplit(f"//{value}")
    except ValueError:
        return False

    return _is_loopback_name(parsed.hostname)


def _origin_is_local(value: str | None) -> bool:
    """Comprueba que el encabezado Origin, si existe, sea local."""

    if value is None:
        return True

    try:
        parsed = urlsplit(value)
    except ValueError:
        return False

    if parsed.scheme not in {"http", "https"}:
        return False

    return _is_loopback_name(parsed.hostname)


def _is_loopback_name(name: str | None) -> bool:
    """Indica si un nombre o dirección corresponde a loopback."""

    if not name:
        return False

    if name.lower() == "localhost":
        return True

    try:
        return ipaddress.ip_address(name).is_loopback
    except ValueError:
        return False
