"""Dependencies shared by every /api/v1 route: database, who is calling, what they may do, which
tenant they act on, paging.

    @router.get("/calls")
    async def calls(scope: Scope, page: PageDep, _: Annotated[None, require("calls:read")]): ...

Rules:
- every route declares exactly one permission with `require(...)` (checked by a test);
- every /tenant route takes `Scope`, which also turns on Postgres row-level security for the
  rest of the request (app/db/rls.py).
"""

import hmac
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Annotated, Any

from fastapi import Depends, Query, Request
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.api.v1.errors import ApiError
from app.core.config import Settings, get_settings
from app.core.permissions import IMPERSONATION_ROLE, allowed
from app.core.tokens import read_access_token
from app.db.models import Tenant, User
from app.db.rls import rls_tenant

ACCESS_COOKIE = "kd_access"
REFRESH_COOKIE = "kd_refresh"
CSRF_COOKIE = "kd_csrf"
CSRF_HEADER = "x-csrf-token"
SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}

SettingsDep = Annotated[Settings, Depends(get_settings)]


def get_factory(request: Request) -> async_sessionmaker[AsyncSession]:
    factory: async_sessionmaker[AsyncSession] = request.app.state.session_factory
    return factory


def get_redis(request: Request) -> Any:
    return request.app.state.redis


Factory = Annotated[async_sessionmaker[AsyncSession], Depends(get_factory)]
RedisDep = Annotated[Any, Depends(get_redis)]


def check_csrf(request: Request) -> None:
    """Double-submit: a request that changes something must echo the kd_csrf cookie in the
    X-CSRF-Token header. Another site can make the browser send our cookies, but cannot read
    them, so it cannot set the header."""
    if request.method in SAFE_METHODS:
        return
    cookie = request.cookies.get(CSRF_COOKIE, "")
    header = request.headers.get(CSRF_HEADER, "")
    if not cookie or not hmac.compare_digest(cookie, header):
        raise ApiError(403, "csrf_failed", "Missing or wrong CSRF token. Reload the page.")


@dataclass(frozen=True)
class Principal:
    """The signed-in person, as this request sees them."""

    user_id: int
    email: str
    name: str
    role: str  # the role permissions are checked against (a tenant role while impersonating)
    tenant_id: int | None  # the tenant this request acts on
    platform_role: str | None  # super_admin / support (also while impersonating)

    @property
    def impersonating(self) -> bool:
        return self.platform_role is not None and self.tenant_id is not None

    def can(self, permission: str) -> bool:
        return allowed(self.role, permission)


async def current_principal(request: Request, settings: SettingsDep, factory: Factory) -> Principal:
    token = request.cookies.get(ACCESS_COOKIE) or _bearer(request)
    claims = read_access_token(settings, token) if token else None
    if claims is None:
        raise ApiError(401, "unauthenticated", "Sign in to continue.")
    if token and request.cookies.get(ACCESS_COOKIE) == token:
        check_csrf(request)
    async with factory() as session:
        user = await session.get(User, claims.user_id)
        if user is None or not user.active:
            raise ApiError(401, "unauthenticated", "This account is no longer active.")
        tenant_id = user.tenant_id if user.scope == "tenant" else claims.tenant_id
        if tenant_id is not None:
            tenant = await session.get(Tenant, tenant_id)
            if tenant is None:
                raise ApiError(401, "unauthenticated", "This client no longer exists.")
            if tenant.status == "suspended" and user.scope == "tenant":
                raise ApiError(403, "tenant_suspended", "This account is suspended.")
    if user.scope == "platform":
        role = IMPERSONATION_ROLE[user.role] if tenant_id is not None else user.role
        return Principal(user.id, user.email, user.name, role, tenant_id, user.role)
    return Principal(user.id, user.email, user.name, user.role, tenant_id, None)


def _bearer(request: Request) -> str:
    """Authorization: Bearer <access token>, for scripts and the API docs."""
    auth = request.headers.get("authorization", "")
    return auth[7:].strip() if auth.lower().startswith("bearer ") else ""


CurrentPrincipal = Annotated[Principal, Depends(current_principal)]


def require(permission: str) -> Any:
    """Route dependency: the caller must hold `permission`. Returns the Principal."""

    async def dep(principal: CurrentPrincipal) -> Principal:
        if not principal.can(permission):
            raise ApiError(403, "forbidden", "Your role does not allow this.")
        return principal

    dep.permission = permission  # type: ignore[attr-defined]  # read by the route test
    return Depends(dep)


@dataclass(frozen=True)
class TenantScope:
    """The tenant a /tenant request works on. Repositories take it so that no tenant query can
    be written without one."""

    tenant_id: int
    principal: Principal


async def tenant_scope(principal: CurrentPrincipal) -> TenantScope:
    if principal.tenant_id is None:
        raise ApiError(
            403, "no_tenant", "Open a client first (super admins: use 'view as client')."
        )
    # Postgres row-level security for every transaction of this request.
    rls_tenant.set(principal.tenant_id)
    return TenantScope(principal.tenant_id, principal)


Scope = Annotated[TenantScope, Depends(tenant_scope)]


@dataclass(frozen=True)
class Page:
    page: int
    page_size: int
    sort: str

    @property
    def offset(self) -> int:
        return (self.page - 1) * self.page_size


def paging(default_sort: str) -> Callable[..., Page]:
    def dep(
        page: Annotated[int, Query(ge=1, le=100_000)] = 1,
        page_size: Annotated[int, Query(ge=1, le=100)] = 25,
        sort: Annotated[str, Query(max_length=40)] = default_sort,
    ) -> Page:
        return Page(page, page_size, sort)

    return dep


def utcnow() -> datetime:
    return datetime.now(UTC)
