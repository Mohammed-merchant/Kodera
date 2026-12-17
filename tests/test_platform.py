"""Multi-client platform: accounts, roles, client isolation, agent config, leads."""

from collections.abc import AsyncIterator, Iterator
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
import pytest
import pytest_asyncio
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.business import agent_config, tenants
from app.business import appointments as appts
from app.cli import create_platform_user
from app.core import dashboard_auth
from app.core.auth import hash_password, password_problem, verify_password
from app.core.config import Settings, get_settings
from app.db.models import Appointment, Call, Lead, Tenant, User
from app.main import app

PW = "Strong-pass-123"


class FakeRedis:
    async def ping(self) -> bool:
        return True

    async def scan_iter(self, **_: Any) -> AsyncIterator[str]:
        for key in ["callrec:CA123456789:meta"]:
            yield key

    async def hgetall(self, key: str) -> dict[str, str]:
        return {"state": "live", "tenant_id": "2", "caller": "09876543210", "started_at": "x"}


@pytest.fixture(autouse=True)
def clean() -> Iterator[None]:
    dashboard_auth.limiter._failures.clear()
    tenants.forget()
    yield
    app.dependency_overrides.clear()
    tenants.forget()


@pytest_asyncio.fixture
async def factory(
    session_factory: async_sessionmaker[AsyncSession],
) -> async_sessionmaker[AsyncSession]:
    async with session_factory() as s, s.begin():
        s.add(Tenant(id=1, slug="default", name="City Care Clinic", agent_config={}))
        s.add(Tenant(id=2, slug="glow", name="Glow Salon", industry="salon", agent_config={}))
        s.add(User(email="anna@glow.com", name="Anna", role="admin", scope="tenant",
                   tenant_id=2, password_hash=hash_password(PW)))  # fmt: skip
        s.add(User(email="vik@glow.com", name="Vik", role="viewer", scope="tenant",
                   tenant_id=2, password_hash=hash_password(PW)))  # fmt: skip
        s.add(User(email="doc@city.com", name="Doc", role="admin", scope="tenant",
                   tenant_id=1, password_hash=hash_password(PW)))  # fmt: skip
    await create_platform_user(session_factory, "dev@kodera.ai", PW, name="Dev", role="owner")
    return session_factory


@pytest_asyncio.fixture
async def web(factory: async_sessionmaker[AsyncSession]) -> AsyncIterator[httpx.AsyncClient]:
    app.dependency_overrides[get_settings] = lambda: Settings(_env_file=None)
    app.state.session_factory = factory
    app.state.redis = FakeRedis()
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as c:
        yield c


async def login(web: httpx.AsyncClient, email: str) -> httpx.Response:
    return await web.post("/auth/api/login", json={"email": email, "password": PW})


# ---------- passwords and sign-in ----------


def test_password_hashing() -> None:
    stored = hash_password(PW)
    assert stored.startswith("scrypt$") and PW not in stored
    assert verify_password(PW, stored)
    assert not verify_password("wrong", stored)
    assert password_problem("short") and password_problem("alllowercaseletters")
    assert password_problem(PW) is None


async def test_login_sends_each_user_home(web: httpx.AsyncClient) -> None:
    assert (await login(web, "dev@kodera.ai")).json()["home"] == "/console"
    web.cookies.clear()
    r = await login(web, "anna@glow.com")
    assert r.json()["home"] == "/app"
    assert "httponly" in r.headers["set-cookie"].lower()
    me = (await web.get("/auth/api/me")).json()
    assert me["tenant"]["name"] == "Glow Salon" and me["role"] == "admin"


async def test_wrong_password_and_logout(web: httpx.AsyncClient) -> None:
    r = await web.post("/auth/api/login", json={"email": "anna@glow.com", "password": "nope"})
    assert r.status_code == 401
    await login(web, "anna@glow.com")
    assert (await web.get("/auth/api/me")).status_code == 200
    await web.post("/auth/api/logout")
    assert (await web.get("/auth/api/me")).status_code == 401


async def test_suspended_client_cannot_sign_in(
    web: httpx.AsyncClient, factory: async_sessionmaker[AsyncSession]
) -> None:
    await login(web, "anna@glow.com")
    async with factory() as s, s.begin():
        (await s.get(Tenant, 2)).status = "suspended"  # type: ignore[union-attr]
    assert (await web.get("/app/api/context")).status_code == 403
    web.cookies.clear()
    assert (await login(web, "anna@glow.com")).status_code == 403


# ---------- isolation and roles ----------


async def test_client_sees_only_its_own_data(
    web: httpx.AsyncClient, factory: async_sessionmaker[AsyncSession]
) -> None:
    now = datetime.now(UTC)
    async with factory() as s, s.begin():
        s.add(Call(provider_call_id="c1", tenant_id=1, from_number="111", started_at=now))
        s.add(Call(provider_call_id="c2", tenant_id=2, from_number="222", started_at=now))
    await login(web, "anna@glow.com")
    items = (await web.get("/app/api/calls")).json()["items"]
    assert [c["from"] for c in items] == ["222"]
    async with factory() as s:
        c1 = await s.scalar(select(Call).where(Call.provider_call_id == "c1"))
    assert c1 is not None
    assert (await web.get(f"/app/api/calls/{c1.id}")).status_code == 404
    # A client user ignores X-Tenant: still their own client.
    items = (await web.get("/app/api/calls", headers={"X-Tenant": "1"})).json()["items"]
    assert [c["from"] for c in items] == ["222"]


async def test_client_users_cannot_open_the_console(web: httpx.AsyncClient) -> None:
    await login(web, "anna@glow.com")
    assert (await web.get("/platform/api/overview")).status_code == 403
    assert (await web.get("/platform/api/tenants")).status_code == 403


async def test_viewer_is_read_only(web: httpx.AsyncClient) -> None:
    await login(web, "vik@glow.com")
    assert (await web.get("/app/api/leads")).status_code == 200
    r = await web.post("/app/api/leads", json={"phone": "+911234567890"})
    assert r.status_code == 403
    assert (await web.put("/app/api/profile", json={"address": "x"})).status_code == 403


async def test_developer_opens_any_client(web: httpx.AsyncClient) -> None:
    await login(web, "dev@kodera.ai")
    assert (await web.get("/app/api/context")).status_code == 400  # must choose a client
    ctx = (await web.get("/app/api/context", headers={"X-Tenant": "2"})).json()
    assert ctx["tenant"]["name"] == "Glow Salon" and ctx["user"]["is_developer"]
    assert ctx["can"]["admin"]


# ---------- console ----------


async def test_create_client_with_first_admin(web: httpx.AsyncClient) -> None:
    await login(web, "dev@kodera.ai")
    r = await web.post("/platform/api/tenants", json={
        "name": "Prime Realty", "industry": "real_estate", "admin_email": "ops@prime.com",
        "admin_password": PW,
    })  # fmt: skip
    assert r.status_code == 200, r.text
    tid = r.json()["id"]
    assert r.json()["slug"] == "prime-realty"
    detail = (await web.get(f"/platform/api/tenants/{tid}")).json()
    assert [u["email"] for u in detail["users"]] == ["ops@prime.com"]
    audit = (await web.get(f"/platform/api/audit?tenant_id={tid}")).json()["items"]
    assert audit[0]["action"] == "tenant.created"
    web.cookies.clear()
    assert (await login(web, "ops@prime.com")).json()["home"] == "/app"


async def test_agent_config_rules(web: httpx.AsyncClient) -> None:
    await login(web, "anna@glow.com")
    # Clients may change business facts, not the prompt.
    r = await web.put("/app/api/profile", json={"system_prompt_override": "hi"})
    assert r.status_code == 422
    r = await web.put("/app/api/profile", json={"sessions": ["25:00-26:00"]})
    assert r.status_code == 422
    r = await web.put("/app/api/profile", json={"address": "5 Rose Lane", "open_days": [0, 1]})
    assert r.status_code == 200 and r.json()["values"]["address"] == "5 Rose Lane"
    web.cookies.clear()
    await login(web, "dev@kodera.ai")
    r = await web.put("/platform/api/tenants/2/agent", json={"tone": "formal", "address": ""})
    assert r.status_code == 200
    assert r.json()["values"]["address"] is None  # cleared: back to .env
    p = (await web.post("/platform/api/tenants/2/agent/preview", json={})).json()
    assert "TONE:" in p["prompt"]


async def test_numbers_route_calls(
    web: httpx.AsyncClient, factory: async_sessionmaker[AsyncSession]
) -> None:
    await login(web, "dev@kodera.ai")
    r = await web.post("/platform/api/tenants/2/numbers", json={"number": "+91 80 1234 5678"})
    assert r.status_code == 200
    dup = await web.post("/platform/api/tenants/1/numbers", json={"number": "08012345678"})
    assert dup.status_code == 409
    assert (await tenants.for_call(factory, "08012345678")).slug == "glow"
    assert (await tenants.for_call(factory, "999")).id == 1
    assert (await tenants.for_call(factory, "", hint="glow")).id == 2


async def test_live_calls(web: httpx.AsyncClient) -> None:
    await login(web, "dev@kodera.ai")
    items = (await web.get("/platform/api/live")).json()["items"]
    assert items[0]["tenant"] == "Glow Salon" and items[0]["caller"] == "••••3210"


async def test_owner_only_manages_developers(
    web: httpx.AsyncClient, factory: async_sessionmaker[AsyncSession]
) -> None:
    await create_platform_user(factory, "dev2@kodera.ai", PW, role="developer")
    await login(web, "dev2@kodera.ai")
    r = await web.post("/platform/api/team", json={"email": "x@k.ai", "password": PW})
    assert r.status_code == 403


# ---------- calls and bookings per client ----------


def test_agent_config_applies_over_settings() -> None:
    base = Settings(_env_file=None)
    assert agent_config.apply(base, {}) is base
    s = agent_config.apply(base, {"business_name": "Glow", "open_days": [5], "slot_minutes": 30})
    assert s.clinic_name == "Glow" and s.clinic_open_days == "5" and s.clinic_slot_minutes == 30
    assert agent_config.clean({"slot_minutes": 2, "agent_name": "Ria"}).agent_name == "Ria"


async def test_same_slot_for_two_clients(factory: async_sessionmaker[AsyncSession]) -> None:
    sched = appts.schedule_from_settings(Settings(_env_file=None, clinic_open_days="0,1,2,3,4,5,6"))
    day = sched.now().date() + timedelta(days=2)
    slot = appts.slots_on(sched, day)[0]
    for tid in (1, 2):
        tenants.current_tenant.set(tid)
        out = await appts.book(
            factory, sched, name="A", phone="1", slot=slot, reason="", call_sid=""
        )
        assert out.ok
    tenants.current_tenant.set(2)
    again = await appts.book(factory, sched, name="B", phone="2", slot=slot, reason="", call_sid="")
    assert not again.ok
    async with factory() as s:
        rows = (await s.scalars(select(Appointment.tenant_id))).all()
    assert sorted(rows) == [1, 2]
    tenants.current_tenant.set(1)


async def test_caller_becomes_a_lead(factory: async_sessionmaker[AsyncSession]) -> None:
    await tenants.note_caller(factory, 2, phone="0987", call_id=5)
    await tenants.note_caller(factory, 2, phone="0987", call_id=6, name="Mira", booked=True)
    async with factory() as s:
        lead = await s.scalar(select(Lead).where(Lead.tenant_id == 2))
    assert lead is not None
    assert (lead.call_count, lead.name, lead.status, lead.last_call_id) == (
        2,
        "Mira",
        "converted",
        6,
    )


async def test_pages_have_a_strict_policy(web: httpx.AsyncClient) -> None:
    for path in ("/login", "/console", "/app"):
        r = await web.get(path)
        assert r.status_code == 200 and "script-src 'self'" in r.headers["content-security-policy"]
    assert (await web.get("/ui/ui.js")).status_code == 200
    assert (await web.get("/ui/../main.py")).status_code == 404


async def test_every_dashboard_endpoint_answers(
    web: httpx.AsyncClient, factory: async_sessionmaker[AsyncSession]
) -> None:
    """Every request the two dashboards make, with some data in place."""
    now = datetime.now(UTC)
    async with factory() as s, s.begin():
        s.add(Call(provider_call_id="c9", tenant_id=2, from_number="0987", started_at=now,
                   duration_seconds=95, outcome="booked", avg_response_ms=800))  # fmt: skip
        s.add(Appointment(tenant_id=2, patient_name="Mira", phone="0987",
                          slot_start=now + timedelta(days=1)))  # fmt: skip
    await tenants.note_caller(factory, 2, phone="0987", call_id=1, name="Mira", booked=True)
    await login(web, "anna@glow.com")
    for path in (
        "/app/api/context", "/app/api/overview?days=7", "/app/api/calls?outcome=booked",
        "/app/api/calls?q=098&days=30", "/app/api/appointments?view=upcoming",
        "/app/api/appointments?view=past", "/app/api/appointments?view=all&q=mi",
        "/app/api/leads?status=converted&q=mi", "/app/api/team", "/app/api/profile",
        "/app/api/activity", "/app/api/export/calls.csv", "/app/api/export/leads.csv",
        "/app/api/export/appointments.csv",
    ):  # fmt: skip
        r = await web.get(path)
        assert r.status_code == 200, (path, r.text)
    calls = (await web.get("/app/api/calls")).json()["items"]
    assert (await web.get(f"/app/api/calls/{calls[0]['id']}")).json()["lead"]["name"] == "Mira"
    appt = (await web.get("/app/api/appointments")).json()["items"][0]
    r = await web.patch(f"/app/api/appointments/{appt['id']}", json={"status": "completed"})
    assert r.json()["status"] == "completed"
    lead = (await web.get("/app/api/leads")).json()["items"][0]
    assert (await web.get(f"/app/api/leads/{lead['id']}")).json()["calls"]
    r = await web.post("/app/api/appointments", json={
        "name": "Ravi", "phone": "09110000000", "slot": (now + timedelta(days=3)).strftime("%Y-%m-%dT10:00"),
    })  # fmt: skip
    assert r.status_code == 200, r.text
    r = await web.post("/app/api/team", json={"email": "new@glow.com", "role": "manager",
                                               "password": PW})  # fmt: skip
    assert r.status_code == 200, r.text
    web.cookies.clear()
    await login(web, "dev@kodera.ai")
    for path in (
        "/platform/api/overview?days=30",
        "/platform/api/tenants",
        "/platform/api/tenants/2",
        "/platform/api/team",
        "/platform/api/audit",
        "/platform/api/health",
    ):
        r = await web.get(path)
        assert r.status_code == 200, (path, r.text)
    over = (await web.get("/platform/api/overview")).json()
    assert over["kpis"]["calls"] == 1 and over["kpis"]["booked"] == 1
