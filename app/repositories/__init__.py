"""Queries. Tenant-owned data is only reachable through functions that take a TenantScope."""

from typing import Any

from sqlalchemy import Select, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.errors import ApiError


def sorted_by(stmt: Select[Any], sort: str, allowed: dict[str, Any]) -> Select[Any]:
    """`sort` is a field name, '-' first for descending. Only fields in `allowed` work."""
    desc = sort.startswith("-")
    column = allowed.get(sort.lstrip("-"))
    if column is None:
        raise ApiError(
            422,
            "validation_error",
            f"sort: use one of {', '.join(sorted(allowed))}",
            {"fields": [{"field": "sort", "message": "unknown field"}]},
        )
    return stmt.order_by(column.desc() if desc else column.asc())


async def page_of(
    session: AsyncSession, stmt: Select[Any], offset: int, limit: int
) -> tuple[list[Any], int]:
    total = await session.scalar(select(func.count()).select_from(stmt.order_by(None).subquery()))
    rows = (await session.scalars(stmt.offset(offset).limit(limit))).all()
    return list(rows), int(total or 0)


def like(q: str) -> str:
    cleaned = q.strip().replace("\\", "").replace("%", "").replace("_", "")[:60]
    return f"%{cleaned}%"
