"""Queries and JSON shapes shared by the super admin console and the client dashboard.

Everything here takes a tenant id and only ever reads that tenant's rows. Times go out as ISO
8601 in UTC; the browser shows them in the client's own time zone (tenant_timezone()).
"""

from collections import Counter
from datetime import UTC, date, datetime, timedelta
from typing import Any

from sqlalchemy import Select, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.business import agent_config
from app.business.appointments import schedule_from_settings
from app.core.config import Settings
from app.db.models import Appointment, Call, Lead, Tenant, TenantNumber, User

PAGE_MAX = 100


def iso(dt: datetime | None) -> str | None:
    if dt is None:
        return None
    return (dt if dt.tzinfo else dt.replace(tzinfo=UTC)).isoformat()


def tenant_settings(settings: Settings, tenant: Tenant) -> Settings:
    return agent_config.apply(settings, tenant.agent_config)


def tenant_timezone(settings: Settings, tenant: Tenant) -> str:
    return tenant_settings(settings, tenant).clinic_timezone_name


def like(q: str) -> str:
    return "%" + q.strip().replace("\\", "").replace("%", "").replace("_", "")[:60] + "%"


def page_args(page: int, size: int) -> tuple[int, int]:
    size = max(1, min(size, PAGE_MAX))
    return max(0, (max(page, 1) - 1) * size), size


async def paged(
    session: AsyncSession, stmt: Select[Any], page: int, size: int
) -> tuple[list[Any], int]:
    total = await session.scalar(select(func.count()).select_from(stmt.order_by(None).subquery()))
    offset, limit = page_args(page, size)
    rows = (await session.scalars(stmt.offset(offset).limit(limit))).all()
    return list(rows), int(total or 0)


# ---------- shapes ----------


def call_row(c: Call) -> dict[str, Any]:
    return {
        "id": c.id,
        "from": c.from_number or "",
        "to": c.to_number or "",
        "direction": c.direction or "inbound",
        "status": c.status,
        "outcome": c.outcome,
        "duration_seconds": c.duration_seconds,
        "turns": c.turn_count,
        "avg_response_ms": c.avg_response_ms,
        "started_at": iso(c.started_at),
    }


def appointment_row(a: Appointment) -> dict[str, Any]:
    return {
        "id": a.id,
        "name": a.patient_name,
        "phone": a.phone,
        "reason": a.reason or "",
        "doctor": a.doctor or "",
        "slot_start": iso(a.slot_start),
        "status": a.status,
        "source": a.source,
        "via_call": bool(a.booked_via_call),
        "created_at": iso(a.created_at),
    }


def lead_row(lead: Lead) -> dict[str, Any]:
    return {
        "id": lead.id,
        "name": lead.name,
        "phone": lead.phone,
        "email": lead.email,
        "status": lead.status,
        "source": lead.source,
        "notes": lead.notes,
        "call_count": lead.call_count,
        "last_contact_at": iso(lead.last_contact_at),
        "created_at": iso(lead.created_at),
    }


def user_row(u: User) -> dict[str, Any]:
    return {
        "id": u.id,
        "email": u.email,
        "name": u.name,
        "role": u.role,
        "active": u.active,
        "last_login_at": iso(u.last_login_at),
        "created_at": iso(u.created_at),
    }


def tenant_row(t: Tenant) -> dict[str, Any]:
    return {
        "id": t.id,
        "slug": t.slug,
        "name": t.name,
        "industry": t.industry,
        "status": t.status,
        "plan": t.plan,
        "monthly_minutes": t.monthly_minutes,
        "contact_email": t.contact_email,
        "created_at": iso(t.created_at),
    }


# ---------- numbers for the overview pages ----------


def month_start(now: datetime) -> datetime:
    return now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)


async def minutes_used(session: AsyncSession, tenant_id: int | None, since: datetime) -> int:
    stmt = select(func.coalesce(func.sum(Call.duration_seconds), 0)).where(Call.started_at >= since)
    if tenant_id is not None:
        stmt = stmt.where(Call.tenant_id == tenant_id)
    seconds = int(await session.scalar(stmt) or 0)
    return (seconds + 59) // 60


def daily_series(
    stamps: list[tuple[datetime, str | None]], days: int, offset_minutes: int
) -> list[dict[str, Any]]:
    """Calls per local day, split by outcome, for the last `days` days (oldest first)."""
    shift = timedelta(minutes=offset_minutes)
    today = (datetime.now(UTC) + shift).date()
    first = today - timedelta(days=days - 1)
    buckets: dict[date, Counter[str]] = {first + timedelta(days=i): Counter() for i in range(days)}
    for at, outcome in stamps:
        local = ((at if at.tzinfo else at.replace(tzinfo=UTC)) + shift).date()
        if local in buckets:
            buckets[local]["calls"] += 1
            if outcome == "booked":
                buckets[local]["booked"] += 1
    return [
        {"date": d.isoformat(), "calls": c["calls"], "booked": c["booked"]}
        for d, c in sorted(buckets.items())
    ]


async def tenant_overview(
    session: AsyncSession, settings: Settings, tenant: Tenant, days: int
) -> dict[str, Any]:
    now = datetime.now(UTC)
    since = now - timedelta(days=days)
    prev = since - timedelta(days=days)
    t_settings = tenant_settings(settings, tenant)
    offset = schedule_from_settings(t_settings).tz.utcoffset(None)
    offset_minutes = int(offset.total_seconds() // 60) if offset else 0

    rows = (
        await session.execute(
            select(
                Call.started_at, Call.outcome, Call.duration_seconds, Call.avg_response_ms
            ).where(Call.tenant_id == tenant.id, Call.started_at >= prev)
        )
    ).all()
    cur = [r for r in rows if _aware(r[0]) >= since]
    old = [r for r in rows if _aware(r[0]) < since]

    def kpis(part: list[Any]) -> dict[str, Any]:
        n = len(part)
        booked = sum(1 for r in part if r[1] == "booked")
        durations = [r[2] for r in part if r[2] is not None]
        responses = [r[3] for r in part if r[3] is not None]
        return {
            "calls": n,
            "booked": booked,
            "booking_rate": round(booked / n, 3) if n else 0,
            "avg_duration_seconds": round(sum(durations) / len(durations)) if durations else 0,
            "avg_response_ms": round(sum(responses) / len(responses)) if responses else None,
            "minutes": (sum(durations) + 59) // 60,
        }

    outcomes = Counter((r[1] or "unknown") for r in cur)
    upcoming = (
        await session.scalars(
            select(Appointment)
            .where(
                Appointment.tenant_id == tenant.id,
                Appointment.status == "booked",
                Appointment.slot_start >= now,
            )
            .order_by(Appointment.slot_start)
            .limit(8)
        )
    ).all()
    recent = (
        await session.scalars(
            select(Call)
            .where(Call.tenant_id == tenant.id)
            .order_by(Call.started_at.desc())
            .limit(8)
        )
    ).all()
    funnel = dict(
        (
            await session.execute(
                select(Lead.status, func.count())
                .where(Lead.tenant_id == tenant.id)
                .group_by(Lead.status)
            )
        ).all()
    )
    upcoming_total = await session.scalar(
        select(func.count()).where(
            Appointment.tenant_id == tenant.id,
            Appointment.status == "booked",
            Appointment.slot_start >= now,
        )
    )
    return {
        "days": days,
        "kpis": kpis(cur),
        "previous": kpis(old),
        "series": daily_series([(r[0], r[1]) for r in cur], days, offset_minutes),
        "outcomes": dict(outcomes),
        "upcoming_total": int(upcoming_total or 0),
        "upcoming": [appointment_row(a) for a in upcoming],
        "recent_calls": [call_row(c) for c in recent],
        "lead_funnel": {k: int(v) for k, v in funnel.items()},
        "minutes_this_month": await minutes_used(session, tenant.id, month_start(now)),
        "monthly_minutes": tenant.monthly_minutes,
    }


def _aware(dt: datetime) -> datetime:
    return dt if dt.tzinfo else dt.replace(tzinfo=UTC)


async def numbers_of(session: AsyncSession, tenant_id: int) -> list[dict[str, Any]]:
    rows = (
        await session.scalars(
            select(TenantNumber)
            .where(TenantNumber.tenant_id == tenant_id)
            .order_by(TenantNumber.id)
        )
    ).all()
    return [{"id": n.id, "number": n.number, "label": n.label} for n in rows]


def call_search(stmt: Select[Any], q: str) -> Select[Any]:
    if not q.strip():
        return stmt
    pattern = like(q)
    return stmt.where(or_(Call.from_number.like(pattern), Call.to_number.like(pattern)))
