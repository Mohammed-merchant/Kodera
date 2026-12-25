"""Data retention and erasure: old recordings and call details go after the client's chosen
period (the call row stays for billing); "delete this patient's data" removes everything about
one phone number; only owners may do either, and both are logged without the person."""

from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx
import pytest
from pydantic import SecretStr
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import Settings
from app.db.models import (
    Appointment,
    AuditLog,
    Call,
    CallEvent,
    Contact,
    Tenant,
    TranscriptTurn,
)
from app.services import retention, storage
from tests.api_fixtures import login, send

Factory = async_sessionmaker[AsyncSession]
NOW = datetime.now(UTC)


def _settings(tmp: Path) -> Settings:
    return Settings(_env_file=None, auth_secret=SecretStr("t" * 48), storage_dir=str(tmp))  # type: ignore[arg-type]


async def _calls(factory: Factory, s: Settings) -> tuple[int, int]:
    """One call 100 days old and one from yesterday, both recorded, with transcripts."""
    ids = []
    async with factory() as db, db.begin():
        db.add(Tenant(id=1, slug="c", name="Clinic", industry="clinic", status="active"))
        await db.flush()
        for days, sid in ((100, "old"), (1, "new")):
            key = f"t1/recordings/{sid}.wav"
            storage.put(s, key, b"RIFF audio")
            c = Call(
                tenant_id=1, provider_call_id=sid, from_number="+919876543210",
                to_number="+13253996343", started_at=NOW - timedelta(days=days),
                summary="Wants to see Dr Mehta about chest pain", extracted={"name": "Ravi"},
                tags=["booked"], recording_key=key, recording_duration_ms=1000,
                duration_seconds=60,
            )  # fmt: skip
            db.add(c)
            await db.flush()
            db.add(TranscriptTurn(tenant_id=1, call_id=c.id, role="caller", text="I am Ravi"))
            db.add(CallEvent(tenant_id=1, call_id=c.id, type="tool", data={"tool": "book"}))
            ids.append(c.id)
    return ids[0], ids[1]


async def test_old_data_is_deleted_after_the_period(
    session_factory: Factory, tmp_path: Path
) -> None:
    s = _settings(tmp_path)
    old, new = await _calls(session_factory, s)
    async with session_factory() as db, db.begin():
        t = await db.get(Tenant, 1)
        assert t is not None
        t.recording_retention_days, t.transcript_retention_days = 30, 90
    done = await retention.purge_expired(session_factory, s)
    assert done[1].recordings == 1 and done[1].call_details == 1
    async with session_factory() as db:
        o, n = await db.get(Call, old), await db.get(Call, new)
        turns = (await db.scalars(select(TranscriptTurn.call_id))).all()
        events = (await db.scalars(select(CallEvent.call_id))).all()
        logged = (
            await db.scalars(select(AuditLog).where(AuditLog.action == "retention.purged"))
        ).all()
    assert o is not None and n is not None
    # Old call: no recording, no details, but still counted (date, length) for billing.
    assert o.recording_key is None and not storage.exists(s, "t1/recordings/old.wav")
    assert o.summary is None and o.from_number is None and o.extracted == {} and o.tags == []
    assert o.duration_seconds == 60
    assert list(turns) == [new] and list(events) == [new]
    # Yesterday's call is untouched.
    assert n.recording_key and storage.exists(s, "t1/recordings/new.wav") and n.summary
    assert len(logged) == 1 and logged[0].data == {"recordings": 1, "call_details": 1}
    # The next night finds nothing more to do.
    assert await retention.purge_expired(session_factory, s) == {}


async def test_keep_forever_deletes_nothing(session_factory: Factory, tmp_path: Path) -> None:
    s = _settings(tmp_path)
    await _calls(session_factory, s)
    assert await retention.purge_expired(session_factory, s) == {}
    assert storage.exists(s, "t1/recordings/old.wav")


async def test_erase_one_patient(session_factory: Factory, tmp_path: Path) -> None:
    s = _settings(tmp_path)
    old, new = await _calls(session_factory, s)
    async with session_factory() as db, db.begin():
        db.add(Contact(tenant_id=1, name="Ravi", phone="9876543210"))
        db.add(Contact(tenant_id=1, name="Other", phone="9123456789"))
        db.add(Appointment(tenant_id=1, patient_name="Ravi", phone="9876543210",
                           slot_start=NOW + timedelta(days=2)))  # fmt: skip
    out = await retention.erase_patient(session_factory, s, 1, "+91 98765 43210")
    assert (out.recordings, out.call_details, out.appointments, out.contacts) == (2, 2, 1, 1)
    async with session_factory() as db:
        names = (await db.scalars(select(Contact.name))).all()
        assert list(names) == ["Other"]
        assert (await db.scalars(select(Appointment))).all() == []
        assert (await db.scalars(select(TranscriptTurn))).all() == []
        for cid in (old, new):
            c = await db.get(Call, cid)
            assert c is not None and c.from_number is None and c.summary is None
    with pytest.raises(ValueError):
        await retention.erase_patient(session_factory, s, 1, "12")


async def test_api_owner_only_and_logged(web: httpx.AsyncClient, data: Factory) -> None:
    async with data() as db:
        contact = await db.scalar(select(Contact.id).where(Contact.tenant_id == 1))
        other = await db.scalar(select(Contact.id).where(Contact.tenant_id == 2))
    url = f"/api/v1/tenant/contacts/{contact}/erase"
    for who in ("manager@a.dev", "viewer@a.dev"):
        await login(web, who)
        assert (await send(web, "POST", url)).status_code == 403
        r = await send(
            web, "PATCH", "/api/v1/tenant/profile", json={"recording_retention_days": 30}
        )
        assert r.status_code == 403
    await login(web, "owner@a.dev")
    assert (await send(web, "POST", f"/api/v1/tenant/contacts/{other}/erase")).status_code == 404
    r = await send(web, "POST", url)
    assert r.status_code == 200 and r.json()["contacts"] == 1
    assert (await web.get(f"/api/v1/tenant/contacts/{contact}")).status_code == 404
    async with data() as db:
        row = await db.scalar(select(AuditLog).where(AuditLog.action == "phi.patient_erased"))
    assert row is not None and row.target == f"contact:{contact}" and "contacts" in row.data
    # Retention settings: 0 = keep until deleted by hand.
    keep = {"recording_retention_days": 90, "transcript_retention_days": 365}
    r = await send(web, "PATCH", "/api/v1/tenant/profile", json=keep)
    assert r.json()["recording_retention_days"] == 90
    r = await send(web, "PATCH", "/api/v1/tenant/profile", json={"recording_retention_days": 0})
    assert r.json()["recording_retention_days"] == 0
    async with data() as db:
        t = await db.get(Tenant, 1)
    assert t is not None and t.recording_retention_days is None
    assert t.transcript_retention_days == 365
