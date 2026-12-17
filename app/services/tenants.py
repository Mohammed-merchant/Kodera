"""Creating and changing tenants (clients)."""

import re
from typing import Any

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.business import tenants as call_routing
from app.db.models import AgentVersion, Plan, Tenant

Factory = async_sessionmaker[AsyncSession]
INDUSTRIES = (
    "clinic",
    "dental",
    "real_estate",
    "restaurant",
    "salon",
    "education",
    "hotel",
    "insurance",
    "ecommerce",
    "automotive",
    "legal",
    "other",
)


class TenantError(ValueError):
    def __init__(self, code: str, message: str, status: int = 422) -> None:
        super().__init__(message)
        self.code, self.message, self.status = code, message, status


def slugify(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:40] or "client"


async def create(factory: Factory, data: dict[str, Any], created_by: int | None) -> Tenant:
    if data["industry"] not in INDUSTRIES:
        raise TenantError("unknown_industry", f"Unknown industry '{data['industry']}'.")
    async with factory() as session:
        if await session.get(Plan, data["plan_key"]) is None:
            raise TenantError("unknown_plan", f"Unknown plan '{data['plan_key']}'.")
        slug = data.get("slug") or slugify(data["name"])
        base, n = slug, 2
        while await session.scalar(select(Tenant.id).where(Tenant.slug == slug)):
            if data.get("slug"):
                raise TenantError("slug_taken", "That short id is taken.", 409)
            slug, n = f"{base}-{n}", n + 1
        config = {"business_name": data["name"]}
        tenant = Tenant(
            name=data["name"].strip(),
            slug=slug,
            industry=data["industry"],
            timezone=data.get("timezone") or "Asia/Kolkata",
            plan_key=data["plan_key"],
            contact_email=data.get("contact_email", "").strip(),
            status="onboarding",
            agent_config=config,
        )
        session.add(tenant)
        try:
            await session.flush()
        except IntegrityError as exc:
            raise TenantError("slug_taken", "That short id is taken.", 409) from exc
        # Version 1 of the agent, live from the start (edited in Agent settings, Phase 6).
        version = AgentVersion(
            tenant_id=tenant.id,
            version=1,
            config=config,
            status="live",
            created_by=created_by,
            note="Created with the client",
        )
        session.add(version)
        await session.flush()
        tenant.live_agent_version_id = version.id
        await session.commit()
        await session.refresh(tenant)
    call_routing.forget()
    return tenant
