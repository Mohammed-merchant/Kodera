"""ARQ worker: after-call jobs (summary, usage, notifications, webhooks) and housekeeping.

uv run arq app.workers.tasks.WorkerSettings
"""

import asyncio
from typing import Any

import structlog
from arq import cron
from arq.connections import RedisSettings
from redis.asyncio import Redis
from sqlalchemy import select
from sqlalchemy.ext.asyncio import create_async_engine

from app.business.call_flush import flush_orphans
from app.core.config import get_settings
from app.core.logging import setup_logging
from app.db.models import Tenant
from app.db.rls import rls_tenant
from app.db.session import create_session_factory
from app.events.consumers import consume_forever
from app.services import after_call, webhooks

log = structlog.get_logger(__name__)


async def log_call_event(ctx: dict[str, Any], event: dict[str, Any]) -> None:
    """Carrier events (call.started, call.completed...) are only logged."""
    log.info("call_event_received", type=event.get("type"), call_sid=event.get("call_sid"))


async def process_saved_call(ctx: dict[str, Any], call_id: int) -> str:
    result = await after_call.process_call(ctx["session_factory"], get_settings(), call_id)
    log.info("call_processed", call_id=call_id, result=result)
    return result


async def save_unsaved_calls(ctx: dict[str, Any]) -> None:
    """Every minute: write calls that ended (or died) without being saved to Postgres."""
    saved = await flush_orphans(ctx["event_redis"], ctx["session_factory"])
    if saved:
        log.info("unsaved_calls_recovered", count=saved)


async def process_missed_jobs(ctx: dict[str, Any]) -> None:
    """Every 5 minutes: saved calls of the last day not processed yet (lost event, model off)."""
    for call_id in await after_call.unprocessed(ctx["session_factory"]):
        await ctx["redis"].enqueue_job("process_saved_call", call_id, _job_id=f"call:{call_id}")


async def deliver_webhooks(ctx: dict[str, Any]) -> None:
    sent = await webhooks.deliver_due(ctx["session_factory"], get_settings())
    if sent:
        log.info("webhooks_attempted", count=sent)


async def call_reminders(ctx: dict[str, Any]) -> None:
    """Every minute: ring patients whose appointment is coming up (app/services/reminders.py)."""
    from app.services import reminders

    placed = await reminders.run(ctx["session_factory"], get_settings())
    if placed:
        log.info("reminder_calls_placed", count=placed)


async def dispatch_campaigns(ctx: dict[str, Any]) -> None:
    """Every 20 seconds: place the campaign calls that are due (app/services/campaigns.py)."""
    from app.services import campaigns

    await campaigns.dispatch(ctx["session_factory"], get_settings(), ctx["event_redis"])


async def purge_expired_data(ctx: dict[str, Any]) -> None:
    """Nightly: delete recordings and call details older than each client keeps them."""
    from app.services import retention

    await retention.purge_expired(ctx["session_factory"], get_settings())


async def roll_up_yesterday(ctx: dict[str, Any]) -> None:
    """Nightly: recompute yesterday's usage of every tenant (late-saved calls included)."""
    from datetime import UTC, datetime, timedelta

    day = (datetime.now(UTC) - timedelta(days=1)).date()
    token = rls_tenant.set(None)
    try:
        async with ctx["session_factory"]() as session:
            for tenant_id in (await session.scalars(select(Tenant.id))).all():
                await after_call.roll_up_day(session, tenant_id, day)
            await session.commit()
    finally:
        rls_tenant.reset(token)


async def startup(ctx: dict[str, Any]) -> None:
    settings = get_settings()
    setup_logging(settings.log_level)
    redis: Redis = Redis.from_url(settings.redis_url)
    ctx["event_redis"] = redis
    ctx["db_engine"] = create_async_engine(settings.database_url, pool_size=2, max_overflow=2)
    ctx["session_factory"] = create_session_factory(ctx["db_engine"])

    async def handler(event: dict[str, Any]) -> None:
        # Stream event -> ARQ job. ARQ gives retries and a result log; the job id makes a
        # repeated event run the job once.
        if event.get("type") == "call.saved" and event.get("payload", {}).get("call_id"):
            call_id = int(event["payload"]["call_id"])
            await ctx["redis"].enqueue_job("process_saved_call", call_id, _job_id=f"call:{call_id}")
        else:
            await ctx["redis"].enqueue_job("log_call_event", event)

    ctx["consumer_task"] = asyncio.create_task(consume_forever(redis, handler))
    log.info("worker_started")


async def shutdown(ctx: dict[str, Any]) -> None:
    ctx["consumer_task"].cancel()
    await ctx["event_redis"].aclose()
    await ctx["db_engine"].dispose()
    log.info("worker_stopped")


class WorkerSettings:
    functions = [log_call_event, process_saved_call]
    cron_jobs = [
        cron(save_unsaved_calls, second={0}, run_at_startup=True),  # every minute
        cron(deliver_webhooks, second={30}),  # every minute
        cron(call_reminders, second={45}),  # every minute
        cron(dispatch_campaigns, second={5, 25, 45}),  # the outbound queue, every 20 seconds
        cron(process_missed_jobs, minute=set(range(0, 60, 5)), second={15}),
        cron(roll_up_yesterday, hour={0}, minute={20}, second={0}),
        cron(purge_expired_data, hour={2}, minute={40}, second={0}),  # every night
    ]
    on_startup = startup
    on_shutdown = shutdown
    redis_settings = RedisSettings.from_dsn(get_settings().redis_url)
    max_jobs = 5
