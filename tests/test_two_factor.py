"""Two-step sign-in: set up with the password and a first code, then every sign-in needs a
code; a code works once; wrong codes lock the account like wrong passwords; switching it off
needs the password and a code; only the right roles can reset someone else's."""

import time

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core import totp
from app.db.models import AuditLog, User
from tests.api_fixtures import PW, login, send


def test_codes_match_the_rfc() -> None:
    # RFC 6238 test vector (SHA-1, key "12345678901234567890"), last 6 digits.
    secret = "GEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQ"
    assert totp.code_at(secret, 59) == "287082"
    assert totp.code_at(secret, 1111111109) == "081804"
    assert totp.verify(secret, "287082", when=59) == 1
    assert totp.verify(secret, "287082", when=59, after_step=1) is None  # used: no second time
    assert totp.verify(secret, "000000", when=59) is None
    assert totp.uri(secret, "a@b.dev").startswith("otpauth://totp/Kodera%3Aa%40b.dev?secret=")


async def _turn_on(web: httpx.AsyncClient, email: str) -> str:
    await login(web, email)
    r = await send(web, "POST", "/api/v1/auth/two-factor/setup", json={"password": "wrong"})
    assert r.status_code == 400
    r = await send(web, "POST", "/api/v1/auth/two-factor/setup", json={"password": PW})
    assert r.status_code == 200 and r.headers["cache-control"] == "no-store"
    secret = r.json()["secret"]
    assert (await web.get("/api/v1/auth/me")).json()["two_factor"] is False  # pending only
    bad = await send(web, "POST", "/api/v1/auth/two-factor/enable", json={"code": "000000"})
    assert bad.status_code == 400
    r = await send(
        web, "POST", "/api/v1/auth/two-factor/enable", json={"code": totp.code_at(secret)}
    )
    assert r.status_code == 200
    assert (await web.get("/api/v1/auth/me")).json()["two_factor"] is True
    return str(secret)


async def test_sign_in_needs_the_code(
    web: httpx.AsyncClient, data: async_sessionmaker[AsyncSession]
) -> None:
    secret = await _turn_on(web, "owner@a.dev")
    web.cookies.clear()
    r = await web.post("/api/v1/auth/login", json={"email": "owner@a.dev", "password": PW})
    assert r.status_code == 401 and r.json()["error"]["code"] == "two_factor_required"
    assert "kd_access" not in r.cookies
    r = await web.post(
        "/api/v1/auth/login", json={"email": "owner@a.dev", "password": PW, "code": "123456"}
    )
    assert r.status_code == 401 and r.json()["error"]["code"] == "invalid_code"
    # The code of the next step: the one enable() used cannot work again.
    code = totp.code_at(secret, time.time() + 30)
    ok = {"email": "owner@a.dev", "password": PW, "code": code}
    r = await web.post("/api/v1/auth/login", json=ok)
    assert r.status_code == 200 and r.json()["two_factor"] is True
    web.cookies.clear()
    r = await web.post("/api/v1/auth/login", json=ok)  # same code again
    assert r.status_code == 401 and r.json()["error"]["code"] == "invalid_code"
    # The wrong password never reaches the code question.
    r = await web.post("/api/v1/auth/login", json={"email": "owner@a.dev", "password": "x"})
    assert r.json()["error"]["code"] == "invalid_credentials"
    async with data() as s:
        actions = set((await s.scalars(select(AuditLog.action))).all())
    assert "auth.two_factor_on" in actions


async def test_wrong_codes_lock_the_account(web: httpx.AsyncClient) -> None:
    await _turn_on(web, "manager@a.dev")
    web.cookies.clear()
    for _ in range(5):
        await web.post(
            "/api/v1/auth/login",
            json={"email": "manager@a.dev", "password": PW, "code": "000000"},
        )
    r = await web.post("/api/v1/auth/login", json={"email": "manager@a.dev", "password": PW})
    assert r.status_code == 423


async def test_switch_off_needs_password_and_code(web: httpx.AsyncClient) -> None:
    secret = await _turn_on(web, "viewer@a.dev")
    later = totp.code_at(secret, time.time() + 30)
    r = await send(
        web, "POST", "/api/v1/auth/two-factor/disable", json={"password": "x", "code": later}
    )
    assert r.status_code == 400
    r = await send(
        web, "POST", "/api/v1/auth/two-factor/disable", json={"password": PW, "code": "000000"}
    )
    assert r.status_code == 400
    r = await send(
        web, "POST", "/api/v1/auth/two-factor/disable", json={"password": PW, "code": later}
    )
    assert r.status_code == 200
    assert (await web.get("/api/v1/auth/me")).json()["two_factor"] is False
    web.cookies.clear()
    r = await web.post("/api/v1/auth/login", json={"email": "viewer@a.dev", "password": PW})
    assert r.status_code == 200


async def _id(data: async_sessionmaker[AsyncSession], email: str) -> int:
    async with data() as s:
        uid = await s.scalar(select(User.id).where(User.email == email))
    assert uid is not None
    return uid


async def test_resets_follow_the_roles(
    web: httpx.AsyncClient, data: async_sessionmaker[AsyncSession]
) -> None:
    await _turn_on(web, "viewer@a.dev")
    viewer, b_viewer = await _id(data, "viewer@a.dev"), await _id(data, "viewer@b.dev")
    reset = "/api/v1/tenant/members/{}/two-factor/reset"
    # A manager may not (members:write); the owner may, only in their own client.
    await login(web, "manager@a.dev")
    assert (await send(web, "POST", reset.format(viewer))).status_code == 403
    await login(web, "owner@a.dev")
    assert (await send(web, "POST", reset.format(b_viewer))).status_code == 404
    r = await send(web, "POST", reset.format(viewer))
    assert r.status_code == 200 and r.json()["two_factor"] is False
    owner = await _id(data, "owner@a.dev")
    assert (await send(web, "POST", reset.format(owner))).status_code == 422  # own: Settings

    # Platform: support may not; the super admin may, for a client's user and for the team.
    await _turn_on(web, "owner@a.dev")
    admin_reset = f"/api/v1/admin/tenants/1/users/{owner}/two-factor/reset"
    await login(web, "help@k.dev")
    assert (await send(web, "POST", admin_reset)).status_code == 403
    await login(web, "root@k.dev")
    assert (
        await send(web, "POST", f"/api/v1/admin/tenants/2/users/{owner}/two-factor/reset")
    ).status_code == 404
    assert (await send(web, "POST", admin_reset)).json()["two_factor"] is False
    helper = await _id(data, "help@k.dev")
    assert (
        await send(web, "POST", f"/api/v1/admin/team/{helper}/two-factor/reset")
    ).status_code == 200
    assert (
        await send(web, "POST", f"/api/v1/admin/team/{owner}/two-factor/reset")
    ).status_code == 404
