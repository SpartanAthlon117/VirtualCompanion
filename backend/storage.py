"""Persistencia SQLite local de sesiones, evaluaciones y eventos."""

from __future__ import annotations

import json
import logging
import math
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator, Mapping

from vision.src.models import (
    AlertEvent,
    AlertLevel,
    Assessment,
    MetricsSnapshot,
    VisionEvent,
)

logger = logging.getLogger(__name__)

SCHEMA_VERSION = 1

SESSION_RUNNING = "RUNNING"
SESSION_COMPLETED = "COMPLETED"
SESSION_ABORTED = "ABORTED"

_FINAL_SESSION_STATUSES = frozenset(
    {
        SESSION_COMPLETED,
        SESSION_ABORTED,
    }
)

_DEFAULT_BUSY_TIMEOUT_SECONDS = 5.0

_SCHEMA = """
CREATE TABLE IF NOT EXISTS sessions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    started_at TEXT NOT NULL,
    ended_at TEXT,
    status TEXT NOT NULL CHECK (
        status IN ('RUNNING', 'COMPLETED', 'ABORTED')
    ),
    notes TEXT
);

CREATE TABLE IF NOT EXISTS assessments (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id INTEGER NOT NULL
        REFERENCES sessions(id) ON DELETE CASCADE,
    captured_at TEXT NOT NULL,
    state TEXT NOT NULL CHECK (
        state IN ('NORMAL', 'WARNING', 'FATIGUE')
    ),
    alert_level TEXT NOT NULL CHECK (
        alert_level IN ('NONE', 'INFO', 'WARNING', 'CRITICAL')
    ),
    ear REAL,
    perclos REAL,
    blink_rate REAL,
    reasons_json TEXT NOT NULL DEFAULT '[]'
);

CREATE TABLE IF NOT EXISTS events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id INTEGER NOT NULL
        REFERENCES sessions(id) ON DELETE CASCADE,
    occurred_at TEXT NOT NULL,
    type TEXT NOT NULL,
    level TEXT NOT NULL CHECK (
        level IN ('NONE', 'INFO', 'WARNING', 'CRITICAL')
    ),
    message TEXT NOT NULL,
    metrics_json TEXT NOT NULL DEFAULT '{}'
);

CREATE INDEX IF NOT EXISTS idx_assessments_session_time
    ON assessments(session_id, captured_at);

CREATE INDEX IF NOT EXISTS idx_events_session_time
    ON events(session_id, occurred_at);
"""


class Storage:
    """
    Repositorio SQLite local para el historial del monitoreo.

    Cada operación abre una conexión propia. Esto evita compartir una
    conexión entre el hilo del motor y el hilo de la API, y permite
    usar SQLite con WAL sin bloquear la lectura durante una escritura.
    """

    def __init__(
        self,
        database_path: str | Path,
        *,
        busy_timeout_seconds: float = _DEFAULT_BUSY_TIMEOUT_SECONDS,
    ) -> None:
        if busy_timeout_seconds <= 0:
            raise ValueError(
                "busy_timeout_seconds debe ser mayor que cero."
            )

        self._database_path = Path(database_path)
        self._busy_timeout_seconds = busy_timeout_seconds

    @property
    def database_path(self) -> Path:
        """Ruta del archivo SQLite."""

        return self._database_path

    def initialize(self) -> None:
        """
        Crea el esquema y deja la base lista para una sesión nueva.

        Las sesiones que quedaron en `RUNNING` por un cierre abrupto se
        marcan como `ABORTED` para que el historial no las confunda con
        sesiones activas.
        """

        self._database_path.parent.mkdir(parents=True, exist_ok=True)

        with self._connect() as connection:
            connection.execute("PRAGMA journal_mode = WAL")
            connection.executescript(_SCHEMA)

            version = int(
                connection.execute("PRAGMA user_version").fetchone()[0]
            )

            if version > SCHEMA_VERSION:
                raise RuntimeError(
                    "La base de datos usa una versión de esquema más "
                    f"reciente ({version}) que la soportada "
                    f"({SCHEMA_VERSION})."
                )

            if version == 0:
                connection.execute(
                    f"PRAGMA user_version = {SCHEMA_VERSION}"
                )

            self._abort_orphan_sessions(connection)

    def start_session(self, started_at: datetime) -> int:
        """Crea una sesión en estado `RUNNING` y devuelve su identificador."""

        with self._connect() as connection:
            cursor = connection.execute(
                """
                INSERT INTO sessions (started_at, status)
                VALUES (?, ?)
                """,
                (_format_datetime(started_at), SESSION_RUNNING),
            )
            return int(cursor.lastrowid)

    def finish_session(
        self,
        session_id: int,
        ended_at: datetime,
        *,
        status: str = SESSION_COMPLETED,
        notes: str | None = None,
    ) -> None:
        """Cierra una sesión activa con estado `COMPLETED` o `ABORTED`."""

        if status not in _FINAL_SESSION_STATUSES:
            raise ValueError(
                "El estado final debe ser COMPLETED o ABORTED."
            )

        with self._connect() as connection:
            cursor = connection.execute(
                """
                UPDATE sessions
                SET ended_at = ?, status = ?, notes = ?
                WHERE id = ? AND status = ?
                """,
                (
                    _format_datetime(ended_at),
                    status,
                    _clean_notes(notes),
                    session_id,
                    SESSION_RUNNING,
                ),
            )

            if cursor.rowcount == 0:
                logger.warning(
                    "La sesión %s no estaba activa al intentar cerrarla.",
                    session_id,
                )

    def record_assessment(
        self,
        session_id: int,
        snapshot: MetricsSnapshot,
        assessment: Assessment,
    ) -> int:
        """Guarda una evaluación y devuelve su identificador."""

        with self._connect() as connection:
            cursor = connection.execute(
                """
                INSERT INTO assessments (
                    session_id,
                    captured_at,
                    state,
                    alert_level,
                    ear,
                    perclos,
                    blink_rate,
                    reasons_json
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    session_id,
                    _format_datetime(snapshot.captured_at),
                    assessment.state,
                    assessment.alert_level,
                    _finite_or_none(snapshot.average_ear),
                    _finite_or_none(snapshot.perclos),
                    _finite_or_none(snapshot.blink_rate_per_minute),
                    json.dumps(
                        list(assessment.reasons),
                        ensure_ascii=False,
                    ),
                ),
            )
            return int(cursor.lastrowid)

    def record_event(
        self,
        session_id: int,
        event: VisionEvent,
        *,
        level: str = AlertLevel.INFO,
        metrics: Mapping[str, Any] | None = None,
    ) -> int:
        """Guarda un evento de visión y devuelve su identificador."""

        payload = dict(metrics or {})
        duration = _finite_or_none(event.duration_seconds)

        if duration is not None:
            payload.setdefault("duration_seconds", duration)

        with self._connect() as connection:
            cursor = connection.execute(
                """
                INSERT INTO events (
                    session_id,
                    occurred_at,
                    type,
                    level,
                    message,
                    metrics_json
                )
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    session_id,
                    _format_datetime(event.occurred_at),
                    event.type,
                    level,
                    event.message,
                    json.dumps(payload, ensure_ascii=False),
                ),
            )
            return int(cursor.lastrowid)

    def record_alert(
        self,
        session_id: int,
        alert: AlertEvent,
        snapshot: MetricsSnapshot,
        assessment: Assessment,
    ) -> int:
        """Guarda una alerta como evento y devuelve su identificador."""

        metrics = metrics_payload(snapshot, assessment)

        with self._connect() as connection:
            cursor = connection.execute(
                """
                INSERT INTO events (
                    session_id,
                    occurred_at,
                    type,
                    level,
                    message,
                    metrics_json
                )
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    session_id,
                    _format_datetime(alert.occurred_at),
                    alert.type,
                    alert.level,
                    alert.message,
                    json.dumps(metrics, ensure_ascii=False),
                ),
            )
            return int(cursor.lastrowid)

    def get_session(self, session_id: int) -> dict[str, Any] | None:
        """Devuelve una sesión o `None` si no existe."""

        with self._connect() as connection:
            row = connection.execute(
                """
                SELECT id, started_at, ended_at, status, notes
                FROM sessions
                WHERE id = ?
                """,
                (session_id,),
            ).fetchone()

        return dict(row) if row is not None else None

    def list_sessions(self, *, limit: int = 100) -> list[dict[str, Any]]:
        """Devuelve las sesiones más recientes."""

        if limit <= 0:
            raise ValueError("limit debe ser mayor que cero.")

        with self._connect() as connection:
            rows = connection.execute(
                """
                SELECT id, started_at, ended_at, status, notes
                FROM sessions
                ORDER BY started_at DESC, id DESC
                LIMIT ?
                """,
                (limit,),
            ).fetchall()

        return [dict(row) for row in rows]

    def list_assessments(
        self,
        session_id: int,
    ) -> list[dict[str, Any]]:
        """Devuelve las evaluaciones de una sesión en orden temporal."""

        with self._connect() as connection:
            rows = connection.execute(
                """
                SELECT
                    id,
                    session_id,
                    captured_at,
                    state,
                    alert_level,
                    ear,
                    perclos,
                    blink_rate,
                    reasons_json
                FROM assessments
                WHERE session_id = ?
                ORDER BY captured_at, id
                """,
                (session_id,),
            ).fetchall()

        return [_assessment_record(row) for row in rows]

    def list_events(self, session_id: int) -> list[dict[str, Any]]:
        """Devuelve los eventos de una sesión en orden temporal."""

        with self._connect() as connection:
            rows = connection.execute(
                """
                SELECT
                    id,
                    session_id,
                    occurred_at,
                    type,
                    level,
                    message,
                    metrics_json
                FROM events
                WHERE session_id = ?
                ORDER BY occurred_at, id
                """,
                (session_id,),
            ).fetchall()

        return [_event_record(row) for row in rows]

    def _abort_orphan_sessions(
        self,
        connection: sqlite3.Connection,
    ) -> None:
        """Marca como `ABORTED` las sesiones que quedaron abiertas."""

        cursor = connection.execute(
            """
            UPDATE sessions
            SET ended_at = ?, status = ?
            WHERE status = ?
            """,
            (
                _format_datetime(_utc_now()),
                SESSION_ABORTED,
                SESSION_RUNNING,
            ),
        )

        if cursor.rowcount:
            logger.warning(
                "Se marcaron %s sesiones huérfanas como ABORTED.",
                cursor.rowcount,
            )

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        """Abre una conexión configurada y la cierra al terminar."""

        connection = sqlite3.connect(
            str(self._database_path),
            timeout=self._busy_timeout_seconds,
        )
        connection.row_factory = sqlite3.Row

        try:
            connection.execute("PRAGMA foreign_keys = ON")
            connection.execute(
                "PRAGMA busy_timeout = "
                f"{int(self._busy_timeout_seconds * 1000)}"
            )
            yield connection
            connection.commit()
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()


def _utc_now() -> datetime:
    """Devuelve la fecha y hora actual en UTC."""

    return datetime.now(timezone.utc)


def _format_datetime(value: datetime) -> str:
    """Normaliza una fecha a ISO 8601 en UTC."""

    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)

    return value.astimezone(timezone.utc).isoformat()


def _finite_or_none(value: float | None) -> float | None:
    """Convierte valores no finitos en `None` para SQLite."""

    if value is None:
        return None

    number = float(value)
    return number if math.isfinite(number) else None


def _clean_notes(notes: str | None) -> str | None:
    """Limita las notas para no guardar mensajes desproporcionados."""

    if notes is None:
        return None

    text = notes.strip()

    if not text:
        return None

    return text[:1000]


def metrics_payload(
    snapshot: MetricsSnapshot,
    assessment: Assessment,
) -> dict[str, Any]:
    """Resume las métricas asociadas a un evento o una alerta."""

    return {
        "elapsed_seconds": _finite_or_none(snapshot.elapsed_seconds),
        "face_present": snapshot.face_present,
        "average_ear": _finite_or_none(snapshot.average_ear),
        "perclos": _finite_or_none(snapshot.perclos),
        "blink_count": snapshot.blink_count,
        "state": assessment.state,
        "alert_level": assessment.alert_level,
    }


def _assessment_record(row: sqlite3.Row) -> dict[str, Any]:
    """Convierte una fila de evaluación en un diccionario legible."""

    record = dict(row)
    record["reasons"] = json.loads(record.pop("reasons_json"))
    return record


def _event_record(row: sqlite3.Row) -> dict[str, Any]:
    """Convierte una fila de evento en un diccionario legible."""

    record = dict(row)
    record["metrics"] = json.loads(record.pop("metrics_json"))
    return record
