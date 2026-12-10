"""Dashboard Settings: Google Sheet and Google Calendar managed without editing .env."""

from collections.abc import AsyncIterator, Iterator
from typing import Any

import httpx
import pytest
import pytest_asyncio
from pydantic import SecretStr
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.api.routes import dashboard as routes
from app.business import integrations
from app.core import dashboard_auth
from app.core.config import Settings, get_settings
from app.main import app

PASSWORD = "correct horse"
SHEET = "https://script.google.com/macros/s/abc/exec"


def base_settings() -> Settings:
    return Settings(
        _env_file=None,
        dashboard_password=SecretStr(PASSWORD),
        public_base_url="https://clinic.example",
        google_client_id="cid.apps.googleusercontent.com",
        google_client_secret=SecretStr("client-secret-value"),
    )


@pytest.fixture(autouse=True)
def clean() -> Iterator[None]:
    dashboard_auth.limiter._failures.clear()
    integrations._cache = None
    integrations._health.clear()
    routes._oauth_states.clear()
    yield
    app.dependency_overrides.clear()


@pytest_asyncio.fixture
async def client(
    session_factory: async_sessionmaker[AsyncSession],
) -> AsyncIterator[httpx.AsyncClient]:
    app.dependency_overrides[get_settings] = base_settings
    app.state.session_factory = session_factory
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as c:
        assert (
            await c.post("/dashboard/api/login", json={"password": PASSWORD})
        ).status_code == 200
        yield c


async def test_settings_need_a_login(session_factory: async_sessionmaker[AsyncSession]) -> None:
    app.dependency_overrides[get_settings] = base_settings
    app.state.session_factory = session_factory
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t") as c:
        assert (await c.get("/dashboard/api/settings")).status_code == 401
        assert (
            await c.put("/dashboard/api/settings/sheet", json={"enabled": True})
        ).status_code == 401


async def test_sheet_settings_are_saved_used_by_calls_and_secrets_never_returned(
    client: httpx.AsyncClient, session_factory: async_sessionmaker[AsyncSession]
) -> None:
    body_in = {"enabled": True, "url": SHEET, "secret": "s3cret-value-123"}
    r = await client.put("/dashboard/api/settings/sheet", json=body_in)
    assert r.status_code == 200
    body = r.json()
    assert body["sheet"]["enabled"] and body["sheet"]["url"] == SHEET
    assert "s3cret-value-123" not in r.text and body["sheet"]["secret_hint"].endswith("-123")
    eff = await integrations.effective_settings(base_settings(), session_factory)
    assert eff.google_sheet_url == SHEET
    assert eff.google_sheet_secret.get_secret_value() == "s3cret-value-123"

    # Saving again without a secret keeps it; switching off empties the URL for calls.
    await client.put("/dashboard/api/settings/sheet", json={"enabled": False, "url": SHEET})
    eff = await integrations.effective_settings(base_settings(), session_factory)
    assert eff.google_sheet_url == ""
    assert eff.google_sheet_secret.get_secret_value() == "s3cret-value-123"


async def test_a_wrong_sheet_url_is_refused(client: httpx.AsyncClient) -> None:
    r = await client.put("/dashboard/api/settings/sheet",
                         json={"enabled": True, "url": "https://evil.example/x"})  # fmt: skip
    assert r.status_code == 422


async def test_google_connect_needs_the_state_it_made_and_stores_the_token(
    client: httpx.AsyncClient,
    session_factory: async_sessionmaker[AsyncSession],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    r = await client.get("/dashboard/api/google/connect")
    assert r.status_code == 302
    location = r.headers["location"]
    assert location.startswith(routes.GOOGLE_AUTH_URL)
    assert (
        "redirect_uri=https%3A%2F%2Fclinic.example%2Fdashboard%2Fapi%2Fgoogle%2Fcallback"
        in location
    )
    state = next(iter(routes._oauth_states))

    # A callback with a made-up state is refused (and stores nothing).
    bad = await client.get("/dashboard/api/google/callback", params={"state": "x", "code": "c"})
    assert bad.headers["location"].endswith("google=expired")

    async def fake_post(self: Any, url: str, data: Any = None, **_: Any) -> httpx.Response:
        assert url == routes.GOOGLE_TOKEN_URL and data["code"] == "the-code"
        # id_token payload: {"email": "clinic@gmail.com"}
        id_token = "h.eyJlbWFpbCI6ImNsaW5pY0BnbWFpbC5jb20ifQ.s"
        return httpx.Response(200, json={"refresh_token": "rt-123456789", "id_token": id_token})

    monkeypatch.setattr(httpx.AsyncClient, "post", fake_post)
    ok = await client.get(
        "/dashboard/api/google/callback", params={"state": state, "code": "the-code"}
    )
    assert ok.headers["location"].endswith("google=connected")
    eff = await integrations.effective_settings(base_settings(), session_factory)
    assert eff.google_refresh_token.get_secret_value() == "rt-123456789"
    status = (await client.get("/dashboard/api/settings")).json()["calendar"]
    assert status["connected"] and status["account"] == "clinic@gmail.com"
    assert "rt-123456789" not in str(status)

    # The state works once only.
    again = await client.get("/dashboard/api/google/callback", params={"state": state, "code": "c"})
    assert again.headers["location"].endswith("google=expired")


async def test_turning_the_calendar_off_keeps_the_token_but_stops_the_copies(
    client: httpx.AsyncClient, session_factory: async_sessionmaker[AsyncSession]
) -> None:
    await integrations.save(session_factory, {"google_refresh_token": "rt-xyz"})
    await client.put(
        "/dashboard/api/settings/calendar", json={"enabled": False, "calendar_id": "x"}
    )
    eff = await integrations.effective_settings(base_settings(), session_factory)
    assert eff.google_refresh_token.get_secret_value() == "" and eff.google_calendar_id == "x"
    status = (await client.get("/dashboard/api/settings")).json()["calendar"]
    assert status["connected"] and not status["enabled"]
