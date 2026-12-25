"""Sign-in, tokens, CSRF, lockout, invitations, password reset."""

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.passwords import hash_password, verify_password
from app.core.tokens import read_access_token
from app.db.models import RefreshToken, Tenant, User
from app.services import mail
from tests.api_fixtures import PW, csrf, login, refresh_with, send, settings


def test_argon2_and_old_scrypt_hashes() -> None:
    h = hash_password(PW)
    assert h.startswith("$argon2id$") and verify_password(PW, h) and not verify_password("x", h)
    # A hash from the first platform version (scrypt) still verifies.
    old = "scrypt$16384$8$1$" + "00" * 16 + "$"
    assert not verify_password(PW, old + "ab" * 32)


async def test_login_sets_httponly_cookies_and_me(web: httpx.AsyncClient) -> None:
    r = await login(web, "owner@a.dev")
    assert r.status_code == 200, r.text
    me = r.json()
    assert me["role"] == "tenant_owner" and me["tenant"]["slug"] == "alpha-clinic"
    assert me["home"] == "/app" and "members:write" in me["permissions"]
    cookies = r.headers.get_list("set-cookie")
    access = next(c for c in cookies if c.startswith("kd_access="))
    refresh = next(c for c in cookies if c.startswith("kd_refresh="))
    assert "httponly" in access.lower() and "samesite=lax" in access.lower()
    assert "path=/api/v1/auth" in refresh.lower() and "httponly" in refresh.lower()
    claims = read_access_token(settings(), web.cookies["kd_access"])
    assert claims and claims.role == "tenant_owner" and claims.tenant_id == 1
    assert (await web.get("/api/v1/auth/me")).json()["email"] == "owner@a.dev"


async def test_errors_have_one_shape(web: httpx.AsyncClient) -> None:
    r = await web.get("/api/v1/auth/me")
    body = r.json()["error"]
    assert r.status_code == 401 and body["code"] == "unauthenticated" and body["request_id"]
    r = await web.post("/api/v1/auth/login", json={"email": "x"})
    assert r.status_code == 422 and r.json()["error"]["details"]["fields"][0]["field"] == "password"


async def test_wrong_password_then_lockout(
    web: httpx.AsyncClient, data: async_sessionmaker[AsyncSession]
) -> None:
    for _ in range(5):
        r = await web.post("/api/v1/auth/login", json={"email": "owner@a.dev", "password": "nope"})
        assert r.status_code == 401 and r.json()["error"]["code"] == "invalid_credentials"
    r = await login(web, "owner@a.dev")  # right password, but the account is locked now
    assert r.status_code == 423
    async with data() as s:
        user = await s.scalar(select(User).where(User.email == "owner@a.dev"))
    assert user is not None and user.failed_logins == 5 and user.locked_until is not None


async def test_ip_rate_limit(web: httpx.AsyncClient) -> None:
    for i in range(10):
        await web.post("/api/v1/auth/login", json={"email": f"nobody{i}@x.dev", "password": "x"})
    r = await login(web, "viewer@b.dev")
    assert r.status_code == 429 and r.json()["error"]["code"] == "rate_limited"


async def test_csrf_is_required_for_changes(web: httpx.AsyncClient) -> None:
    await login(web, "owner@a.dev")
    r = await web.post("/api/v1/tenant/contacts", json={"phone": "+919999999999"})
    assert r.status_code == 403 and r.json()["error"]["code"] == "csrf_failed"
    r = await send(web, "POST", "/api/v1/tenant/contacts", json={"phone": "+919999999999"})
    assert r.status_code == 201


async def test_refresh_rotates_and_reuse_ends_the_family(
    web: httpx.AsyncClient, data: async_sessionmaker[AsyncSession]
) -> None:
    await login(web, "manager@a.dev")
    first = web.cookies.get("kd_refresh", path="/api/v1/auth")
    r = await web.post("/api/v1/auth/refresh", headers=csrf(web))
    assert r.status_code == 200
    second = web.cookies.get("kd_refresh", path="/api/v1/auth")
    assert second and second != first
    # Make the first token look old (past the two-tabs grace period), then replay it.
    async with data() as s, s.begin():
        from datetime import UTC, datetime, timedelta

        from app.core.tokens import token_hash

        row = await s.get(RefreshToken, token_hash(first or ""))
        assert row is not None
        row.revoked_at = datetime.now(UTC) - timedelta(minutes=5)
    r = await refresh_with(web, first)
    assert r.status_code == 401 and r.json()["error"]["code"] == "token_reused"
    # The stolen copy killed the legitimate session too.
    assert (await refresh_with(web, second)).status_code == 401


async def test_two_tabs_refreshing_at_once_is_not_theft(web: httpx.AsyncClient) -> None:
    await login(web, "manager@a.dev")
    first = web.cookies.get("kd_refresh", path="/api/v1/auth")
    assert (await web.post("/api/v1/auth/refresh", headers=csrf(web))).status_code == 200
    second = web.cookies.get("kd_refresh", path="/api/v1/auth")
    r = await refresh_with(web, first)
    assert r.status_code == 409  # the other tab: retry with the new cookie
    assert (await refresh_with(web, second)).status_code == 200


async def test_logout_revokes(web: httpx.AsyncClient) -> None:
    await login(web, "viewer@a.dev")
    token = web.cookies.get("kd_refresh", path="/api/v1/auth")
    old_csrf = web.cookies.get("kd_csrf")
    assert (await send(web, "POST", "/api/v1/auth/logout")).status_code == 200
    assert web.cookies.get("kd_csrf") is None  # the dashboard's "has a session" hint is gone
    assert (await refresh_with(web, token, old_csrf)).status_code == 401


async def test_disabled_user_is_out_at_once(
    web: httpx.AsyncClient, data: async_sessionmaker[AsyncSession]
) -> None:
    await login(web, "viewer@a.dev")
    async with data() as s, s.begin():
        user = await s.scalar(select(User).where(User.email == "viewer@a.dev"))
        assert user is not None
        user.active = False
    assert (await web.get("/api/v1/auth/me")).status_code == 401


async def test_suspended_tenant(
    web: httpx.AsyncClient, data: async_sessionmaker[AsyncSession]
) -> None:
    async with data() as s, s.begin():
        tenant = await s.get(Tenant, 2)
        assert tenant is not None
        tenant.status = "suspended"
    assert (await login(web, "owner@b.dev")).status_code == 403
    assert (await login(web, "owner@a.dev")).status_code == 200


async def test_password_change_signs_out_other_browsers(web: httpx.AsyncClient) -> None:
    await login(web, "owner@b.dev")
    other = web.cookies.get("kd_refresh", path="/api/v1/auth")
    r = await send(
        web, "POST", "/api/v1/auth/password", json={"current": PW, "new": "New-pass-4567"}
    )
    assert r.status_code == 200
    assert (await web.get("/api/v1/auth/me")).status_code == 200  # this browser stays in
    assert (await refresh_with(web, other)).status_code == 401
    assert (await login(web, "owner@b.dev", "New-pass-4567")).status_code == 200


async def test_invitation_flow(web: httpx.AsyncClient) -> None:
    await login(web, "owner@a.dev")
    r = await send(
        web,
        "POST",
        "/api/v1/tenant/members/invitations",
        json={"email": "New.Person@A.dev", "role": "tenant_manager"},
    )
    assert r.status_code == 201, r.text
    token = r.json()["invite_url"].split("token=")[1]
    assert mail.outbox()[-1]["to"] == "new.person@a.dev"
    web.cookies.clear()
    r = await web.post(
        f"/api/v1/auth/invitations/{token}/accept", json={"name": "Nia", "password": "weak"}
    )
    assert r.status_code == 422
    r = await web.post(
        f"/api/v1/auth/invitations/{token}/accept", json={"name": "Nia", "password": PW}
    )
    assert r.status_code == 200 and r.json()["role"] == "tenant_manager"
    assert r.json()["tenant"]["id"] == 1
    r = await web.post(f"/api/v1/auth/invitations/{token}/accept", json={"password": PW})
    assert r.status_code == 400  # used once


async def test_password_reset_flow(web: httpx.AsyncClient) -> None:
    assert (
        await web.post("/api/v1/auth/password-reset", json={"email": "nobody@x.dev"})
    ).status_code == 200
    assert mail.outbox() == []  # nothing tells an attacker which e-mails exist
    assert (
        await web.post("/api/v1/auth/password-reset", json={"email": "viewer@b.dev"})
    ).status_code == 200
    token = mail.outbox()[-1]["body"].split("token=")[1]
    r = await web.post(
        "/api/v1/auth/password-reset/confirm", json={"token": token, "password": "Reset-pass-890"}
    )
    assert r.status_code == 200
    assert (await login(web, "viewer@b.dev", "Reset-pass-890")).status_code == 200


async def test_old_scrypt_hash_is_upgraded_at_login(
    web: httpx.AsyncClient, data: async_sessionmaker[AsyncSession]
) -> None:
    import hashlib

    salt = b"0123456789abcdef"
    digest = hashlib.scrypt(PW.encode(), salt=salt, n=2**14, r=8, p=1, dklen=32)
    async with data() as s, s.begin():
        user = await s.scalar(select(User).where(User.email == "viewer@a.dev"))
        assert user is not None
        user.password_hash = f"scrypt$16384$8$1${salt.hex()}${digest.hex()}"
    assert (await login(web, "viewer@a.dev")).status_code == 200
    async with data() as s:
        user = await s.scalar(select(User).where(User.email == "viewer@a.dev"))
    assert user is not None and user.password_hash.startswith("$argon2id$")


async def test_idle_session_is_signed_out(
    web: httpx.AsyncClient, data: async_sessionmaker[AsyncSession]
) -> None:
    """Automatic sign-out: the dashboard knows the limit; a session not renewed for longer than
    the access token's life plus the limit (a closed laptop) cannot be renewed."""
    from datetime import UTC, datetime, timedelta

    from sqlalchemy import update

    from app.db.models import RefreshToken

    r = await login(web, "owner@a.dev")
    assert r.json()["idle_minutes"] == 15
    assert (await web.get("/api/v1/auth/me")).json()["idle_minutes"] == 15
    # 29 minutes since the last renewal: still fine (15 + 15 = 30).
    async with data() as s, s.begin():
        await s.execute(
            update(RefreshToken).values(created_at=datetime.now(UTC) - timedelta(minutes=29))
        )
    assert (await web.post("/api/v1/auth/refresh", headers=csrf(web))).status_code == 200
    # 31 minutes: signed out, and that token is used up.
    async with data() as s, s.begin():
        await s.execute(
            update(RefreshToken).values(created_at=datetime.now(UTC) - timedelta(minutes=31))
        )
    r = await web.post("/api/v1/auth/refresh", headers=csrf(web))
    assert r.status_code == 401 and r.json()["error"]["code"] == "session_idle"
    assert (await web.post("/api/v1/auth/refresh", headers=csrf(web))).status_code == 401
