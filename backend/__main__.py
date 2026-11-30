"""Arranque del backend local con uvicorn."""

from __future__ import annotations

import uvicorn

from backend.app import create_app
from backend.monitoring_service import MonitoringService
from backend.storage import Storage
from config.logging_setup import configure_logging
from config.settings import load_settings
from vision.src.engine import VisionEngine


def main() -> None:
    """Inicia el servidor local y conecta el motor de visión real."""

    settings = load_settings()
    logger = configure_logging(settings.logging)

    storage = Storage(settings.storage.database_path)
    storage.initialize()

    service = MonitoringService(
        engine_factory=lambda: VisionEngine(settings),
        storage=storage,
        assessment_interval_seconds=(
            settings.storage.assessment_interval_seconds
        ),
    )
    app = create_app(service)
    url = f"http://{settings.web.host}:{settings.web.port}"

    logger.info("Backend local disponible en %s", url)
    print(f"Backend local disponible en {url}")

    uvicorn.run(
        app,
        host=settings.web.host,
        port=settings.web.port,
    )


if __name__ == "__main__":
    main()
