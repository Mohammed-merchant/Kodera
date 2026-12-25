"""Data retention and erasure (HIPAA: keep patient data only as long as needed; delete on
request).

Each client's owner sets, in Settings:
  recording_retention_days   call recordings are deleted this many days after the call
  transcript_retention_days  call details are deleted: transcript, AI summary, extracted
                             details, tags, the caller's and our number, the call's event and
                             tool logs, and webhook deliveries of that age
None keeps them until someone deletes them. The call row itself stays (date, length, cost),
so usage and billing still add up. Appointments and patients are records the clinic keeps;
they are deleted only with erase_patient.

    await purge_expired(factory, settings)               # the worker, every night
    await erase_patient(factory, settings, tenant_id, phone)   # "Delete this patient's data"

Systems outside this server (the hospital's HMS, a Google Sheet, Twilio's own call logs) keep
their copies; the dashboard says so.
"""

import asyncio
import re
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import Select, delete, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import Settings
from app.core.logging import get_logger
from app.db.models import (
    Appointment,
    Call,
    CallEvent,
    Contact,
    Tenant,
    ToolInvocation,
    TranscriptTurn,
    WebhookDelivery,
)
from app.db.rls import rls_tenant
from app.services import audit, storage

log = get_logger(__name__)
Factory = async_sessionmaker[AsyncSession]
CHOICES = (30, 90, 180, 365, 730, 2555)  # the dashboard's options (2555 = 7 years)


@dataclass
class Purged:
    recordings: int = 0
    call_details: int = 0
    appointments: int = 0
    contacts: int = 0


def _digits(phone: str) -> str:
    d = re.sub(r"\D", "", phone or "")
    return d[-10:] if len(d) >= 10 else ""


async def _delete_recordings(
    session: AsyncSession, settings: Settings, calls: "Select[int, str | None]"
) -> int:
    rows = (await session.execute(calls)).all()
    for _, key in rows:
        if key:
            await asyncio.to_thread(storage.delete, settings, key)
    ids = [r[0] for r in rows]
    if ids:
        await session.execute(
            update(Call)
            .where(Call.id.in_(ids))
            .values(recording_key=None, recording_duration_ms=None)
        )
    return len(ids)


async def _delete_details(session: AsyncSession, tenant_id: int, call_ids: list[int]) -> int:
    if not call_ids:
        return 0
    for model in (TranscriptTurn, CallEvent, ToolInvocation):
        await session.execute(
            delete(model).where(model.tenant_id == tenant_id, model.call_id.in_(call_ids))
        )
    await session.execute(
        update(Call)
        .where(Call.tenant_id == tenant_id, Call.id.in_(call_ids))
        .values(summary=None, extracted={}, tags=[], from_number=None, to_number=None)
    )
    return len(call_ids)


async def purge_tenant(
    factory: Factory, settings: Settings, t: Tenant, now: datetime | None = None
) -> Purged:
    now = now or datetime.now(UTC)
    out = Purged()
    async with factory() as session, session.begin():
        if t.recording_retention_days:
            cutoff = now - timedelta(days=t.recording_retention_days)
            out.recordings = await _delete_recordings(
                session,
                settings,
                select(Call.id, Call.recording_key).where(
                    Call.tenant_id == t.id,
                    Call.started_at < cutoff,
                    Call.recording_key.is_not(None),
                ),
            )
        if t.transcript_retention_days:
            cutoff = now - timedelta(days=t.transcript_retention_days)
            old = select(Call.id).where(Call.tenant_id == t.id, Call.started_at < cutoff)
            # Calls with something left to delete (a second night finds nothing).
            ids = list(
                (
                    await session.scalars(
                        old.where(
                            or_(
                                Call.summary.is_not(None),
                                Call.from_number.is_not(None),
                                Call.to_number.is_not(None),
                                Call.id.in_(select(TranscriptTurn.call_id)),
                            )
                        )
                    )
                ).all()
            )
            out.call_details = await _delete_details(session, t.id, ids)
            await session.execute(
                delete(WebhookDelivery).where(
                    WebhookDelivery.tenant_id == t.id, WebhookDelivery.created_at < cutoff
                )
            )
    return out


async def purge_expired(factory: Factory, settings: Settings) -> dict[int, Purged]:
    """Every client with a retention period: delete what is older. Logged per client."""
    token = rls_tenant.set(None)
    done: dict[int, Purged] = {}
    try:
        async with factory() as session:
            tenants = (
                await session.scalars(
                    select(Tenant).where(
                        or_(
                            Tenant.recording_retention_days.is_not(None),
                            Tenant.transcript_retention_days.is_not(None),
                        )
                    )
                )
            ).all()
        for t in tenants:
            out = await purge_tenant(factory, settings, t)
            if out.recordings or out.call_details:
                done[t.id] = out
                await audit.record(
                    factory,
                    user_id=None,
                    email="",
                    action="retention.purged",
                    tenant_id=t.id,
                    data={"recordings": out.recordings, "call_details": out.call_details},
                )
                log.info("retention_purged", tenant_id=t.id, **out.__dict__)
    finally:
        rls_tenant.reset(token)
    return done


async def erase_patient(factory: Factory, settings: Settings, tenant_id: int, phone: str) -> Purged:
    """Everything this client holds about one phone number: their calls' recordings and
    details, appointments and patient records. The call rows stay without the number."""
    digits = _digits(phone)
    if not digits:
        raise ValueError("no usable phone number")
    out = Purged()
    async with factory() as session, session.begin():
        theirs = or_(Call.from_number.like(f"%{digits}"), Call.to_number.like(f"%{digits}"))
        ids = list(
            (
                await session.scalars(select(Call.id).where(Call.tenant_id == tenant_id, theirs))
            ).all()
        )
        out.recordings = await _delete_recordings(
            session,
            settings,
            select(Call.id, Call.recording_key).where(
                Call.tenant_id == tenant_id, Call.id.in_(ids), Call.recording_key.is_not(None)
            ),
        )
        out.call_details = await _delete_details(session, tenant_id, ids)
        out.appointments = (
            await session.execute(
                delete(Appointment).where(
                    Appointment.tenant_id == tenant_id, Appointment.phone.like(f"%{digits}")
                )
            )
        ).rowcount or 0  # type: ignore[attr-defined]
        out.contacts = (
            await session.execute(
                delete(Contact).where(
                    Contact.tenant_id == tenant_id, Contact.phone.like(f"%{digits}")
                )
            )
        ).rowcount or 0  # type: ignore[attr-defined]
    return out
