"""Outbound campaigns: numbers come out of Excel / CSV / text, the queue never starts more calls
than the limits allow and only inside the calling window, results retry or finish, the
do-not-call list is respected, and only the right roles can change anything."""

import io
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from typing import Any
from urllib.parse import parse_qs, urlparse

import httpx
import pytest
from openpyxl import Workbook  # type: ignore[import-untyped]
from pydantic import SecretStr
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import Settings
from app.db.models import Campaign, CampaignContact, DoNotCall
from app.services import campaigns, twilio_account
from tests.api_fixtures import login, send

Factory = async_sessionmaker[AsyncSession]
# A Monday, 11:00 in India (05:30 UTC): inside a 10:00-19:00 Mon-Sat window.
MONDAY_11 = datetime(2030, 1, 7, 5, 30, tzinfo=UTC)


def test_numbers_from_csv_excel_and_text() -> None:
    csv_file = (
        b"Name,Mobile Number,City\nRavi Shah,98765 43210,Pune\n"
        b"Asha,+91-98765-43211,Goa\nDup,9876543210,X\nBad,12345,Y\n"
    )
    rows = campaigns.parse_numbers("list.csv", csv_file)
    assert [(r.phone, r.name, r.valid, r.reason) for r in rows] == [
        ("+919876543210", "Ravi Shah", True, ""),
        ("+919876543211", "Asha", True, ""),
        ("+919876543210", "Dup", False, "duplicate"),
        ("", "Bad", False, "invalid"),
    ]
    book = Workbook()
    sheet = book.active
    sheet.append(["Customer", "Phone"])
    sheet.append(["Kapoor", 9123456789])  # an Excel number cell
    sheet.append(["Lee", "+1 (325) 399-6343"])
    buf = io.BytesIO()
    book.save(buf)
    rows = campaigns.parse_numbers("list.xlsx", buf.getvalue())
    assert [(r.phone, r.name) for r in rows] == [
        ("+919123456789", "Kapoor"),
        ("+13253996343", "Lee"),
    ]
    rows = campaigns.parse_numbers("paste.txt", b"9876500001\n9876500002\nnot a number\n")
    assert [r.phone for r in rows if r.valid] == ["+919876500001", "+919876500002"]
    with pytest.raises(campaigns.CampaignError):
        campaigns.parse_numbers("old.xls", b"x")
    with pytest.raises(campaigns.CampaignError):
        campaigns.parse_numbers("empty.csv", b"\n\n")


def test_calling_window() -> None:
    c = Campaign(call_days=[0, 1, 2, 3, 4, 5], window_start="10:00", window_end="19:00")
    assert campaigns.in_window(c, "Asia/Kolkata", MONDAY_11)
    assert not campaigns.in_window(c, "Asia/Kolkata", MONDAY_11 - timedelta(hours=2))  # 09:00
    assert not campaigns.in_window(c, "Asia/Kolkata", MONDAY_11 + timedelta(hours=8))  # 19:00
    assert not campaigns.in_window(c, "Asia/Kolkata", MONDAY_11 + timedelta(days=6))  # Sunday


NEW = {
    "name": "January reminders",
    "opening": "Hello {name}, this is Asha from Alpha Clinic.",
    "instructions": "Remind them about the free check-up camp on Saturday.",
    "start_at": "2030-01-07T10:00:00",
    "max_concurrent": 1,
    "numbers": [{"phone": "9876543210", "name": "Ravi Shah"}, {"phone": "+919876543211"},
                {"phone": "9876543212", "name": "Blocked"}],
}  # fmt: skip


async def test_api_roles_and_flow(web: httpx.AsyncClient, data: Factory) -> None:
    await login(web, "viewer@a.dev")
    assert (await send(web, "POST", "/api/v1/tenant/campaigns", json=NEW)).status_code == 403
    r = await send(
        web, "POST", "/api/v1/tenant/campaigns/parse?filename=a.csv", content=b"phone\n9876543210\n"
    )
    assert r.status_code == 403
    await login(web, "manager@a.dev")  # managers may run campaigns
    r = await send(web, "POST", "/api/v1/tenant/campaigns/parse?filename=a.csv",
                   content=b"phone,name\n9876543210,Ravi\n12,Bad\n9876543210,Again\n")  # fmt: skip
    body = r.json()
    assert r.status_code == 200 and (body["valid"], body["invalid"], body["duplicates"]) == (
        1,
        1,
        1,
    )
    r = await send(
        web, "POST", "/api/v1/tenant/do-not-call", json={"phone": "98765 43212", "reason": "asked"}
    )
    assert r.status_code == 201 and r.json()["phone"] == "+919876543212"
    r = await send(web, "POST", "/api/v1/tenant/campaigns", json=NEW)
    assert r.status_code == 201, r.text
    c = r.json()
    assert c["status"] == "scheduled" and c["stats"] == {"pending": 2, "skipped": 1, "total": 3}
    assert c["start_at"].startswith("2030-01-07T04:30")  # 10:00 in India
    contacts = (await web.get(f"/api/v1/tenant/campaigns/{c['id']}/contacts")).json()["items"]
    assert {x["phone"]: x["status"] for x in contacts}["+919876543212"] == "skipped"
    bad = {**NEW, "window_start": "19:00", "window_end": "10:00"}
    assert (await send(web, "POST", "/api/v1/tenant/campaigns", json=bad)).status_code == 422
    over = {**NEW, "max_concurrent": 9}  # Alpha's plan (starter) allows 2
    assert (await send(web, "POST", "/api/v1/tenant/campaigns", json=over)).json()["error"][
        "code"
    ] == "over_plan"
    url = f"/api/v1/tenant/campaigns/{c['id']}"
    assert (await send(web, "POST", f"{url}/resume")).status_code == 409
    assert (await send(web, "POST", f"{url}/pause")).json()["status"] == "paused"
    assert (await send(web, "POST", f"{url}/resume")).json()["status"] == "running"
    assert (await send(web, "POST", f"{url}/cancel")).json()["status"] == "cancelled"
    await login(web, "viewer@a.dev")  # viewers watch
    assert len((await web.get("/api/v1/tenant/campaigns")).json()) == 1
    await login(web, "owner@b.dev")  # another client sees nothing
    assert (await web.get(url)).status_code == 404
    assert (await web.get("/api/v1/tenant/campaigns")).json() == []


class FakeRedis:
    """Live calls on the server, as the call recorder keeps them."""

    def __init__(self, live: int = 0) -> None:
        self.live = live

    async def scan_iter(self, match: str, count: int) -> Any:
        for i in range(self.live):
            yield f"callrec:CA{i}:meta"

    async def hget(self, key: str, field: str) -> str:
        return "live"


@pytest.fixture
def twilio() -> Iterator[list[dict[str, list[str]]]]:
    placed: list[dict[str, list[str]]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        placed.append(parse_qs(request.content.decode()))
        return httpx.Response(201, json={"sid": f"CA{len(placed):032d}"})

    twilio_account.transport = httpx.MockTransport(handler)
    yield placed
    twilio_account.transport = None


def _settings(**kw: object) -> Settings:
    base: dict[str, object] = {
        "auth_secret": SecretStr("t" * 48),
        "call_provider": "twilio",
        "twilio_account_sid": "AC" + "e" * 32,
        "twilio_auth_token": SecretStr("tok-12345678"),
        "twilio_phone_number": "+13253996343",
        "public_base_url": "https://x.example",
        "call_capacity": 2,
        "outbound_max_concurrent": 1,
    }
    return Settings(_env_file=None, **{**base, **kw})  # type: ignore[arg-type]


async def _campaign(factory: Factory, numbers: int = 3, **kw: Any) -> int:
    c = await campaigns.create(
        factory, 1,
        {"name": "Test", "opening": "Hello {name}, Alpha Clinic here.",
         "instructions": "Invite them.",
         "start_at": MONDAY_11 - timedelta(minutes=5), "max_concurrent": 2, "max_attempts": 2,
         "retry_minutes": 30, **kw},
        [{"phone": f"98765000{i:02d}", "name": f"Person {i}"} for i in range(numbers)], None,
    )  # fmt: skip
    return c.id


async def _statuses(factory: Factory, cid: int) -> dict[str, str]:
    async with factory() as s:
        rows = (
            await s.scalars(select(CampaignContact).where(CampaignContact.campaign_id == cid))
        ).all()
    return {r.phone[-2:]: r.status for r in rows}


async def test_queue_respects_limits_window_and_retries(
    data: Factory, twilio: list[dict[str, list[str]]]
) -> None:
    cid = await _campaign(data)
    s = _settings()
    # Outside the window (Sunday): nothing, even though the campaign started.
    assert await campaigns.dispatch(data, s, FakeRedis(), MONDAY_11 + timedelta(days=6)) == 0
    # Server full (2 live calls, capacity 2): nothing.
    assert await campaigns.dispatch(data, s, FakeRedis(live=2), MONDAY_11) == 0
    # Room: one call at a time (OUTBOUND_MAX_CONCURRENT=1), even though the campaign allows 2.
    assert await campaigns.dispatch(data, s, FakeRedis(), MONDAY_11) == 1
    assert await campaigns.dispatch(data, s, FakeRedis(), MONDAY_11) == 0  # still on that call
    url = urlparse(twilio[0]["Url"][0])
    assert parse_qs(url.query)["campaign_contact"] and twilio[0]["To"] == ["+919876500000"]
    assert twilio[0]["From"] == ["+13253996343"]
    first = twilio[0]
    sid = "CA" + "1".zfill(32)
    # The callback: busy -> back in the queue for later; not before retry_minutes.
    await campaigns.on_call_status(data, sid, "busy", None)
    assert (await _statuses(data, cid))["00"] == "pending"
    assert await campaigns.dispatch(data, s, FakeRedis(), MONDAY_11) == 1  # the next number
    assert twilio[1]["To"] == ["+919876500001"] and first is twilio[0]
    await campaigns.on_call_status(data, "CA" + "2".zfill(32), "completed", 42)
    st = await _statuses(data, cid)
    assert st["01"] == "completed"
    # Everyone else, then the retry of the busy one 30 minutes later; its second busy is final.
    later = MONDAY_11 + timedelta(minutes=31)
    for n in range(3, 6):
        if await campaigns.dispatch(data, s, FakeRedis(), later) == 0:
            break
        await campaigns.on_call_status(data, "CA" + str(n).zfill(32), "busy", None)
    st = await _statuses(data, cid)
    assert st["00"] == "busy" and st["02"] in ("busy", "pending")
    # A lost callback: the number counts as failed after 20 minutes.
    async with data() as db, db.begin():
        await db.execute(update(CampaignContact).where(CampaignContact.campaign_id == cid,
                         CampaignContact.status == "pending").values(status="calling",
                         last_called_at=later - timedelta(minutes=25)))  # fmt: skip
    await campaigns.dispatch(data, s, FakeRedis(), later)
    async with data() as db:
        c = await db.get(Campaign, cid)
    assert c is not None and c.status == "completed" and c.finished_at is not None


async def test_paused_cancelled_and_not_twilio(data: Factory, twilio: list[Any]) -> None:
    cid = await _campaign(data, numbers=2)
    async with data() as db, db.begin():
        await db.execute(update(Campaign).where(Campaign.id == cid).values(status="paused"))
    assert await campaigns.dispatch(data, _settings(), FakeRedis(), MONDAY_11) == 0
    async with data() as db, db.begin():
        await db.execute(update(Campaign).where(Campaign.id == cid).values(status="running"))
    assert (
        await campaigns.dispatch(data, _settings(call_provider="exotel"), FakeRedis(), MONDAY_11)
        == 0
    )
    assert twilio == []


async def test_the_call_and_opting_out(data: Factory, twilio: list[Any]) -> None:
    cid = await _campaign(data, numbers=1)
    await campaigns.dispatch(data, _settings(), FakeRedis(), MONDAY_11)
    async with data() as db:
        contact = await db.scalar(select(CampaignContact).where(CampaignContact.campaign_id == cid))
    assert contact is not None
    assert await campaigns.call_for(data, contact.id, "CA" + "9" * 32) is None  # not its call
    call = await campaigns.call_for(data, contact.id, contact.last_call_sid or "")
    assert call is not None and call.opening == "Hello Person, Alpha Clinic here."
    assert "Invite them." in call.rule and "OUTBOUND" in call.rule
    second = await _campaign(data, numbers=1, name="Again")
    opt_out = campaigns.make_opt_out(data, 1, contact.phone)
    assert await opt_out()
    async with data() as db:
        assert await db.scalar(select(DoNotCall.id).where(DoNotCall.phone == contact.phone))
    assert (await _statuses(data, second))["00"] == "skipped"
