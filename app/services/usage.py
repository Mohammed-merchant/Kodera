"""Plan limits and minutes used. Enforcement at call start comes in Phase 7; the numbers live here
so the dashboards and the call path read the same values."""

from dataclasses import dataclass
from datetime import UTC, datetime

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Call, Plan, Tenant, TenantLimits

DEFAULT_PLANS = (
    # key, name, monthly price (paise), included minutes, concurrent calls, overage per minute
    ("trial", "Trial", 0, 100, 1, 0),
    ("starter", "Starter", 4_999_00, 1_000, 2, 6_00),
    ("growth", "Growth", 14_999_00, 4_000, 5, 5_00),
    ("enterprise", "Enterprise", 49_999_00, 15_000, 20, 4_00),
)


@dataclass(frozen=True)
class Limits:
    included_minutes: int
    max_concurrent_calls: int
    soft_warning_pct: int
    hard_block: bool


async def limits_for(session: AsyncSession, tenant: Tenant) -> Limits:
    plan = await session.get(Plan, tenant.plan_key)
    over = await session.get(TenantLimits, tenant.id)
    minutes = plan.included_minutes if plan else 0
    concurrent = plan.max_concurrent_calls if plan else 1
    if over is not None:
        minutes = over.included_minutes if over.included_minutes is not None else minutes
        if over.max_concurrent_calls is not None:
            concurrent = over.max_concurrent_calls
        return Limits(minutes, concurrent, over.soft_warning_pct, over.hard_block)
    return Limits(minutes, concurrent, 80, True)


def month_start(now: datetime | None = None) -> datetime:
    now = now or datetime.now(UTC)
    return now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)


async def minutes_used(session: AsyncSession, tenant_id: int, since: datetime | None = None) -> int:
    seconds = await session.scalar(
        select(func.coalesce(func.sum(Call.duration_seconds), 0)).where(
            Call.tenant_id == tenant_id, Call.started_at >= (since or month_start())
        )
    )
    return (int(seconds or 0) + 59) // 60
