"""Access log: opening a call (with its transcript), a patient or an appointment is recorded
with who, when and from where; a refresh within 5 minutes is one entry; staff viewing as the
client show as such; only the client's owner reads the log."""

from collections.abc import Iterator

import httpx
import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.db.models import Appointment, AuditLog, Call, Contact
from app.services import audit
from tests.api_fixtures import login, send


@pytest.fixture(autouse=True)
def _fresh() -> Iterator[None]:
    audit._recent.clear()
    yield
    audit._recent.clear()


async def _ids(data: async_sessionmaker[AsyncSession]) -> tuple[int, int]:
    async with data() as s:
        call = await s.scalar(select(Call.id).where(Call.tenant_id == 1))
        contact = await s.scalar(select(Contact.id).where(Contact.tenant_id == 1))
    assert call and contact
    return call, contact


async def _log(data: async_sessionmaker[AsyncSession]) -> list[AuditLog]:
    async with data() as s:
        return list((await s.scalars(select(AuditLog).where(AuditLog.action.like("phi.%")))).all())


async def test_views_are_logged_once_per_window(
    web: httpx.AsyncClient, data: async_sessionmaker[AsyncSession]
) -> None:
    call, contact = await _ids(data)
    async with data() as s:
        appt = await s.scalar(select(Appointment.id).where(Appointment.tenant_id == 1))
    await login(web, "viewer@a.dev")
    for _ in range(3):  # refreshing the page
        assert (await web.get(f"/api/v1/tenant/calls/{call}")).status_code == 200
    assert (await web.get(f"/api/v1/tenant/contacts/{contact}")).status_code == 200
    assert (await web.get(f"/api/v1/tenant/appointments/{appt}")).status_code == 200
    rows = await _log(data)
    assert sorted((r.action, r.target) for r in rows) == sorted(
        [
            ("phi.call_viewed", f"call:{call}"),
            ("phi.contact_viewed", f"contact:{contact}"),
            ("phi.appointment_viewed", f"appointment:{appt}"),
        ]
    )
    assert all(r.user_email == "viewer@a.dev" and r.tenant_id == 1 and r.ip for r in rows)
    # Another tenant's call is not found, and not logged as seen.
    async with data() as s:
        other = await s.scalar(select(Call.id).where(Call.tenant_id == 2))
    assert (await web.get(f"/api/v1/tenant/calls/{other}")).status_code == 404
    assert len(await _log(data)) == 3


async def test_only_the_owner_reads_the_log(
    web: httpx.AsyncClient, data: async_sessionmaker[AsyncSession]
) -> None:
    call, _ = await _ids(data)
    await login(web, "viewer@a.dev")
    await web.get(f"/api/v1/tenant/calls/{call}")
    for who in ("viewer@a.dev", "manager@a.dev"):
        await login(web, who)
        assert (await web.get("/api/v1/tenant/access-log")).status_code == 403
    await login(web, "owner@b.dev")  # another client's owner sees none of it
    assert (await web.get("/api/v1/tenant/access-log")).json()["total"] == 0
    await login(web, "owner@a.dev")
    r = await web.get("/api/v1/tenant/access-log")
    assert r.status_code == 200
    item = r.json()["items"][0]
    assert item["action"] == "phi.call_viewed" and item["user_email"] == "viewer@a.dev"
    assert item["ip"]


async def test_platform_staff_show_as_viewing_as_the_client(
    web: httpx.AsyncClient, data: async_sessionmaker[AsyncSession]
) -> None:
    call, _ = await _ids(data)
    await login(web, "root@k.dev")
    assert (await send(web, "POST", "/api/v1/admin/tenants/1/impersonate")).status_code == 200
    await web.get(f"/api/v1/tenant/calls/{call}")
    rows = await _log(data)
    assert len(rows) == 1 and rows[0].impersonating_user_id is not None
    assert rows[0].user_email == "root@k.dev" and rows[0].tenant_id == 1
    # Viewing as the client, the super admin is an owner: the log is readable.
    assert (await web.get("/api/v1/tenant/access-log")).status_code == 200
    # Support staff view as a viewer: no log.
    await login(web, "help@k.dev")
    await send(web, "POST", "/api/v1/admin/tenants/1/impersonate")
    assert (await web.get("/api/v1/tenant/access-log")).status_code == 403
