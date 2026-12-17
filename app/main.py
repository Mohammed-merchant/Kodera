"""FastAPI application entrypoint."""

import asyncio
import logging
import time
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request, Response
from fastapi.responses import PlainTextResponse
from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from app import __version__
from app.api import v1
from app.api.routes import calcom_webhook, dashboard, exotel, health, webhooks
from app.api.ws import exotel_media, media
from app.core import metrics
from app.core.config import get_settings
from app.core.logging import get_logger, setup_logging
from app.db.session import create_session_factory
from app.pipeline import greeting as greeting_audio
from app.pipeline.voice_pipeline import preload, warm_llm, warm_up

settings = get_settings()
setup_logging(settings.log_level)
log = get_logger(__name__)
logging.getLogger().addHandler(metrics.LogCounter())  # warnings/errors -> /metrics


async def _warm_up_agent() -> None:
    try:
        # The slow imports run in a thread so startup (and /health) are not delayed. LiveKit
        # registers its plugins on the main thread only, so that short last step runs here.
        await asyncio.to_thread(preload)
        warm_up()
        log.info("voice_agent_ready")
    except Exception:
        log.exception("voice_agent_warm_up_failed")


async def _warm_llm(factory: async_sessionmaker[AsyncSession], plugins: asyncio.Task[None]) -> None:
    """After the plugins are loaded, put the prompt into the model server's cache."""
    try:
        await plugins
        await warm_llm(settings, factory)
    except Exception:
        log.exception("llm_warm_up_failed")


async def _bootstrap_owner(factory: async_sessionmaker[AsyncSession]) -> None:
    """Create the first super admin from PLATFORM_OWNER_EMAIL/PASSWORD if there is none."""
    if not (settings.platform_owner_email and settings.platform_owner_password.get_secret_value()):
        return
    from app.cli import create_platform_user

    try:
        created = await create_platform_user(
            factory, settings.platform_owner_email,
            settings.platform_owner_password.get_secret_value(), name="Owner", role="super_admin",
            only_if_none=True,
        )  # fmt: skip
        if created:
            log.info("platform_owner_created")
    except Exception:
        log.exception("platform_owner_bootstrap_failed")


async def _check_rls(engine: AsyncEngine) -> None:
    """Row-level security protects nothing if the app's database role skips it."""
    from app.db.roles import rls_enforced

    try:
        enforced = await rls_enforced(engine)
    except Exception:
        return  # the database is down; /ready reports that
    if enforced is False:
        log.warning("rls_not_enforced", hint="the app connects as a superuser or BYPASSRLS role; "
                    "run app.cli create-app-role and point DATABASE_URL at it")  # fmt: skip


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    # Clients connect lazily, so startup does not fail if a dependency is down;
    # /ready reports that instead.
    app.state.db_engine = create_async_engine(settings.database_url, pool_size=5, max_overflow=5)
    app.state.session_factory = create_session_factory(app.state.db_engine)
    app.state.redis = Redis.from_url(settings.redis_url)
    log.info("app_started", version=__version__, env=settings.app_env)
    await _bootstrap_owner(app.state.session_factory)
    await _check_rls(app.state.db_engine)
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


# No /docs, /redoc or /openapi.json: they would show anyone on the internet every endpoint.
app = FastAPI(
    title="AI Calling Agent",
    version=__version__,
    lifespan=lifespan,
    docs_url=None,
    redoc_url=None,
    openapi_url=None,
)
# The dashboards' API (own docs and error format). It shares the app's state (database, Redis)
# and dependency overrides (tests).
api_v1 = v1.build()
api_v1.state = app.state
api_v1.dependency_overrides = app.dependency_overrides
app.mount("/api/v1", api_v1)
app.include_router(health.router)
app.include_router(webhooks.router)
app.include_router(media.router)
app.include_router(exotel.router)
app.include_router(dashboard.router)
app.include_router(calcom_webhook.router)
app.include_router(exotel_media.router)


@app.middleware("http")
async def _measure(
    request: Request, call_next: Callable[[Request], Awaitable[Response]]
) -> Response:
    """Count and time every HTTP request for Grafana, by route template (not the raw path)."""
    started = time.perf_counter()
    status = 500
    try:
        response = await call_next(request)
        status = response.status_code
        return response
    finally:
        route = request.scope.get("route")
        path = getattr(route, "path", None) or "unmatched"
        if path not in ("/metrics", "/health"):
            method = request.method
            metrics.inc("http_requests_total", route=path, method=method, status=str(status))
            metrics.observe(
                "http_request_seconds", time.perf_counter() - started, route=path, method=method
            )


@app.get("/metrics", include_in_schema=False)
async def prometheus_metrics(request: Request) -> Response:
    """For Prometheus on the server's own Docker network only. Anything that came through the
    public tunnel (ngrok / Caddy add X-Forwarded-For) is refused."""
    if "x-forwarded-for" in request.headers:
        return Response(status_code=404)
    return PlainTextResponse(metrics.render(), media_type="text/plain; version=0.0.4")
