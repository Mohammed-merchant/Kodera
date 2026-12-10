"""FastAPI application entrypoint."""

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app import __version__
from app.api.routes import calcom_webhook, dashboard, exotel, health, webhooks
from app.api.ws import exotel_media, media
from app.core.config import get_settings
from app.core.logging import get_logger, setup_logging
from app.db.session import create_session_factory
from app.pipeline import greeting as greeting_audio
from app.pipeline.voice_pipeline import preload, warm_llm, warm_up

settings = get_settings()
setup_logging(settings.log_level)
log = get_logger(__name__)


async def _warm_up_agent() -> None:
    try:
        # The slow imports run in a thread so startup (and /health) are not delayed. LiveKit
        # registers its plugins on the main thread only, so that short last step runs here.
        await asyncio.to_thread(preload)
        warm_up()
        log.info("voice_agent_ready")
    except Exception:
        log.exception("voice_agent_warm_up_failed")


async def _warm_llm(
    factory: async_sessionmaker[AsyncSession], plugins: asyncio.Task[None]
) -> None:
    """After the plugins are loaded, put the prompt into the model server's cache."""
    try:
        await plugins
        await warm_llm(settings, factory)
    except Exception:
        log.exception("llm_warm_up_failed")


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    # Clients connect lazily, so startup does not fail if a dependency is down;
    # /ready reports that instead.
    app.state.db_engine = create_async_engine(settings.database_url, pool_size=5, max_overflow=5)
    app.state.session_factory = create_session_factory(app.state.db_engine)
    app.state.redis = Redis.from_url(settings.redis_url)
    log.info("app_started", version=__version__, env=settings.app_env)
    warm_up_task = None
    greeting_task = None
    llm_task = None
    if settings.voice_agent_enabled:
        warm_up_task = asyncio.create_task(_warm_up_agent())
        greeting_task = asyncio.create_task(greeting_audio.prefetch(settings))
        llm_task = asyncio.create_task(_warm_llm(app.state.session_factory, warm_up_task))
    hms_task = None
    if settings.booking_backend == "hms" and settings.hms_api_url:
        from app.business.booking_backend import keep_hms_warm

        hms_task = asyncio.create_task(keep_hms_warm(settings))
    try:
        yield
    finally:
        for task in (warm_up_task, greeting_task, llm_task, hms_task):
            if task:
                task.cancel()
        await app.state.redis.aclose()
        await app.state.db_engine.dispose()
        log.info("app_stopped")


app = FastAPI(title="AI Calling Agent", version=__version__, lifespan=lifespan)
app.include_router(health.router)
app.include_router(webhooks.router)
app.include_router(media.router)
app.include_router(exotel.router)
app.include_router(dashboard.router)
app.include_router(calcom_webhook.router)
app.include_router(exotel_media.router)
