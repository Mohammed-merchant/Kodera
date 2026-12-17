"""Plan limits, minutes used, and the development seed."""

import random
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app import seed
from app.core.passwords import verify_password
from app.db.models import Call, Contact, Plan, Tenant, TenantLimits, User
from app.services import usage


async def test_limits_come_from_the_plan_with_overrides(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    async with session_factory() as s, s.begin():
        s.add(Plan(key="growth", name="Growth", included_minutes=4000, max_concurrent_calls=5))
        s.add(Tenant(id=7, slug="t7", name="T7", plan_key="growth"))
    async with session_factory() as s:
        lim = await usage.limits_for(s, await s.get(Tenant, 7))  # type: ignore[arg-type]
    assert (lim.included_minutes, lim.max_concurrent_calls, lim.soft_warning_pct) == (4000, 5, 80)
    async with session_factory() as s, s.begin():
        s.add(TenantLimits(tenant_id=7, included_minutes=250, soft_warning_pct=90))
    async with session_factory() as s:
        lim = await usage.limits_for(s, await s.get(Tenant, 7))  # type: ignore[arg-type]
    assert (lim.included_minutes, lim.max_concurrent_calls, lim.soft_warning_pct) == (250, 5, 90)


async def test_minutes_used_counts_this_month_only_and_rounds_up(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    now = datetime.now(UTC)
    async with session_factory() as s, s.begin():
        s.add(Tenant(id=7, slug="t7", name="T7", plan_key="starter"))
        s.add(Call(tenant_id=7, provider_call_id="m1", started_at=now, duration_seconds=61))
        s.add(Call(tenant_id=7, provider_call_id="m2", started_at=now, duration_seconds=59))
        s.add(Call(tenant_id=8, provider_call_id="m3", started_at=now, duration_seconds=600))
        s.add(
            Call(
                tenant_id=7,
                provider_call_id="m4",
                started_at=usage.month_start() - timedelta(days=2),
                duration_seconds=900,
            )
        )
    async with session_factory() as s:
        assert await usage.minutes_used(s, 7) == 2  # 120 seconds


async def test_seed_builds_three_industries(
    session_factory: async_sessionmaker[AsyncSession], monkeypatch: object
) -> None:
    small = tuple(d.__class__(**{**d.__dict__, "volume": 40}) for d in seed.DEMOS)
    monkeypatch.setattr(seed, "DEMOS", small)  # type: ignore[attr-defined]
    for _ in range(2):  # running it again replaces the demo
        logins = await seed.seed(session_factory, "Demo-pass-123", random.Random(1))
    assert len(logins) == 10
    async with session_factory() as s:
        tenants = (await s.scalars(select(Tenant).order_by(Tenant.slug))).all()
        assert sorted(t.industry for t in tenants) == ["clinic", "real_estate", "restaurant"]
        per = dict(
            (await s.execute(select(Call.tenant_id, func.count()).group_by(Call.tenant_id))).all()
        )
        assert sorted(per.values()) == [40, 40, 40]
        outcomes = set((await s.scalars(select(Call.outcome))).all())
        assert {"booked", "lead", "message"} <= outcomes  # industries behave differently
        assert await s.scalar(select(func.count()).select_from(Contact)) > 0
        admin = await s.scalar(select(User).where(User.email == "admin@kodera.dev"))
        assert (
            admin
            and admin.role == "super_admin"
            and verify_password("Demo-pass-123", admin.password_hash)
        )
