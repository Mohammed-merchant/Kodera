"""Audit log: who changed what. Called by every route that changes something."""

from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.db.models import AuditLog


async def record(
    factory: async_sessionmaker[AsyncSession],
    *,
    user_id: int | None,
    email: str,
    action: str,
    tenant_id: int | None = None,
    target: str = "",
    data: dict[str, Any] | None = None,
    impersonator: int | None = None,
    ip: str = "",
) -> None:
    async with factory() as session, session.begin():
        session.add(
            AuditLog(
                tenant_id=tenant_id,
                user_id=user_id,
                user_email=email,
                impersonating_user_id=impersonator,
                action=action,
                target=target[:120],
                data=data or {},
                ip=ip[:64],
            )
        )


async def by(
    factory: async_sessionmaker[AsyncSession], principal: Any, action: str, **kw: Any
) -> None:
    """Record an action of the signed-in Principal (impersonation noted automatically)."""
    await record(
        factory,
        user_id=principal.user_id,
        email=principal.email,
        action=action,
        impersonator=principal.user_id if principal.impersonating else None,
        tenant_id=kw.pop("tenant_id", principal.tenant_id),
        **kw,
    )


# ---------- access log (HIPAA 164.312(b) audit controls) ----------

# Opening the same thing again within this window is one entry, not one per page refresh.
VIEW_WINDOW_SECONDS = 300
_recent: dict[tuple[int, str, str], float] = {}


def client_ip(request: Any) -> str:
    client = getattr(request, "client", None)
    return client.host if client else ""


async def viewed(
    factory: async_sessionmaker[AsyncSession],
    principal: Any,
    request: Any,
    action: str,
    target: str,
    **kw: Any,
) -> None:
    """Someone looked at patient data (a call and its transcript, a recording, a patient, an
    appointment, an export). Kept with who, when, from where, and whether a platform user was
    viewing as the client."""
    import time

    now = time.monotonic()
    key = (int(principal.user_id), action, target)
    if now - _recent.get(key, -VIEW_WINDOW_SECONDS - 1) < VIEW_WINDOW_SECONDS:
        return
    _recent[key] = now
    if len(_recent) > 10_000:  # forget the oldest half
        for k in sorted(_recent, key=_recent.__getitem__)[:5_000]:
            _recent.pop(k, None)
    await by(factory, principal, action, target=target, ip=client_ip(request), **kw)
