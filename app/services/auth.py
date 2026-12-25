"""Sign-in, token rotation, invitations and password resets.

Sessions: an access token (JWT, 15 min) plus a refresh token (opaque, 14 days). Each refresh
replaces the refresh token; presenting a replaced token again means it was copied, so the whole
family (every token descended from that sign-in) is revoked.

Brute force: per IP, 10 failures per 15 minutes; per account, 5 failures lock it for 15 minutes,
doubling with each further lock (max 24 h).
"""

import secrets
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core import crypto, ratelimit, totp
from app.core.config import Settings
from app.core.passwords import burn_time, hash_password, needs_rehash, verify_password
from app.core.tokens import make_access_token, new_opaque_token, token_hash
from app.db.models import OneTimeToken, RefreshToken, Tenant, User

Factory = async_sessionmaker[AsyncSession]
IP_LIMIT, IP_WINDOW = 10, 15 * 60
ACCOUNT_LIMIT = 5
LOCK_MINUTES = 15
INVITE_DAYS = 7
RESET_MINUTES = 60
REFRESH_GRACE_SECONDS = 30


def idle_expired(settings: Settings, token: RefreshToken) -> bool:
    """The session was not renewed for longer than an active browser ever leaves it: the
    access token's life plus the idle limit (the browser renews while someone uses it)."""
    if not settings.session_idle_minutes:
        return False
    limit = settings.access_token_minutes + settings.session_idle_minutes
    return _aware(token.created_at) < _now() - timedelta(minutes=limit)  # type: ignore[operator]


def totp_secret(settings: Settings, user: User) -> str:
    """The user's two-step secret, readable (stored encrypted; "pending:" stripped)."""
    stored = (user.totp_secret or "").removeprefix(totp.PENDING)
    return crypto.decrypt_text(settings, stored)


def store_totp(settings: Settings, secret: str, *, pending: bool) -> str:
    """What goes into users.totp_secret: the secret encrypted, "pending:" during set-up."""
    return (totp.PENDING if pending else "") + crypto.encrypt_text(settings, secret)


def two_factor_on(user: User) -> bool:
    """Two-step sign-in is set up and confirmed (not just started)."""
    return user.two_factor


class AuthError(Exception):
    def __init__(self, status: int, code: str, message: str) -> None:
        super().__init__(message)
        self.status, self.code, self.message = status, code, message


@dataclass(frozen=True)
class Issued:
    access: str
    refresh: str
    user: User
    acting_tenant_id: int | None


def _now() -> datetime:
    return datetime.now(UTC)


def _aware(dt: datetime | None) -> datetime | None:
    return dt.replace(tzinfo=UTC) if dt is not None and dt.tzinfo is None else dt


async def login(
    factory: Factory,
    redis: Any,
    settings: Settings,
    *,
    email: str,
    password: str,
    ip: str,
    user_agent: str,
    code: str = "",
) -> Issued:
    if not await ratelimit.peek(redis, f"login:ip:{ip}", IP_LIMIT):
        raise AuthError(429, "rate_limited", "Too many attempts. Try again in 15 minutes.")
    email = email.strip().lower()
    failure: AuthError | None = None
    # The failure is raised after the transaction commits: raising inside it would roll back the
    # failed-login counter and the lock.
    async with factory() as session, session.begin():
        user = await session.scalar(select(User).where(User.email == email))
        if user is None:
            burn_time(password)
            failure = AuthError(401, "invalid_credentials", "Wrong e-mail or password.")
        elif (locked := _aware(user.locked_until)) and locked > _now():
            failure = AuthError(423, "account_locked", "Too many wrong passwords. Try again later.")
        elif not verify_password(password, user.password_hash):
            user.failed_logins = (user.failed_logins or 0) + 1
            if user.failed_logins % ACCOUNT_LIMIT == 0:
                rounds = user.failed_logins // ACCOUNT_LIMIT
                user.locked_until = _now() + timedelta(
                    minutes=min(LOCK_MINUTES * 2 ** (rounds - 1), 24 * 60)
                )
            failure = AuthError(401, "invalid_credentials", "Wrong e-mail or password.")
        elif not user.active:
            failure = AuthError(403, "account_disabled", "This account is disabled.")
        elif two_factor_on(user) and not code.strip():
            # Right password: now the code (no failed attempt is counted for asking).
            failure = AuthError(
                401, "two_factor_required", "Enter the 6-digit code from your authenticator app."
            )
        elif (
            two_factor_on(user)
            and (
                step := totp.verify(
                    totp_secret(settings, user), code, after_step=user.totp_last_step or -1
                )
            )
            is None
        ):
            user.failed_logins = (user.failed_logins or 0) + 1  # wrong codes lock like passwords
            if user.failed_logins % ACCOUNT_LIMIT == 0:
                rounds = user.failed_logins // ACCOUNT_LIMIT
                user.locked_until = _now() + timedelta(
                    minutes=min(LOCK_MINUTES * 2 ** (rounds - 1), 24 * 60)
                )
            failure = AuthError(401, "invalid_code", "That code is wrong or has expired.")
        else:
            tenant = await session.get(Tenant, user.tenant_id) if user.scope == "tenant" else None
            if user.scope == "tenant" and (tenant is None or tenant.status == "suspended"):
                failure = AuthError(403, "tenant_suspended", "This account is suspended.")
            else:
                if needs_rehash(user.password_hash):
                    user.password_hash = hash_password(password)  # scrypt -> argon2id
                user.failed_logins = 0
                user.locked_until = None
                user.last_login_at = _now()
                if two_factor_on(user):
                    user.totp_last_step = step
    if failure is not None:
        if failure.code == "invalid_credentials":
            await ratelimit.hit(redis, f"login:ip:{ip}", IP_LIMIT, IP_WINDOW)
        raise failure
    assert user is not None
    await ratelimit.clear(redis, f"login:ip:{ip}")
    return await issue(factory, settings, user, family=None, ip=ip, user_agent=user_agent)


async def issue(
    factory: Factory,
    settings: Settings,
    user: User,
    *,
    family: str | None,
    acting_tenant_id: int | None = None,
    ip: str = "",
    user_agent: str = "",
) -> Issued:
    """New access + refresh token. family None starts a new sign-in."""
    refresh = new_opaque_token()
    async with factory() as session, session.begin():
        session.add(
            RefreshToken(
                token_hash=token_hash(refresh),
                user_id=user.id,
                family_id=family or secrets.token_hex(16),
                acting_tenant_id=acting_tenant_id,
                expires_at=_now() + timedelta(days=settings.refresh_token_days),
                ip=ip[:64],
                user_agent=user_agent[:200],
            )
        )
    return Issued(_access(settings, user, acting_tenant_id), refresh, user, acting_tenant_id)


def _access(settings: Settings, user: User, acting_tenant_id: int | None) -> str:
    if user.scope == "platform":
        return make_access_token(
            settings,
            user_id=user.id,
            role=user.role,
            tenant_id=acting_tenant_id,
            impersonator_role=user.role if acting_tenant_id else None,
        )
    return make_access_token(settings, user_id=user.id, role=user.role, tenant_id=user.tenant_id)


async def refresh(
    factory: Factory, settings: Settings, token: str, *, ip: str, user_agent: str
) -> Issued:
    """Rotate: the presented token is used up and replaced by a new one in the same family."""
    h = token_hash(token)
    async with factory() as session, session.begin():
        row = await session.get(RefreshToken, h)
        if row is None:
            raise AuthError(401, "unauthenticated", "Sign in again.")
        reused_family = None
        if row.revoked_at is not None:
            just_rotated = row.replaced_by and _aware(row.revoked_at) > _now() - timedelta(  # type: ignore[operator]
                seconds=REFRESH_GRACE_SECONDS
            )
            if just_rotated:
                # Two tabs refreshed at once: the other one already holds the new token.
                raise AuthError(409, "refresh_in_progress", "Already refreshed; retry the request.")
            reused_family = row.family_id
    if reused_family is not None:
        # A used-up token came back: someone has a copy. End every session of the family.
        # (Outside the transaction above, so this is committed before the error is raised.)
        async with factory() as session, session.begin():
            await session.execute(
                update(RefreshToken)
                .where(RefreshToken.family_id == reused_family, RefreshToken.revoked_at.is_(None))
                .values(revoked_at=_now())
            )
        raise AuthError(401, "token_reused", "Session ended for safety. Sign in again.")
    async with factory() as session, session.begin():
        row = await session.get(RefreshToken, h)
        assert row is not None
        if _aware(row.expires_at) < _now():  # type: ignore[operator]
            raise AuthError(401, "unauthenticated", "Session expired. Sign in again.")
        if idle_expired(settings, row):
            row.revoked_at = _now()
            idle = True
        else:
            idle = False
    if idle:  # committed above (the token is used up) before the error is raised
        raise AuthError(401, "session_idle", "You were signed out after a while without activity.")
    async with factory() as session, session.begin():
        row = await session.get(RefreshToken, h)
        assert row is not None
        user = await session.get(User, row.user_id)
        if user is None or not user.active:
            raise AuthError(401, "unauthenticated", "This account is no longer active.")
        family, acting = row.family_id, row.acting_tenant_id
        new = new_opaque_token()
        row.revoked_at = _now()
        row.replaced_by = token_hash(new)
        session.add(
            RefreshToken(
                token_hash=token_hash(new),
                user_id=user.id,
                family_id=family,
                acting_tenant_id=acting,
                expires_at=row.expires_at,
                ip=ip[:64],
                user_agent=user_agent[:200],
            )
        )
    return Issued(_access(settings, user, acting), new, user, acting)


async def revoke(factory: Factory, token: str | None) -> None:
    if not token:
        return
    async with factory() as session, session.begin():
        row = await session.get(RefreshToken, token_hash(token))
        if row is not None:
            await session.execute(
                update(RefreshToken)
                .where(RefreshToken.family_id == row.family_id, RefreshToken.revoked_at.is_(None))
                .values(revoked_at=_now())
            )


async def revoke_user(factory: Factory, user_id: int) -> None:
    """Sign a user out everywhere (disabled, password changed)."""
    async with factory() as session, session.begin():
        await session.execute(
            update(RefreshToken)
            .where(RefreshToken.user_id == user_id, RefreshToken.revoked_at.is_(None))
            .values(revoked_at=_now())
        )


# ---------- invitations and password resets ----------


async def create_one_time(
    factory: Factory,
    *,
    kind: str,
    email: str,
    tenant_id: int | None = None,
    role: str = "",
    created_by: int | None = None,
    minutes: int,
) -> tuple[str, datetime]:
    token = new_opaque_token()
    expires = _now() + timedelta(minutes=minutes)
    async with factory() as session, session.begin():
        session.add(
            OneTimeToken(
                token_hash=token_hash(token),
                kind=kind,
                email=email,
                tenant_id=tenant_id,
                role=role,
                created_by=created_by,
                expires_at=expires,
            )
        )
    return token, expires


async def use_one_time(session: AsyncSession, token: str, kind: str) -> OneTimeToken:
    row = await session.get(OneTimeToken, token_hash(token))
    expires = _aware(row.expires_at) if row else None
    if (
        row is None
        or row.kind != kind
        or row.used_at is not None
        or not expires
        or expires < _now()
    ):
        raise AuthError(400, "invalid_token", "This link is invalid or has expired.")
    row.used_at = _now()
    return row
