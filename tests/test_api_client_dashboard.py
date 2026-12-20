"""Client dashboard API (Phase 5): analytics, billing, profile, agent switch, exports,
recordings through signed links."""

from pathlib import Path

import httpx
from pydantic import SecretStr
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import Settings, get_settings
from app.db.models import Call
from app.main import app
from app.services import storage
from tests.api_fixtures import login, send


async def test_analytics_billing_profile(web: httpx.AsyncClient) -> None:
    await login(web, "owner@a.dev")
    a = (await web.get("/api/v1/tenant/analytics?days=30")).json()
    assert a["conversion"]["booked"] == 1 and len(a["heatmap"]) == 7 and len(a["series"]) == 30
    b = (await web.get("/api/v1/tenant/billing")).json()
    assert b["plan"]["key"] == "starter" and b["included_minutes"] > 0
    r = await send(
        web,
        "PATCH",
        "/api/v1/tenant/profile",
        json={"name": "Alpha Clinic Ltd", "timezone": "Asia/Dubai"},
    )
    assert r.status_code == 200 and r.json()["timezone"] == "Asia/Dubai"
    bad = await send(web, "PATCH", "/api/v1/tenant/profile", json={"timezone": "Mars/Base"})
    assert bad.status_code == 422
    assert (
        await send(web, "PUT", "/api/v1/tenant/agent-status", json={"status": "paused"})
    ).json() == {"agent_status": "paused"}


async def test_roles_on_profile_and_agent_switch(web: httpx.AsyncClient) -> None:
    await login(web, "manager@a.dev")
    assert (
        await send(web, "PATCH", "/api/v1/tenant/profile", json={"name": "Nope"})
    ).status_code == 403
    assert (
        await send(web, "PUT", "/api/v1/tenant/agent-status", json={"status": "paused"})
    ).status_code == 200
    await login(web, "viewer@a.dev")
    assert (
        await send(web, "PUT", "/api/v1/tenant/agent-status", json={"status": "live"})
    ).status_code == 403


async def test_exports_are_tenant_only(web: httpx.AsyncClient) -> None:
    await login(web, "viewer@b.dev")
    calls = await web.get("/api/v1/tenant/exports/calls.csv")
    assert calls.status_code == 200 and "b summary" in calls.text and "a summary" not in calls.text
    contacts = await web.get("/api/v1/tenant/exports/contacts.csv")
    assert "b contact" in contacts.text and "a contact" not in contacts.text


async def test_recording_signed_link(
    web: httpx.AsyncClient, data: async_sessionmaker[AsyncSession], tmp_path: Path
) -> None:
    s = Settings(_env_file=None, auth_secret=SecretStr("t" * 48), storage_dir=str(tmp_path))
    app.dependency_overrides[get_settings] = lambda: s
    await login(web, "owner@a.dev")
    async with data() as session, session.begin():
        call = await session.scalar(select(Call).where(Call.tenant_id == 1))
        assert call is not None
        call_id = call.id
    assert (await web.get(f"/api/v1/tenant/calls/{call_id}/recording")).json()["error"][
        "code"
    ] == "no_recording"
    storage.put(s, "t1/recordings/1.wav", b"RIFF....WAVEfake-audio-bytes")
    async with data() as session, session.begin():
        c = await session.get(Call, call_id)
        assert c is not None
        c.recording_key, c.recording_duration_ms = "t1/recordings/1.wav", 1234
    rec = (await web.get(f"/api/v1/tenant/calls/{call_id}/recording")).json()
    got = await web.get(rec["url"])
    assert got.status_code == 200 and got.content.startswith(b"RIFF")
    ranged = await web.get(rec["url"], headers={"Range": "bytes=0-3"})
    assert ranged.status_code == 206 and ranged.content == b"RIFF"
    tampered = rec["url"].replace("sig=", "sig=0")
    assert (await web.get(tampered)).status_code == 403
    assert (
        await web.get("/api/v1/media/t1/../../etc/passwd?exp=9999999999&sig=x")
    ).status_code in (403, 404)
    # The other tenant cannot get a link for this call.
    await login(web, "owner@b.dev")
    assert (await web.get(f"/api/v1/tenant/calls/{call_id}/recording")).status_code == 404
