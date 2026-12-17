"""Fixtures for the /api/v1 tests: two tenants with data, a user for every role, a client that
signs in and sends the CSRF header like the dashboard does."""

from collections.abc import AsyncIterator, Iterator
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
import pytest
import pytest_asyncio
from pydantic import SecretStr
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.business import tenants as call_routing
from app.core import ratelimit
from app.core.config import Settings, get_settings
from app.core.passwords import hash_password
from app.db.models import (
    AgentVersion,
    Appointment,
    Call,
    Contact,
    PhoneNumber,
    Plan,
    Tenant,
    TranscriptTurn,
    User,
)
from app.main import app
from app.services import mail
from app.services.usage import DEFAULT_PLANS

PW = "Strong-pass-123"
A, B = 1, 2  # tenant ids


class NoRedis:
    """Redis is down: the rate limiter falls back to memory."""

    def pipeline(self) -> Any:
        raise ConnectionError("no redis")

    async def get(self, key: str) -> Any:
        raise ConnectionError("no redis")

    async def delete(self, *keys: str) -> Any:
        raise ConnectionError("no redis")

    async def ping(self) -> bool:
        raise ConnectionError("no redis")


def settings() -> Settings:
    return Settings(_env_file=None, auth_secret=SecretStr("t" * 48), app_env="local")


@pytest.fixture(autouse=True)
def _clean() -> Iterator[None]:
    ratelimit._memory.clear()
    call_routing.forget()
    mail._outbox.clear()
    yield
    app.dependency_overrides.clear()
    call_routing.forget()


@pytest_asyncio.fixture
async def data(
    session_factory: async_sessionmaker[AsyncSession],
) -> async_sessionmaker[AsyncSession]:
    pw = hash_password(PW)
    now = datetime.now(UTC)
    async with session_factory() as s, s.begin():
        for key, name, price, minutes, conc, over in DEFAULT_PLANS:
            s.add(
                Plan(
                    key=key,
                    name=name,
                    price_month=price,
                    included_minutes=minutes,
                    max_concurrent_calls=conc,
                    overage_rate=over,
                )
            )
        s.add(
            Tenant(
                id=A,
                slug="alpha-clinic",
                name="Alpha Clinic",
                industry="clinic",
                plan_key="starter",
            )
        )
        s.add(
            Tenant(
                id=B,
                slug="beta-realty",
                name="Beta Realty",
                industry="real_estate",
                plan_key="growth",
            )
        )
        s.add(
            User(
                email="root@k.dev",
                role="super_admin",
                scope="platform",
                password_hash=pw,
                name="Root",
            )
        )
        s.add(User(email="help@k.dev", role="support", scope="platform", password_hash=pw))
        for tid, prefix in ((A, "a"), (B, "b")):
            for role in ("tenant_owner", "tenant_manager", "tenant_viewer"):
                s.add(
                    User(
                        email=f"{role.split('_')[1]}@{prefix}.dev",
                        role=role,
                        scope="tenant",
                        tenant_id=tid,
                        password_hash=pw,
                    )
                )
            s.add(AgentVersion(tenant_id=tid, version=1, config={}, status="live"))
            call = Call(
                tenant_id=tid,
                provider_call_id=f"{prefix}-call",
                from_number=f"+91{tid}000000001",
                started_at=now - timedelta(hours=2),
                duration_seconds=125,
                outcome="booked",
                summary=f"{prefix} summary",
                sentiment_label="positive",
            )
            s.add(call)
            await s.flush()
            s.add(
                TranscriptTurn(
                    tenant_id=tid, call_id=call.id, role="caller", text=f"{prefix} secret words"
                )
            )
            s.add(
                Appointment(
                    tenant_id=tid,
                    patient_name=f"{prefix} patient",
                    phone=call.from_number or "",
                    slot_start=now + timedelta(days=1),
                    call_id=call.id,
                )
            )
            s.add(Contact(tenant_id=tid, name=f"{prefix} contact", phone=call.from_number or ""))
        s.add(PhoneNumber(number="+918000000001", tenant_id=A, status="assigned"))
        s.add(PhoneNumber(number="+918000000002"))
    return session_factory


@pytest_asyncio.fixture
async def web(data: async_sessionmaker[AsyncSession]) -> AsyncIterator[httpx.AsyncClient]:
    app.dependency_overrides[get_settings] = settings
    app.state.session_factory = data
    app.state.redis = NoRedis()
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as c:
        yield c


async def login(web: httpx.AsyncClient, email: str, password: str = PW) -> httpx.Response:
    web.cookies.clear()
    return await web.post("/api/v1/auth/login", json={"email": email, "password": password})


def csrf(web: httpx.AsyncClient) -> dict[str, str]:
    return {"X-CSRF-Token": web.cookies.get("kd_csrf") or ""}


async def send(web: httpx.AsyncClient, method: str, url: str, **kw: Any) -> httpx.Response:
    """A changing request with the CSRF header, as the dashboard sends it."""
    return await web.request(method, url, headers=csrf(web), **kw)


async def refresh_with(
    web: httpx.AsyncClient, token: str | None, csrf_value: str | None = None
) -> httpx.Response:
    """POST /auth/refresh carrying exactly this refresh token (as a browser holding a copy of it
    would), from a separate client so the main cookie jar is not mixed in."""
    value = csrf_value or web.cookies.get("kd_csrf") or ""
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url="http://test",
        cookies={"kd_refresh": token or "", "kd_csrf": value},
    ) as other:
        return await other.post("/api/v1/auth/refresh", headers={"X-CSRF-Token": value})
