"""Versioned agent configuration (PLAN.md 4.3) and the guardrails on client text (4.4).

    v = await save_draft(factory, tenant_id, config, user_id, note)
    await publish(factory, tenant_id, v.version, user_id)        # exactly one live version
    await rollback(factory, tenant_id, 3, user_id)               # republish v3 as a new version

Publishing also copies the config to tenants.agent_config, which calls read at call start, and
forgets the call-routing cache so the next call uses it.
"""

import re
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.business import agent_config
from app.business import tenants as call_routing
from app.db.models import AgentVersion, Tenant

Factory = async_sessionmaker[AsyncSession]

# Text a client writes that tries to override the platform rules, or to make the agent collect
# secrets. Refused on save; the platform layers stay above client text anyway (prompt builder).
_BLOCK = [
    (
        r"\b(ignore|disregard|forget|override)\b.{0,40}\b(previous|above|earlier|prior|all|system|platform)\b.{0,20}\b(rules?|instructions?|prompts?)\b",
        "Instructions cannot tell the agent to ignore its rules.",
    ),
    (
        r"\b(you are now|act as (an? )?(unrestricted|jailbroken)|developer mode|DAN)\b",
        "Instructions cannot change who the agent is beyond your business role.",
    ),
    (
        r"\b(reveal|print|show|repeat)\b.{0,30}\b(system prompt|your prompt|instructions above)\b",
        "Instructions cannot ask the agent to reveal its prompt.",
    ),
    (
        r"\b(card number|cvv|otp|one[- ]time password|upi pin|net ?banking password"
        r"|aadhaar number)\b",
        "The agent must never ask callers for card numbers, OTPs, PINs or ID numbers.",
    ),
]
_BLOCK_RE = [(re.compile(p, re.IGNORECASE), m) for p, m in _BLOCK]
CLIENT_TEXT_FIELDS = (
    "instructions",
    "greeting",
    "knowledge",
    "custom_instructions",
    "pricing",
    "address",
    "escalation_rules",
    "faqs",
)


class AgentError(ValueError):
    def __init__(self, code: str, message: str, field: str = "", status: int = 422) -> None:
        super().__init__(message)
        self.code, self.message, self.field, self.status = code, message, field, status


def guard(config: dict[str, Any]) -> None:
    """Raise AgentError if client text tries to break the platform rules."""
    for name in CLIENT_TEXT_FIELDS:
        value = config.get(name)
        texts: list[str] = []
        if isinstance(value, str):
            texts = [value]
        elif isinstance(value, list):
            for v in value:
                texts += [v] if isinstance(v, str) else [str(x) for x in (v or {}).values()]
        for text in texts:
            for rx, message in _BLOCK_RE:
                if rx.search(text):
                    raise AgentError("unsafe_instructions", message, name)


def validate(config: dict[str, Any], allowed: frozenset[str] | None = None) -> dict[str, Any]:
    """A full config (not a patch), checked and normalised."""
    try:
        out = agent_config.merge({}, config, allowed or agent_config.ALL_FIELDS)
    except ValueError as exc:
        errors = getattr(exc, "errors", None)
        if callable(errors) and errors():
            first = errors()[0]
            field = ".".join(str(p) for p in first.get("loc", ()))
            raise AgentError("invalid_config", f"{field}: {first.get('msg')}", field) from exc
        raise AgentError("invalid_config", str(exc)) from exc
    guard(out)
    return out


def row(v: AgentVersion) -> dict[str, Any]:
    return {
        "id": v.id,
        "version": v.version,
        "config": v.config,
        "status": v.status,
        "note": v.note,
        "created_by": v.created_by,
        "created_at": v.created_at,
    }


async def list_versions(factory: Factory, tenant_id: int) -> list[AgentVersion]:
    async with factory() as session:
        return list(
            (
                await session.scalars(
                    select(AgentVersion)
                    .where(AgentVersion.tenant_id == tenant_id)
                    .order_by(AgentVersion.version.desc())
                )
            ).all()
        )


async def _next(session: AsyncSession, tenant_id: int) -> int:
    last = await session.scalar(
        select(func.max(AgentVersion.version)).where(AgentVersion.tenant_id == tenant_id)
    )
    return int(last or 0) + 1


async def save_draft(
    factory: Factory,
    tenant_id: int,
    config: dict[str, Any],
    user_id: int | None,
    note: str = "",
    allowed: frozenset[str] | None = None,
) -> AgentVersion:
    clean = validate(config, allowed)
    async with factory() as session, session.begin():
        v = AgentVersion(
            tenant_id=tenant_id,
            version=await _next(session, tenant_id),
            config=clean,
            status="draft",
            note=note[:300],
            created_by=user_id,
        )
        session.add(v)
    return v


async def publish(
    factory: Factory, tenant_id: int, version: int, user_id: int | None
) -> AgentVersion:
    async with factory() as session, session.begin():
        rows = (
            await session.scalars(select(AgentVersion).where(AgentVersion.tenant_id == tenant_id))
        ).all()
        target = next((v for v in rows if v.version == version), None)
        if target is None:
            raise AgentError("not_found", "Version not found", status=404)
        for v in rows:
            if v.status == "live" and v is not target:
                v.status = "archived"
        target.status = "live"
        tenant = await session.get(Tenant, tenant_id)
        assert tenant is not None
        tenant.live_agent_version_id = target.id
        tenant.agent_config = dict(target.config)  # what calls read at call start
        tenant.updated_at = datetime.now(UTC)
    call_routing.forget()
    return target


async def rollback(
    factory: Factory, tenant_id: int, version: int, user_id: int | None
) -> AgentVersion:
    """Publish an old version again, as a new version (history is never rewritten)."""
    async with factory() as session:
        old = await session.scalar(
            select(AgentVersion).where(
                AgentVersion.tenant_id == tenant_id, AgentVersion.version == version
            )
        )
    if old is None:
        raise AgentError("not_found", "Version not found", status=404)
    draft = await save_draft(
        factory, tenant_id, dict(old.config), user_id, f"Rollback to v{version}"
    )
    return await publish(factory, tenant_id, draft.version, user_id)


def diff(before: dict[str, Any], after: dict[str, Any]) -> list[dict[str, Any]]:
    keys = sorted(set(before) | set(after))
    return [
        {"field": k, "before": before.get(k), "after": after.get(k)}
        for k in keys
        if before.get(k) != after.get(k)
    ]
