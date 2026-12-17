"""Sign-in for the two dashboards, with one account per person.

    /console  super admin: our developers (users.scope = "platform")
    /app      a client's own staff (users.scope = "tenant"); developers may open it for any client

Passwords: scrypt (Python standard library), a random salt per user. Sessions: a random cookie
value; only its SHA-256 is stored (table user_sessions), so signing out or disabling a user takes
effect at once. Failed logins are rate limited per IP (same limiter as the old dashboard).

Roles
    platform  owner      everything, including the developer team
              developer  every client: create, configure the agent, manage their users
              support    read-only, may open a client's dashboard read-only
    tenant    admin      everything in their client, including its users
              manager    appointments, leads and the business profile
              viewer     read-only
"""

import hashlib
import hmac
import secrets
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Annotated

from fastapi import Depends, HTTPException, Request
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import Settings, get_settings
from app.db.models import AuditLog, Tenant, User, UserSession

COOKIE_NAME = "kodera_session"
PLATFORM_ROLES = ("owner", "developer", "support")
TENANT_ROLES = ("admin", "manager", "viewer")
MIN_PASSWORD = 10

# scrypt cost: ~50 ms per check, 16 MB of memory. Stored with the hash so it can be raised later.
_N, _R, _P = 2**14, 8, 1


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode(), salt=salt, n=_N, r=_R, p=_P, dklen=32)
    return f"scrypt${_N}${_R}${_P}${salt.hex()}${digest.hex()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        algo, n, r, p, salt, digest = stored.split("$")
        if algo != "scrypt":
            return False
        got = hashlib.scrypt(
            password.encode(), salt=bytes.fromhex(salt), n=int(n), r=int(r), p=int(p), dklen=32
        )
    except (ValueError, TypeError):
        return False
    return hmac.compare_digest(got.hex(), digest)


# A fixed hash checked when the e-mail is unknown, so a wrong e-mail takes as long as a wrong
# password (no way to find out which addresses have accounts by timing).
_DUMMY_HASH = hash_password(secrets.token_urlsafe(12))


def password_problem(password: str) -> str | None:
    if len(password) < MIN_PASSWORD:
        return f"Use at least {MIN_PASSWORD} characters."
    if len(password) > 200:
        return "Use at most 200 characters."
    kinds = sum((
        any(c.islower() for c in password), any(c.isupper() for c in password),
        any(c.isdigit() for c in password), any(not c.isalnum() for c in password),
    ))  # fmt: skip
    if kinds < 2:
        return "Mix at least two of: lower case, upper case, digits, symbols."
    return None


def _token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


async def authenticate(
    factory: async_sessionmaker[AsyncSession], email: str, password: str
) -> User | None:
    async with factory() as session:
        user = await session.scalar(select(User).where(User.email == email.strip().lower()))
    if user is None:
        verify_password(password, _DUMMY_HASH)
        return None
    return user if verify_password(password, user.password_hash) and user.active else None


async def start_session(
    factory: async_sessionmaker[AsyncSession],
    user: User,
    settings: Settings,
    *,
    ip: str,
    user_agent: str,
) -> str:
    token = secrets.token_urlsafe(32)
    now = datetime.now(UTC)
    async with factory() as session, session.begin():
        session.add(
            UserSession(
                token_hash=_token_hash(token),
                user_id=user.id,
                expires_at=now + timedelta(hours=settings.dashboard_session_hours),
                ip=ip[:64],
                user_agent=user_agent[:200],
            )
        )
        db_user = await session.get(User, user.id)
        if db_user is not None:
            db_user.last_login_at = now
        # Old expired sessions of this user are cleaned up here, so the table stays small.
        await session.execute(
            delete(UserSession).where(UserSession.user_id == user.id, UserSession.expires_at < now)
        )
    return token


async def end_session(factory: async_sessionmaker[AsyncSession], token: str | None) -> None:
    if token:
        async with factory() as session, session.begin():
            await session.execute(
                delete(UserSession).where(UserSession.token_hash == _token_hash(token))
            )


async def end_all_sessions(factory: async_sessionmaker[AsyncSession], user_id: int) -> None:
    async with factory() as session, session.begin():
        await session.execute(delete(UserSession).where(UserSession.user_id == user_id))


@dataclass(frozen=True)
class Principal:
    """The signed-in person."""

    id: int
    email: str
    name: str
    scope: str
    role: str
    tenant_id: int | None

    @property
    def is_platform(self) -> bool:
        return self.scope == "platform"

    def can(self, need: str) -> bool:
        """need: "read", "write" (data and settings) or "admin" (users)."""
        rank = {"owner": 3, "developer": 2, "admin": 2, "manager": 1}.get(self.role, 0)
        return {"read": 0, "write": 1, "admin": 2}[need] <= rank


async def _principal(request: Request) -> Principal:
    token = request.cookies.get(COOKIE_NAME)
    if not token:
        raise HTTPException(status_code=401, detail="Not signed in")
    factory = request.app.state.session_factory
    now = datetime.now(UTC)
    async with factory() as session:
        row = await session.execute(
            select(User, UserSession.expires_at)
            .join(UserSession, UserSession.user_id == User.id)
            .where(UserSession.token_hash == _token_hash(token))
        )
        found = row.first()
        if found is None:
            raise HTTPException(status_code=401, detail="Not signed in")
        user, expires = found
        if expires.tzinfo is None:  # SQLite (tests) returns naive datetimes
            expires = expires.replace(tzinfo=UTC)
        if expires < now or not user.active:
            raise HTTPException(status_code=401, detail="Session expired")
        if user.scope == "tenant":
            tenant = await session.get(Tenant, user.tenant_id)
            if tenant is None or tenant.status == "suspended":
                raise HTTPException(status_code=403, detail="This account is suspended.")
    return Principal(user.id, user.email, user.name, user.scope, user.role, user.tenant_id)


CurrentUser = Annotated[Principal, Depends(_principal)]


def require_platform(need: str = "read"):  # type: ignore[no-untyped-def]
    async def dep(user: CurrentUser) -> Principal:
        if not user.is_platform:
            raise HTTPException(status_code=403, detail="Developers only")
        if not user.can(need):
            raise HTTPException(status_code=403, detail="Your role cannot do this")
        return user

    return dep


@dataclass(frozen=True)
class TenantAccess:
    """Who is acting, on which client, with what rights. Developers act on any client (chosen with
    the X-Tenant header); their role maps to the client roles (support = viewer)."""

    user: Principal
    tenant_id: int
    role: str

    def can(self, need: str) -> bool:
        rank = {"admin": 2, "manager": 1}.get(self.role, 0)
        return {"read": 0, "write": 1, "admin": 2}[need] <= rank


def require_tenant(need: str = "read"):  # type: ignore[no-untyped-def]
    async def dep(request: Request, user: CurrentUser) -> TenantAccess:
        if user.is_platform:
            raw = request.headers.get("x-tenant", "")
            if not raw.isdigit():
                raise HTTPException(status_code=400, detail="Choose a client first")
            async with request.app.state.session_factory() as session:
                if await session.get(Tenant, int(raw)) is None:
                    raise HTTPException(status_code=404, detail="Client not found")
            role = {"owner": "admin", "developer": "admin"}.get(user.role, "viewer")
            access = TenantAccess(user, int(raw), role)
        else:
            assert user.tenant_id is not None
            access = TenantAccess(user, user.tenant_id, user.role)
        if not access.can(need):
            raise HTTPException(status_code=403, detail="Your role cannot do this")
        return access

    return dep


async def audit(
    factory: async_sessionmaker[AsyncSession],
    user: Principal,
    action: str,
    *,
    tenant_id: int | None = None,
    target: str = "",
    data: dict[str, object] | None = None,
) -> None:
    async with factory() as session, session.begin():
        session.add(
            AuditLog(
                tenant_id=tenant_id,
                user_id=user.id,
                user_email=user.email,
                action=action,
                target=target[:120],
                data=data or {},
            )
        )


def cookie_secure(request: Request, settings: Settings | None = None) -> bool:
    settings = settings or get_settings()
    return request.url.scheme == "https" or settings.app_env == "production"
