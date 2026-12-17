"""Entry point: `python -m peqh.main` (or uvicorn peqh.api.app:create_app --factory)."""

from __future__ import annotations

import asyncio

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
    # Warm caches at startup so first page loads are instant (probes run in parallel
    # inside the driver; ~1-2s once here, not per page visit). ASGI transport calls
    # the real endpoints in-process, filling the same caches the routes use.
    async def _warm_all() -> None:
        await app.state.orchestrator.capabilities(refresh=True)
        import httpx

        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://peqh") as client:
            await client.get("/api/v1/agents")
            await client.get("/api/v1/models")

    try:
        asyncio.run(_warm_all())
    except Exception as exc:
        log.warning("capability_warmup_failed", error=f"{type(exc).__name__}: {exc}")
    uvicorn.run(app, host=settings.host, port=settings.port)


if __name__ == "__main__":
    run()
