"""Tenant isolation through the API: a client never reads or changes another client's data.
(The Postgres row-level-security wall is tested in test_rls_postgres.py.)"""

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.db.models import Appointment, AuditLog, Call, Contact, User
from tests.api_fixtures import login, send


async def ids(factory: async_sessionmaker[AsyncSession], tenant_id: int) -> dict[str, int]:
    async with factory() as s:
        call = await s.scalar(select(Call.id).where(Call.tenant_id == tenant_id))
        appt = await s.scalar(select(Appointment.id).where(Appointment.tenant_id == tenant_id))
        contact = await s.scalar(select(Contact.id).where(Contact.tenant_id == tenant_id))
        member = await s.scalar(
            select(User.id).where(User.tenant_id == tenant_id, User.role == "tenant_viewer")
        )
    assert call and appt and contact and member
    return {"call": call, "appt": appt, "contact": contact, "member": member}


async def test_lists_show_only_own_rows(web: httpx.AsyncClient) -> None:
    await login(web, "viewer@b.dev")
    for path, key, want in (
        ("/api/v1/tenant/calls", "summary", "b summary"),
        ("/api/v1/tenant/appointments?view=all", "patient_name", "b patient"),
        ("/api/v1/tenant/contacts", "name", "b contact"),
    ):
        items = (await web.get(path)).json()["items"]
        assert [i[key] for i in items] == [want], path
    assert {m["email"].split("@")[1] for m in (await web.get("/api/v1/tenant/members")).json()} == {
        "b.dev"
    }
    # Keyword search reaches into transcripts: only this tenant's.
    assert (await web.get("/api/v1/tenant/calls?q=secret")).json()["total"] == 1
    assert (await web.get("/api/v1/tenant/calls?q=a%20secret")).json()["total"] == 0


async def test_other_tenants_ids_are_not_found(
    web: httpx.AsyncClient, data: async_sessionmaker[AsyncSession]
) -> None:
    other = await ids(data, 1)  # tenant A's rows
    await login(web, "owner@b.dev")  # tenant B's owner: every right, but only in B
    checks = [
        ("GET", f"/api/v1/tenant/calls/{other['call']}", None),
        ("PATCH", f"/api/v1/tenant/calls/{other['call']}", {"reviewed": True}),
        ("GET", f"/api/v1/tenant/appointments/{other['appt']}", None),
        ("PATCH", f"/api/v1/tenant/appointments/{other['appt']}", {"status": "cancelled"}),
        ("GET", f"/api/v1/tenant/contacts/{other['contact']}", None),
        ("PATCH", f"/api/v1/tenant/contacts/{other['contact']}", {"notes": "x"}),
        ("DELETE", f"/api/v1/tenant/contacts/{other['contact']}", None),
        ("PATCH", f"/api/v1/tenant/members/{other['member']}", {"active": False}),
        ("DELETE", f"/api/v1/tenant/members/{other['member']}", None),
    ]
    for method, url, body in checks:
        r = await send(web, method, url, json=body) if body else await send(web, method, url)
        assert r.status_code == 404, (method, url, r.status_code)
    async with data() as s:  # nothing of A changed
        appt = await s.get(Appointment, other["appt"])
        member = await s.get(User, other["member"])
        assert appt and appt.status == "booked" and member and member.active
        assert await s.get(Contact, other["contact"]) is not None


async def test_tenant_id_in_the_request_is_ignored(web: httpx.AsyncClient) -> None:
    """The tenant comes from the session, never from the request."""
    await login(web, "owner@b.dev")
    r = await send(
        web, "POST", "/api/v1/tenant/contacts", json={"phone": "+917777777777", "tenant_id": 1}
    )
    assert r.status_code == 201
    await login(web, "owner@a.dev")
    phones = [c["phone"] for c in (await web.get("/api/v1/tenant/contacts")).json()["items"]]
    assert "+917777777777" not in phones


async def test_client_users_cannot_reach_admin(web: httpx.AsyncClient) -> None:
    await login(web, "owner@a.dev")
    for path in (
        "/api/v1/admin/tenants",
        "/api/v1/admin/numbers",
        "/api/v1/admin/audit",
        "/api/v1/admin/team",
        "/api/v1/admin/tenants/2",
    ):
        assert (await web.get(path)).status_code == 403, path
    r = await send(web, "POST", "/api/v1/admin/tenants/2/impersonate")
    assert r.status_code == 403


async def test_roles_inside_a_tenant(web: httpx.AsyncClient) -> None:
    await login(web, "viewer@a.dev")
    assert (await web.get("/api/v1/tenant/calls")).status_code == 200
    assert (
        await send(web, "POST", "/api/v1/tenant/contacts", json={"phone": "+916666666666"})
    ).status_code == 403
    await login(web, "manager@a.dev")
    assert (
        await send(web, "POST", "/api/v1/tenant/contacts", json={"phone": "+916666666666"})
    ).status_code == 201
    assert (
        await send(web, "POST", "/api/v1/tenant/members/invitations", json={"email": "x@a.dev"})
    ).status_code == 403
    contact = (await web.get("/api/v1/tenant/contacts?q=6666")).json()["items"][0]["id"]
    assert (await send(web, "DELETE", f"/api/v1/tenant/contacts/{contact}")).status_code == 403


async def test_super_admin_must_choose_a_client(web: httpx.AsyncClient) -> None:
    await login(web, "root@k.dev")
    r = await web.get("/api/v1/tenant/calls")
    assert r.status_code == 403 and r.json()["error"]["code"] == "no_tenant"


async def test_impersonation_is_scoped_and_audited(
    web: httpx.AsyncClient, data: async_sessionmaker[AsyncSession]
) -> None:
    await login(web, "root@k.dev")
    assert (await send(web, "POST", "/api/v1/admin/tenants/2/impersonate")).status_code == 200
    me = (await web.get("/api/v1/auth/me")).json()
    assert me["impersonating"] and me["tenant"]["id"] == 2 and me["role"] == "tenant_owner"
    assert me["platform_role"] == "super_admin"
    summaries = [c["summary"] for c in (await web.get("/api/v1/tenant/calls")).json()["items"]]
    assert summaries == ["b summary"]
    other = await ids(data, 1)
    assert (await web.get(f"/api/v1/tenant/calls/{other['call']}")).status_code == 404
    r = await send(
        web,
        "PATCH",
        "/api/v1/tenant/contacts/" + str((await ids(data, 2))["contact"]),
        json={"status": "contacted"},
    )
    assert r.status_code == 200
    # Admin routes are closed while viewing a client; stop to get them back.
    assert (await web.get("/api/v1/admin/tenants")).status_code == 403
    assert (await send(web, "POST", "/api/v1/admin/impersonation/stop")).status_code == 200
    assert (await web.get("/api/v1/admin/tenants")).status_code == 200
    async with data() as s:
        rows = (
            await s.execute(
                select(AuditLog.action, AuditLog.tenant_id, AuditLog.impersonating_user_id)
            )
        ).all()
    actions = {(a, t) for a, t, imp in rows if imp is not None}
    assert ("tenant.impersonation_started", 2) in actions and ("contact.updated", 2) in actions


async def test_support_views_clients_read_only(web: httpx.AsyncClient) -> None:
    await login(web, "help@k.dev")
    assert (await web.get("/api/v1/admin/tenants")).status_code == 200
    assert (
        await send(web, "PATCH", "/api/v1/admin/tenants/1", json={"name": "Hacked"})
    ).status_code == 403
    assert (await send(web, "POST", "/api/v1/admin/tenants/1/impersonate")).status_code == 200
    me = (await web.get("/api/v1/auth/me")).json()
    assert me["role"] == "tenant_viewer"
    assert (
        await send(web, "POST", "/api/v1/tenant/contacts", json={"phone": "+915555555555"})
    ).status_code == 403


async def test_admin_creates_a_client_and_its_owner_joins(web: httpx.AsyncClient) -> None:
    await login(web, "root@k.dev")
    r = await send(
        web,
        "POST",
        "/api/v1/admin/tenants",
        json={
            "name": "Spice Route",
            "industry": "restaurant",
            "plan_key": "trial",
            "owner_email": "chef@spice.dev",
        },
    )
    assert r.status_code == 201, r.text
    tenant = r.json()["tenant"]
    assert tenant["slug"] == "spice-route" and tenant["status"] == "onboarding"
    number = (await web.get("/api/v1/admin/numbers?status=available")).json()["items"][0]["id"]
    r = await send(
        web, "POST", f"/api/v1/admin/numbers/{number}/assign", json={"tenant_id": tenant["id"]}
    )
    assert r.status_code == 200 and r.json()["status"] == "assigned"
    web.cookies.clear()
    from app.services import mail

    token = mail.outbox()[-1]["body"].split("token=")[1]
    r = await web.post(
        f"/api/v1/auth/invitations/{token}/accept", json={"password": "Chef-pass-2026"}
    )
    assert r.status_code == 200 and r.json()["tenant"]["slug"] == "spice-route"
    # The owner joining activates the client; their dashboard is empty, not someone else's.
    assert (await web.get("/api/v1/tenant/calls")).json()["total"] == 0
    await login(web, "root@k.dev")
    assert (await web.get(f"/api/v1/admin/tenants/{tenant['id']}")).json()["status"] == "active"
