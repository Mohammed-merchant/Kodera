"""The admin manages the Twilio account and Twilio numbers from the dashboard: the account is
checked with Twilio before it is saved, the token never comes back, added numbers are pointed at
this server, numbers can be deleted, and webhooks use the dashboard's token."""

from collections.abc import Iterator
from urllib.parse import parse_qs

import httpx
import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.business import integrations
from app.core.security import twilio_settings
from app.db.models import AuditLog, PhoneNumber
from app.main import app
from app.services import twilio_account
from tests.api_fixtures import login, send, settings

SID = "AC" + "a" * 32
TOKEN = "secret-token-1234567890abcd"
OWNED = "+13253996343"


class FakeTwilio:
    """Answers like Twilio's REST API for one account owning OWNED."""

    def __init__(self) -> None:
        self.voice_url = ""
        self.posts: list[dict[str, list[str]]] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        auth = request.headers.get("authorization", "")
        good = httpx.BasicAuth(SID, TOKEN)._auth_header  # type: ignore[attr-defined]
        if auth != good or f"/Accounts/{SID}" not in request.url.path:
            return httpx.Response(401, json={"message": "Authenticate"})
        path = request.url.path
        if path.endswith(f"/Accounts/{SID}.json"):
            return httpx.Response(200, json={"friendly_name": "My account", "status": "active"})
        if path.endswith("/IncomingPhoneNumbers.json"):
            wanted = request.url.params.get("PhoneNumber")
            nums = [
                {
                    "sid": "PN1",
                    "phone_number": OWNED,
                    "friendly_name": "Main",
                    "voice_url": self.voice_url,
                }
            ]
            return httpx.Response(
                200,
                json={
                    "incoming_phone_numbers": [
                        n for n in nums if wanted in (None, n["phone_number"])
                    ]
                },
            )
        if path.endswith("/IncomingPhoneNumbers/PN1.json") and request.method == "POST":
            form = parse_qs(request.content.decode())
            self.posts.append(form)
            self.voice_url = form["VoiceUrl"][0]
            return httpx.Response(200, json={"phone_number": OWNED, "voice_url": self.voice_url})
        return httpx.Response(404)


@pytest.fixture
def fake() -> Iterator[FakeTwilio]:
    f = FakeTwilio()
    twilio_account.transport = httpx.MockTransport(f)
    integrations._cache = None
    yield f
    twilio_account.transport = None
    integrations._cache = None  # never leak a saved token into other tests' webhooks


async def test_connect_checks_with_twilio_and_hides_the_token(
    web: httpx.AsyncClient, fake: FakeTwilio
) -> None:
    await login(web, "root@k.dev")
    assert (await web.get("/api/v1/admin/twilio")).json()["connected"] is False
    bad = await send(
        web,
        "PUT",
        "/api/v1/admin/twilio",
        json={"account_sid": SID, "auth_token": "wrong-token-xyz"},
    )
    assert bad.status_code == 422 and bad.json()["error"]["code"] == "twilio_bad_credentials"
    assert (await web.get("/api/v1/admin/twilio")).json()["connected"] is False  # nothing saved

    r = await send(
        web, "PUT", "/api/v1/admin/twilio", json={"account_sid": SID, "auth_token": TOKEN}
    )
    assert r.status_code == 200, r.text
    body = r.json()
    assert (
        body["connected"] and body["source"] == "dashboard" and body["account_name"] == "My account"
    )
    assert TOKEN not in r.text and body["auth_token_hint"] == "••••abcd"
    # Saving again without the token keeps the saved one.
    r = await send(web, "PUT", "/api/v1/admin/twilio", json={"account_sid": SID})
    assert r.status_code == 200 and r.json()["connected"]
    checked = (await web.get("/api/v1/admin/twilio?check=true")).json()
    assert checked["account_name"] == "My account" and checked["error"] == ""

    r = await send(web, "DELETE", "/api/v1/admin/twilio")
    assert r.json()["connected"] is False and r.json()["source"] == "none"


async def test_only_super_admin_sees_the_account(web: httpx.AsyncClient, fake: FakeTwilio) -> None:
    for who in ("help@k.dev", "owner@a.dev"):
        await login(web, who)
        assert (await web.get("/api/v1/admin/twilio")).status_code == 403
        r = await send(
            web, "PUT", "/api/v1/admin/twilio", json={"account_sid": SID, "auth_token": TOKEN}
        )
        assert r.status_code == 403


async def test_add_twilio_number_points_it_here_and_delete(
    web: httpx.AsyncClient, fake: FakeTwilio, data: async_sessionmaker[AsyncSession]
) -> None:
    await login(web, "root@k.dev")
    add = {"number": OWNED, "provider": "twilio", "region": "US", "label": "US line"}
    r = await send(web, "POST", "/api/v1/admin/numbers", json=add)
    assert r.status_code == 409 and r.json()["error"]["code"] == "twilio_not_connected"

    await send(web, "PUT", "/api/v1/admin/twilio", json={"account_sid": SID, "auth_token": TOKEN})
    listed = (await web.get("/api/v1/admin/twilio/numbers")).json()
    assert listed == [
        {"number": OWNED, "name": "Main", "points_here": False, "in_inventory": False}
    ]

    r = await send(web, "POST", "/api/v1/admin/numbers", json={**add, "number": "+15550001111"})
    assert r.status_code == 422 and r.json()["error"]["code"] == "twilio_number_not_owned"

    r = await send(web, "POST", "/api/v1/admin/numbers", json=add)
    assert r.status_code == 201, r.text
    num_id = r.json()["id"]
    want = settings().public_base_url.rstrip("/")
    assert fake.posts[-1]["VoiceUrl"] == [f"{want}/webhooks/twilio/voice"]
    assert fake.posts[-1]["StatusCallback"] == [f"{want}/webhooks/twilio/status"]
    listed = (await web.get("/api/v1/admin/twilio/numbers")).json()
    assert listed[0]["points_here"] and listed[0]["in_inventory"]
    assert (await send(web, "POST", f"/api/v1/admin/numbers/{num_id}/point")).status_code == 200

    # An assigned number cannot be deleted; released, it can.
    await send(web, "POST", f"/api/v1/admin/numbers/{num_id}/assign", json={"tenant_id": 1})
    r = await send(web, "DELETE", f"/api/v1/admin/numbers/{num_id}")
    assert r.status_code == 409 and r.json()["error"]["code"] == "number_assigned"
    await send(web, "POST", f"/api/v1/admin/numbers/{num_id}/release")
    assert (await send(web, "DELETE", f"/api/v1/admin/numbers/{num_id}")).status_code == 200
    assert (await send(web, "DELETE", f"/api/v1/admin/numbers/{num_id}")).status_code == 404
    async with data() as s:
        assert await s.scalar(select(PhoneNumber).where(PhoneNumber.number == OWNED)) is None
        actions = set((await s.scalars(select(AuditLog.action))).all())
    assert {"twilio.connected", "number.added", "number.deleted"} <= actions


async def test_exotel_numbers_need_no_twilio(web: httpx.AsyncClient, fake: FakeTwilio) -> None:
    await login(web, "root@k.dev")
    r = await send(
        web, "POST", "/api/v1/admin/numbers", json={"number": "+918000000099", "provider": "exotel"}
    )
    assert r.status_code == 201 and fake.posts == []
    assert (await send(web, "DELETE", f"/api/v1/admin/numbers/{r.json()['id']}")).status_code == 200


async def test_webhooks_use_the_dashboard_token(web: httpx.AsyncClient, fake: FakeTwilio) -> None:
    await login(web, "root@k.dev")
    await send(web, "PUT", "/api/v1/admin/twilio", json={"account_sid": SID, "auth_token": TOKEN})

    class Conn:
        app = app

    eff = await twilio_settings(Conn(), settings())  # type: ignore[arg-type]
    assert eff.twilio_account_sid == SID and eff.twilio_auth_token.get_secret_value() == TOKEN
