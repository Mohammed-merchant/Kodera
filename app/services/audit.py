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
