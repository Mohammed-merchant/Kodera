"""Reminder calls: the worker rings each patient once, before their appointment, from the
client's Twilio number; the call opens with the reminder."""

from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from urllib.parse import parse_qs, urlparse

import httpx
import pytest
from pydantic import SecretStr
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.api.routes.webhooks import build_voice_twiml
from app.core.config import Settings
from app.db.models import Appointment, PhoneNumber, Tenant
from app.services import reminders, twilio_account

Factory = async_sessionmaker[AsyncSession]
NOW = datetime(2030, 1, 7, 9, 0, tzinfo=UTC)
SID = "AC" + "d" * 32


def _settings(**kw: object) -> Settings:
    base: dict[str, object] = {
        "auth_secret": SecretStr("t" * 48),
        "call_provider": "twilio",
        "twilio_account_sid": SID,
        "twilio_auth_token": SecretStr("tok-123456789"),
        "public_base_url": "https://agent.example",
    }
    return Settings(_env_file=None, **{**base, **kw})  # type: ignore[arg-type]


@pytest.fixture
def twilio() -> Iterator[list[dict[str, list[str]]]]:
    calls: list[dict[str, list[str]]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(parse_qs(request.content.decode()))
        return httpx.Response(201, json={"sid": f"CA{len(calls):032d}"})

    twilio_account.transport = httpx.MockTransport(handler)
    yield calls
    twilio_account.transport = None


async def _setup(factory: Factory, *, on: bool = True, minutes: int | None = None) -> None:
    cfg: dict[str, object] = {"reminder_calls": on}
    if minutes:
        cfg["reminder_minutes"] = minutes
    async with factory() as s, s.begin():
        s.add(Tenant(id=1, slug="ak-medical", name="Ak Medical Hospital", industry="clinic",
                     status="active", agent_config=cfg))  # fmt: skip
        s.add(PhoneNumber(number="+13253996343", provider="twilio", tenant_id=1, status="assigned"))
        old = NOW - timedelta(days=2)
        for i, (mins, created) in enumerate(
            # due; due but booked 5 min ago; too late (5 min); too early (3 h); cancelled
            ((50, old), (45, NOW - timedelta(minutes=5)), (5, old), (180, old), (40, old)),
            1,
        ):
            s.add(Appointment(
                id=i, tenant_id=1, patient_name=f"Ravi {i}", phone=f"98765432{i:02d}",
                doctor="Dr Mehta", slot_start=NOW + timedelta(minutes=mins), created_at=created,
                status="cancelled" if i == 5 else "booked",
            ))  # fmt: skip


async def _status(factory: Factory) -> dict[int, str | None]:
    async with factory() as s:
        return {a.id: a.reminder_status for a in (await s.scalars(select(Appointment))).all()}


async def test_rings_due_patients_once(
    session_factory: Factory, twilio: list[dict[str, list[str]]]
) -> None:
    await _setup(session_factory)
    assert await reminders.run(session_factory, _settings(), NOW) == 1
    assert len(twilio) == 1
    call = twilio[0]
    assert call["To"] == ["+919876543201"] and call["From"] == ["+13253996343"]
    url = urlparse(call["Url"][0])
    assert url.path == "/webhooks/twilio/voice"
    assert parse_qs(url.query) == {"reminder": ["1"], "tenant": ["ak-medical"]}
    st = await _status(session_factory)
    assert st == {1: "called", 2: "skipped", 3: None, 4: None, 5: None}
    # The next minute: nobody is rung again.
    assert await reminders.run(session_factory, _settings(), NOW + timedelta(minutes=1)) == 0
    assert len(twilio) == 1
    # 3 hours ahead comes due later.
    assert await reminders.run(session_factory, _settings(), NOW + timedelta(minutes=125)) == 1
    async with session_factory() as s:
        a = await s.get(Appointment, 1)
    assert a is not None and a.reminder_call_sid == "CA" + "1".zfill(32)


async def test_off_or_not_twilio_rings_nobody(
    session_factory: Factory, twilio: list[dict[str, list[str]]]
) -> None:
    await _setup(session_factory, on=False)
    assert await reminders.run(session_factory, _settings(), NOW) == 0
    async with session_factory() as s, s.begin():
        t = await s.get(Tenant, 1)
        assert t is not None
        t.agent_config = {"reminder_calls": True}
    assert await reminders.run(session_factory, _settings(call_provider="exotel"), NOW) == 0
    assert twilio == []


async def test_reminder_minutes(
    session_factory: Factory, twilio: list[dict[str, list[str]]]
) -> None:
    await _setup(session_factory, minutes=240)  # 4 hours: the 3-hour one is due too
    assert await reminders.run(session_factory, _settings(), NOW) == 2


async def test_failed_call_is_marked(session_factory: Factory) -> None:
    await _setup(session_factory)
    twilio_account.transport = httpx.MockTransport(lambda r: httpx.Response(400))
    try:
        assert await reminders.run(session_factory, _settings(), NOW) == 0
    finally:
        twilio_account.transport = None
    assert (await _status(session_factory))[1] == "failed"


async def test_call_opens_with_the_reminder(
    session_factory: Factory, twilio: list[dict[str, list[str]]]
) -> None:
    await _setup(session_factory)
    await reminders.run(session_factory, _settings(), NOW)
    sid = "CA" + "1".zfill(32)
    assert await reminders.reminder_for(session_factory, 1, "CA" + "9" * 32) is None  # not its call
    r = await reminders.reminder_for(session_factory, 1, sid)
    assert r is not None and r.patient_name == "Ravi 1"
    s = _settings(clinic_name="Ak Medical Hospital", agent_name="Asha", clinic_timezone_name="UTC")
    text = reminders.greeting(r, s)
    assert text.startswith("Hello Ravi, this is Asha from Ak Medical Hospital")
    assert "Dr Mehta" in text and "Will you be able to come?" in text
    assert "cancel_appointment" in reminders.rule(r, s)


def test_webhook_passes_the_reminder_to_the_agent() -> None:
    twiml = build_voice_twiml(
        "CA" + "1" * 32, _settings(twilio_stream_enabled=True), "+919876543201", "+13253996343",
        {"reminder": "1", "tenant": "ak-medical"},
    )  # fmt: skip
    assert '<Parameter name="reminder" value="1"' in twiml
    assert '<Parameter name="tenant" value="ak-medical"' in twiml
