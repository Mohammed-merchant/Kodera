"""/api/v1/auth: sign in, keep signed in, sign out, invitations, password reset.

Cookies (all HttpOnly except kd_csrf, Secure on HTTPS or in production, SameSite=Lax):
    kd_access   the JWT access token, path /
    kd_refresh  the refresh token, path /api/v1/auth (sent only to refresh and logout)
    kd_csrf     a random value the frontend echoes in X-CSRF-Token (readable by our page only)
"""

import secrets
from typing import Annotated

from fastapi import APIRouter, Depends, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import select

from app.api.v1.deps import (
    ACCESS_COOKIE,
    CSRF_COOKIE,
    REFRESH_COOKIE,
    CurrentPrincipal,
    Factory,
    Principal,
    RedisDep,
    SettingsDep,
    check_csrf,
)
from app.api.v1.errors import ApiError
from app.core import totp
from app.core.config import Settings
from app.core.passwords import hash_password, password_problem, verify_password
from app.core.permissions import ROLE_PERMISSIONS
from app.db.models import Tenant, User
from app.schemas import (
    InviteAcceptIn,
    LoginIn,
    MeOut,
    Ok,
    PasswordChangeIn,
    ResetConfirmIn,
    ResetRequestIn,
    TenantBrief,
)
from app.services import audit, mail
from app.services import auth as auth_service

router = APIRouter(prefix="/auth", tags=["auth"])
PUBLIC = "public"  # permission marker for routes anyone may call (see the route test)


def public() -> None:
    """Marks a route as reachable without signing in."""


public.permission = PUBLIC  # type: ignore[attr-defined]
Public = Annotated[None, Depends(public)]


def _ip(request: Request) -> str:
    return request.client.host if request.client else "unknown"


def _secure(request: Request, settings: Settings) -> bool:
    return request.url.scheme == "https" or settings.app_env == "production"


def set_session_cookies(
    response: Response, request: Request, settings: Settings, issued: auth_service.Issued
) -> None:
    secure = _secure(request, settings)
    response.set_cookie(
        ACCESS_COOKIE,
        issued.access,
        max_age=settings.access_token_minutes * 60,
        httponly=True,
        secure=secure,
        samesite="lax",
        path="/",
    )
    response.set_cookie(
        REFRESH_COOKIE,
        issued.refresh,
        max_age=settings.refresh_token_days * 86400,
        httponly=True,
        secure=secure,
        samesite="lax",
        path="/api/v1/auth",
    )
    if not request.cookies.get(CSRF_COOKIE):
        response.set_cookie(
            CSRF_COOKIE,
            secrets.token_urlsafe(24),
            max_age=settings.refresh_token_days * 86400,
            httponly=False,
            secure=secure,
            samesite="lax",
            path="/",
        )
    response.headers["Cache-Control"] = "no-store"


def clear_session_cookies(response: Response) -> None:
    response.delete_cookie(ACCESS_COOKIE, path="/")
    response.delete_cookie(REFRESH_COOKIE, path="/api/v1/auth")
    # The dashboard's route guard reads kd_csrf as "this browser has a session" (the refresh
    # cookie is only sent to /api/v1/auth), so it goes too.
    response.delete_cookie(CSRF_COOKIE, path="/")


def _raise(exc: auth_service.AuthError) -> ApiError:
    return ApiError(exc.status, exc.code, exc.message)


@router.post("/login", response_model=MeOut)
async def login(
    body: LoginIn,
    request: Request,
    response: Response,
    settings: SettingsDep,
    factory: Factory,
    redis: RedisDep,
    _: Public,
) -> MeOut:
    try:
        issued = await auth_service.login(
            factory,
            redis,
            settings,
            email=body.email,
            password=body.password,
            ip=_ip(request),
            user_agent=request.headers.get("user-agent", ""),
            code=body.code,
        )
    except auth_service.AuthError as exc:
        raise _raise(exc) from exc
    set_session_cookies(response, request, settings, issued)
    return await _me(factory, issued.user, issued.acting_tenant_id, settings.session_idle_minutes)


@router.post("/refresh", response_model=Ok)
async def refresh(
    request: Request, response: Response, settings: SettingsDep, factory: Factory, _: Public
) -> Ok:
    check_csrf(request)
    token = request.cookies.get(REFRESH_COOKIE)
    if not token:
        raise ApiError(401, "unauthenticated", "Sign in to continue.")
    try:
        issued = await auth_service.refresh(
            factory,
            settings,
            token,
            ip=_ip(request),
            user_agent=request.headers.get("user-agent", ""),
        )
    except auth_service.AuthError as exc:
        if exc.status == 401:
            clear_session_cookies(response)
        raise _raise(exc) from exc
    set_session_cookies(response, request, settings, issued)
    return Ok()


@router.post("/logout", response_model=Ok)
async def logout(request: Request, response: Response, factory: Factory, _: Public) -> Ok:
    check_csrf(request)
    await auth_service.revoke(factory, request.cookies.get(REFRESH_COOKIE))
    clear_session_cookies(response)
    return Ok()


async def _me(
    factory: Factory, user: User, acting_tenant_id: int | None, idle_minutes: int = 0
) -> MeOut:
    tenant_id = user.tenant_id if user.scope == "tenant" else acting_tenant_id
    brief = None
    if tenant_id is not None:
        async with factory() as session:
            tenant = await session.get(Tenant, tenant_id)
        if tenant is not None:
            brief = TenantBrief.model_validate(tenant)
    from app.core.permissions import IMPERSONATION_ROLE

    impersonating = user.scope == "platform" and tenant_id is not None
    role = IMPERSONATION_ROLE[user.role] if impersonating else user.role
    return MeOut(
        id=user.id,
        email=user.email,
        name=user.name,
        role=role,
        platform_role=user.role if user.scope == "platform" else None,
        tenant=brief,
        impersonating=impersonating,
        permissions=sorted(ROLE_PERMISSIONS.get(role, ())),
        home="/admin" if user.scope == "platform" and not impersonating else "/app",
        two_factor=auth_service.two_factor_on(user),
        idle_minutes=idle_minutes,
    )


@router.get("/me", response_model=MeOut)
async def me(
    principal: CurrentPrincipal, factory: Factory, response: Response, settings: SettingsDep
) -> MeOut:
    response.headers["Cache-Control"] = "no-store"
    async with factory() as session:
        user = await session.get(User, principal.user_id)
    assert user is not None
    return await _me(factory, user, principal.tenant_id, settings.session_idle_minutes)


@router.post("/password", response_model=Ok)
async def change_password(
    body: PasswordChangeIn,
    principal: CurrentPrincipal,
    request: Request,
    response: Response,
    settings: SettingsDep,
    factory: Factory,
) -> Ok:
    if problem := password_problem(body.new):
        raise ApiError(
            422, "weak_password", problem, {"fields": [{"field": "new", "message": problem}]}
        )
    async with factory() as session, session.begin():
        user = await session.get(User, principal.user_id)
        if user is None or not verify_password(body.current, user.password_hash):
            raise ApiError(400, "wrong_password", "The current password is wrong.")
        user.password_hash = hash_password(body.new)
    await auth_service.revoke_user(factory, principal.user_id)  # every other browser signs out
    issued = await auth_service.issue(
        factory,
        settings,
        user,
        family=None,
        acting_tenant_id=principal.tenant_id if principal.platform_role else None,
        ip=_ip(request),
    )
    set_session_cookies(response, request, settings, issued)
    await audit.by(factory, principal, "auth.password_changed", target=principal.email)
    return Ok()


@router.post("/invitations/{token}/accept", response_model=MeOut)
async def accept_invitation(
    token: str,
    body: InviteAcceptIn,
    request: Request,
    response: Response,
    settings: SettingsDep,
    factory: Factory,
    _: Public,
) -> MeOut:
    if problem := password_problem(body.password):
        raise ApiError(
            422, "weak_password", problem, {"fields": [{"field": "password", "message": problem}]}
        )
    async with factory() as session, session.begin():
        try:
            invite = await auth_service.use_one_time(session, token, "invite")
        except auth_service.AuthError as exc:
            raise _raise(exc) from exc
        if await session.scalar(select(User.id).where(User.email == invite.email)):
            raise ApiError(409, "email_taken", "This e-mail already has an account. Sign in.")
        user = User(
            email=invite.email,
            name=body.name.strip(),
            role=invite.role,
            scope="tenant" if invite.tenant_id else "platform",
            tenant_id=invite.tenant_id,
            password_hash=hash_password(body.password),
        )
        session.add(user)
        if invite.tenant_id and invite.role == "tenant_owner":
            tenant = await session.get(Tenant, invite.tenant_id)
            if tenant is not None and tenant.status == "onboarding":
                tenant.status = "active"
    await audit.record(
        factory,
        user_id=user.id,
        email=user.email,
        action="auth.invitation_accepted",
        tenant_id=user.tenant_id,
        target=user.email,
        ip=_ip(request),
    )
    issued = await auth_service.issue(factory, settings, user, family=None, ip=_ip(request))
    set_session_cookies(response, request, settings, issued)
    return await _me(factory, user, None, settings.session_idle_minutes)


@router.post("/password-reset", response_model=Ok)
async def request_reset(
    body: ResetRequestIn,
    request: Request,
    settings: SettingsDep,
    factory: Factory,
    redis: RedisDep,
    _: Public,
) -> Ok:
    """Always answers ok, so it cannot be used to find out which e-mails have accounts."""
    from app.core import ratelimit

    if not await ratelimit.hit(redis, f"reset:ip:{_ip(request)}", 5, 3600):
        raise ApiError(429, "rate_limited", "Too many requests. Try again later.")
    email = body.email.strip().lower()
    async with factory() as session:
        user = await session.scalar(select(User).where(User.email == email, User.active.is_(True)))
    if user is not None:
        token, _exp = await auth_service.create_one_time(
            factory, kind="password_reset", email=email, minutes=auth_service.RESET_MINUTES
        )
        link = f"{settings.dashboard_base_url.rstrip('/')}/reset-password?token={token}"
        await mail.send(email, "Reset your password", f"Open this link within an hour: {link}")
    return Ok()


@router.post("/password-reset/confirm", response_model=Ok)
async def confirm_reset(body: ResetConfirmIn, factory: Factory, _: Public) -> Ok:
    if problem := password_problem(body.password):
        raise ApiError(
            422, "weak_password", problem, {"fields": [{"field": "password", "message": problem}]}
        )
    async with factory() as session, session.begin():
        try:
            row = await auth_service.use_one_time(session, body.token, "password_reset")
        except auth_service.AuthError as exc:
            raise _raise(exc) from exc
        user = await session.scalar(select(User).where(User.email == row.email))
        if user is None:
            raise ApiError(400, "invalid_token", "This link is invalid or has expired.")
        user.password_hash = hash_password(body.password)
        user.failed_logins, user.locked_until = 0, None
        user_id, email, tenant_id = user.id, user.email, user.tenant_id
    await auth_service.revoke_user(factory, user_id)
    await audit.record(
        factory,
        user_id=user_id,
        email=email,
        action="auth.password_reset",
        tenant_id=tenant_id,
        target=email,
    )
    return Ok()


# ---------- two-step sign-in (your own account; app/core/totp.py) ----------


class TwoFactorSetupIn(BaseModel):
    password: str = Field(max_length=200)


class TwoFactorSetupOut(BaseModel):
    secret: str  # typed into the app when the QR code cannot be scanned
    uri: str  # otpauth:// link, shown as a QR code


class TwoFactorCodeIn(BaseModel):
    code: str = Field(max_length=12)


class TwoFactorOffIn(BaseModel):
    password: str = Field(max_length=200)
    code: str = Field(max_length=12)


async def _own_user(factory: Factory, principal: Principal, password: str | None) -> User:
    async with factory() as session:
        user = await session.get(User, principal.user_id)
    if user is None:
        raise ApiError(401, "unauthenticated", "Sign in to continue.")
    if password is not None and not verify_password(password, user.password_hash):
        raise ApiError(400, "wrong_password", "The password is wrong.")
    return user


@router.post("/two-factor/setup", response_model=TwoFactorSetupOut)
async def two_factor_setup(
    body: TwoFactorSetupIn,
    principal: CurrentPrincipal,
    factory: Factory,
    response: Response,
    settings: SettingsDep,
) -> TwoFactorSetupOut:
    """Start set-up: a new secret, kept as pending until the first code confirms it. Asks for
    the password so a browser left open cannot switch it on for someone else."""
    response.headers["Cache-Control"] = "no-store"
    user = await _own_user(factory, principal, body.password)
    if auth_service.two_factor_on(user):
        raise ApiError(409, "two_factor_on", "Two-step sign-in is already on.")
    secret = totp.new_secret()
    async with factory() as session, session.begin():
        row = await session.get(User, user.id)
        assert row is not None
        row.totp_secret = auth_service.store_totp(settings, secret, pending=True)
    return TwoFactorSetupOut(secret=secret, uri=totp.uri(secret, user.email))


@router.post("/two-factor/enable", response_model=Ok)
async def two_factor_enable(
    body: TwoFactorCodeIn, principal: CurrentPrincipal, factory: Factory, settings: SettingsDep
) -> Ok:
    """The first code from the app: two-step sign-in is on from the next sign-in."""
    async with factory() as session, session.begin():
        user = await session.get(User, principal.user_id)
        pending = (user.totp_secret or "") if user else ""
        if user is None or not pending.startswith(totp.PENDING):
            raise ApiError(409, "no_setup", "Start the set-up first.")
        secret = auth_service.totp_secret(settings, user)
        step = totp.verify(secret, body.code)
        if step is None:
            raise ApiError(400, "invalid_code", "That code is wrong or has expired.")
        user.totp_secret = auth_service.store_totp(settings, secret, pending=False)
        user.totp_last_step = step
    await audit.by(factory, principal, "auth.two_factor_on", target=principal.email)
    return Ok()


@router.post("/two-factor/disable", response_model=Ok)
async def two_factor_disable(
    body: TwoFactorOffIn, principal: CurrentPrincipal, factory: Factory, settings: SettingsDep
) -> Ok:
    """Switch it off: needs the password and a current code."""
    user = await _own_user(factory, principal, body.password)
    if not auth_service.two_factor_on(user):
        raise ApiError(409, "two_factor_off", "Two-step sign-in is not on.")
    secret = auth_service.totp_secret(settings, user)
    if totp.verify(secret, body.code, after_step=user.totp_last_step or -1) is None:
        raise ApiError(400, "invalid_code", "That code is wrong or has expired.")
    async with factory() as session, session.begin():
        row = await session.get(User, user.id)
        assert row is not None
        row.totp_secret, row.totp_last_step = None, None
    await audit.by(factory, principal, "auth.two_factor_off", target=principal.email)
    return Ok()
