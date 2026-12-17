"""Attacks on the public API that must fail (found in the security review of December 2026)."""

import logging
import re
from collections.abc import AsyncIterator, Iterator
from pathlib import Path

import httpx
import pytest
import pytest_asyncio
from pydantic import SecretStr
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from uvicorn.middleware.proxy_headers import ProxyHeadersMiddleware

from app.core import dashboard_auth
from app.core.config import Settings, get_settings
from app.core.logging import redact
from app.main import app

PASSWORD = "correct horse"
DOCKERFILE = Path(__file__).resolve().parent.parent / "docker" / "Dockerfile"


def trusted_proxies() -> str:
    """The --forwarded-allow-ips value the server really runs with."""
    match = re.search(r'"--forwarded-allow-ips", "([^"]+)"', DOCKERFILE.read_text())
    assert match, "the Dockerfile must set --forwarded-allow-ips"
    return match.group(1)


@pytest.fixture(autouse=True)
def clean_state() -> Iterator[None]:
    dashboard_auth.limiter._failures.clear()
    app.dependency_overrides[get_settings] = lambda: Settings(
        _env_file=None, dashboard_password=SecretStr(PASSWORD)
    )
    yield
    app.dependency_overrides.clear()
    dashboard_auth.limiter._failures.clear()


@pytest_asyncio.fixture
async def behind_proxy(
    session_factory: async_sessionmaker[AsyncSession],
) -> AsyncIterator[httpx.AsyncClient]:
    """The app as on the server: uvicorn's proxy-header handling with the Dockerfile's setting,
    and the request arriving from the proxy (ngrok via the Docker gateway)."""
    app.state.session_factory = session_factory
    wrapped = ProxyHeadersMiddleware(app, trusted_hosts=trusted_proxies())
    transport = httpx.ASGITransport(app=wrapped, client=("172.18.0.1", 40000))
    async with httpx.AsyncClient(transport=transport, base_url="https://test") as c:
        yield c


async def test_a_forged_forwarded_for_does_not_dodge_the_login_limit(
    behind_proxy: httpx.AsyncClient,
) -> None:
    # The proxy appends the real client address; the attacker controls everything before it.
    for i in range(dashboard_auth.MAX_FAILURES):
        r = await behind_proxy.post(
            "/dashboard/api/login",
            json={"password": "guess"},
            headers={"X-Forwarded-For": f"203.0.113.{i}, 198.51.100.9"},
        )
        assert r.status_code == 401
    r = await behind_proxy.post(
        "/dashboard/api/login",
        json={"password": "guess"},
        headers={"X-Forwarded-For": "203.0.113.200, 198.51.100.9"},
    )
    assert r.status_code == 429  # still the same real client, whatever it claims


def test_only_the_proxy_network_is_trusted() -> None:
    assert "*" not in trusted_proxies()


async def test_no_public_api_docs(behind_proxy: httpx.AsyncClient) -> None:
    for path in ("/docs", "/redoc", "/openapi.json"):
        assert (await behind_proxy.get(path)).status_code == 404


async def test_the_cookie_is_secure_over_https(behind_proxy: httpx.AsyncClient) -> None:
    r = await behind_proxy.post("/dashboard/api/login", json={"password": PASSWORD})
    assert r.status_code == 200 and "secure" in r.headers["set-cookie"].lower()


def test_secrets_in_urls_are_hidden_in_the_logs(caplog: pytest.LogCaptureFixture) -> None:
    line = "/webhooks/exotel/passthru?token=1f2772288c94&CallSid=abc&From=0786"
    assert redact(line) == "/webhooks/exotel/passthru?token=[hidden]&CallSid=abc&From=0786"
    assert redact("/x?a=1&secret=s3&code=c0de") == "/x?a=1&secret=[hidden]&code=[hidden]"

    access = logging.getLogger("uvicorn.access")  # set up when the app was imported
    caplog.set_level(logging.INFO, logger="uvicorn.access")
    access.info('%s - "%s %s HTTP/%s" %d', "1.2.3.4:0", "GET", line, "1.1", 200)
    assert "1f2772288c94" not in caplog.text
    assert any("[hidden]" in r.getMessage() for r in caplog.records)


def test_the_login_limiter_forgets_old_addresses() -> None:
    limiter = dashboard_auth.LoginLimiter()
    for i in range(dashboard_auth.MAX_TRACKED_IPS + 1):
        limiter._failures[f"10.0.{i // 256}.{i % 256}"] = [0.0]  # long ago
    limiter.record_failure("198.51.100.9", now=10_000.0)
    assert list(limiter._failures) == ["198.51.100.9"]
