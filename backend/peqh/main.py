"""Entry point: `python -m peqh.main` (or uvicorn peqh.api.app:create_app --factory)."""

from __future__ import annotations

import uvicorn

from peqh.api.app import create_app
from peqh.config import Settings
from peqh.logging import configure_logging, get_logger


def run() -> None:
    configure_logging()
    settings = Settings()
    log = get_logger("peqh.main")
    log.info("peqh_starting", host=settings.host, port=settings.port, data_dir=str(settings.data_dir))
    app = create_app(settings)
    uvicorn.run(app, host=settings.host, port=settings.port)


if __name__ == "__main__":
    run()
