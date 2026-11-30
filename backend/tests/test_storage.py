"""Pruebas de la persistencia SQLite, sin cámara ni FastAPI."""

from __future__ import annotations

import sqlite3
from datetime import datetime, timezone

import pytest

from backend.storage import (
    SCHEMA_VERSION,
    SESSION_ABORTED,
    SESSION_COMPLETED,
    SESSION_RUNNING,
    Storage,
)
from backend.tests.support import (
    CAPTURED_AT,
    make_assessment,
    make_blink_event,
    make_snapshot,
    make_warning_alert,
)
from vision.src.models import AlertLevel, FatigueState


@pytest.fixture
def storage(tmp_path) -> Storage:
    """Repositorio inicializado sobre una base temporal."""

    repository = Storage(tmp_path / "virtualcompanion.db")
    repository.initialize()
    return repository


def test_initialize_creates_schema_and_version(tmp_path):
    database_path = tmp_path / "nested" / "data.db"
    repository = Storage(database_path)

    repository.initialize()

    assert database_path.exists()

    with sqlite3.connect(database_path) as connection:
        version = connection.execute("PRAGMA user_version").fetchone()[0]
        tables = {
            row[0]
            for row in connection.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table'"
            )
        }

    assert version == SCHEMA_VERSION
    assert {"sessions", "assessments", "events"} <= tables


def test_initialize_is_idempotent(storage: Storage):
    storage.initialize()
    storage.initialize()

    assert storage.list_sessions() == []


def test_start_session_creates_running_row(storage: Storage):
    session_id = storage.start_session(CAPTURED_AT)

    session = storage.get_session(session_id)

    assert session is not None
    assert session["id"] == session_id
    assert session["status"] == SESSION_RUNNING
    assert session["started_at"] == CAPTURED_AT.isoformat()
    assert session["ended_at"] is None
    assert session["notes"] is None


def test_finish_session_marks_completed(storage: Storage):
    session_id = storage.start_session(CAPTURED_AT)
    ended_at = datetime(2026, 1, 1, 12, 5, tzinfo=timezone.utc)

    storage.finish_session(session_id, ended_at)

    session = storage.get_session(session_id)

    assert session is not None
    assert session["status"] == SESSION_COMPLETED
    assert session["ended_at"] == ended_at.isoformat()


def test_finish_session_marks_aborted_with_notes(storage: Storage):
    session_id = storage.start_session(CAPTURED_AT)

    storage.finish_session(
        session_id,
        CAPTURED_AT,
        status=SESSION_ABORTED,
        notes="No se pudo abrir la cámara.",
    )

    session = storage.get_session(session_id)

    assert session is not None
    assert session["status"] == SESSION_ABORTED
    assert session["notes"] == "No se pudo abrir la cámara."


def test_finish_session_rejects_unknown_status(storage: Storage):
    session_id = storage.start_session(CAPTURED_AT)

    with pytest.raises(ValueError, match="COMPLETED o ABORTED"):
        storage.finish_session(
            session_id,
            CAPTURED_AT,
            status="RUNNING",
        )


def test_initialize_aborts_orphan_sessions(tmp_path):
    database_path = tmp_path / "orphan.db"
    first = Storage(database_path)
    first.initialize()
    session_id = first.start_session(CAPTURED_AT)

    second = Storage(database_path)
    second.initialize()

    session = second.get_session(session_id)

    assert session is not None
    assert session["status"] == SESSION_ABORTED
    assert session["ended_at"] is not None


def test_record_assessment_persists_metrics_and_reasons(storage: Storage):
    session_id = storage.start_session(CAPTURED_AT)
    snapshot = make_snapshot(
        average_ear=0.301,
        perclos=0.17,
        blink_rate_per_minute=9.5,
    )
    assessment = make_assessment(
        state=FatigueState.WARNING,
        alert_level=AlertLevel.WARNING,
        reasons=("PERCLOS elevado.", "Cierre ocular prolongado."),
    )

    assessment_id = storage.record_assessment(
        session_id,
        snapshot,
        assessment,
    )

    records = storage.list_assessments(session_id)

    assert len(records) == 1
    record = records[0]
    assert record["id"] == assessment_id
    assert record["session_id"] == session_id
    assert record["captured_at"] == CAPTURED_AT.isoformat()
    assert record["state"] == FatigueState.WARNING
    assert record["alert_level"] == AlertLevel.WARNING
    assert record["ear"] == 0.301
    assert record["perclos"] == 0.17
    assert record["blink_rate"] == 9.5
    assert record["reasons"] == [
        "PERCLOS elevado.",
        "Cierre ocular prolongado.",
    ]


def test_record_event_persists_duration_and_metrics(storage: Storage):
    session_id = storage.start_session(CAPTURED_AT)

    event_id = storage.record_event(
        session_id,
        make_blink_event(),
        metrics={"state": FatigueState.NORMAL},
    )

    records = storage.list_events(session_id)

    assert len(records) == 1
    record = records[0]
    assert record["id"] == event_id
    assert record["type"] == "BLINK"
    assert record["level"] == AlertLevel.INFO
    assert record["message"] == "Parpadeo detectado."
    assert record["metrics"] == {
        "state": FatigueState.NORMAL,
        "duration_seconds": 0.2,
    }


def test_record_alert_returns_database_id(storage: Storage):
    session_id = storage.start_session(CAPTURED_AT)
    snapshot = make_snapshot(perclos=0.31, average_ear=0.22)
    assessment = make_assessment(
        state=FatigueState.FATIGUE,
        alert_level=AlertLevel.CRITICAL,
    )

    alert_id = storage.record_alert(
        session_id,
        make_warning_alert(),
        snapshot,
        assessment,
    )

    records = storage.list_events(session_id)

    assert len(records) == 1
    record = records[0]
    assert record["id"] == alert_id
    assert record["type"] == "FATIGUE_WARNING"
    assert record["level"] == AlertLevel.WARNING
    assert record["metrics"]["state"] == FatigueState.FATIGUE
    assert record["metrics"]["alert_level"] == AlertLevel.CRITICAL
    assert record["metrics"]["perclos"] == 0.31
    assert record["metrics"]["average_ear"] == 0.22


def test_events_are_isolated_by_session(storage: Storage):
    first = storage.start_session(CAPTURED_AT)
    second = storage.start_session(CAPTURED_AT)

    storage.record_event(first, make_blink_event())
    storage.record_event(second, make_blink_event())

    assert len(storage.list_events(first)) == 1
    assert len(storage.list_events(second)) == 1


def test_foreign_key_rejects_unknown_session(storage: Storage):
    with pytest.raises(sqlite3.IntegrityError):
        storage.record_event(999, make_blink_event())


def test_list_sessions_orders_recent_first(storage: Storage):
    first = storage.start_session(CAPTURED_AT)
    later = datetime(2026, 1, 1, 13, 0, tzinfo=timezone.utc)
    second = storage.start_session(later)

    sessions = storage.list_sessions()

    assert [session["id"] for session in sessions] == [second, first]


def test_list_sessions_rejects_invalid_limit(storage: Storage):
    with pytest.raises(ValueError, match="limit"):
        storage.list_sessions(limit=0)


def test_naive_datetimes_are_stored_as_utc(storage: Storage):
    naive = datetime(2026, 1, 1, 12, 0)
    session_id = storage.start_session(naive)

    session = storage.get_session(session_id)

    assert session is not None
    assert session["started_at"] == "2026-01-01T12:00:00+00:00"


def test_unknown_future_schema_is_rejected(tmp_path):
    database_path = tmp_path / "future.db"
    repository = Storage(database_path)
    repository.initialize()

    with sqlite3.connect(database_path) as connection:
        connection.execute("PRAGMA user_version = 99")

    with pytest.raises(RuntimeError, match="versión de esquema"):
        repository.initialize()
