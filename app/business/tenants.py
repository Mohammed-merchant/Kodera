"""Which client (tenant) a call belongs to, and the tenant of the code running right now.

    tenant = await for_call(factory, called_number="+91 80 1234 5678", hint="")
    token = current_tenant.set(tenant.id)        # every booking query below uses it

`current_tenant` is a context variable: run_call sets it once at the start of the call, and every
task the call starts (the LLM tools, the booking backends) inherits it. Code that never sets it
works on tenant 1, the original single-clinic install, so the old behaviour is unchanged.

Looking up a call's tenant never delays the greeting by more than LOOKUP_TIMEOUT: the number map
is cached in memory, and if the database is slow the call runs as tenant 1.
"""

import asyncio
import re
import time
from contextvars import ContextVar
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.logging import get_logger
from app.db.models import DEFAULT_TENANT_ID, Contact, PhoneNumber, Tenant

log = get_logger(__name__)
Factory = async_sessionmaker[AsyncSession]

current_tenant: ContextVar[int] = ContextVar("current_tenant", default=DEFAULT_TENANT_ID)

CACHE_SECONDS = 15.0
LOOKUP_TIMEOUT = 0.5


@dataclass(frozen=True)
class CallTenant:
    id: int
    slug: str
    name: str
    status: str
    agent_config: dict[str, Any] = field(default_factory=dict)
    industry: str = "clinic"
    agent_status: str = "live"  # "paused": the agent only takes messages
    live_version_id: int | None = None


DEFAULT = CallTenant(DEFAULT_TENANT_ID, "default", "", "active")


def digits(number: str) -> str:
    """Phone numbers are compared by their last 10 digits: carriers send the same number as
    +918012345678, 08012345678 or 8012345678."""
    return re.sub(r"\D", "", number or "")


def number_key(number: str) -> str:
    d = digits(number)
    return d[-10:] if len(d) >= 10 else d


_cache: tuple[float, dict[str, CallTenant], dict[str, CallTenant], CallTenant] | None = None


def forget() -> None:
    """Call after a tenant, its numbers or its agent config changed (the next call reloads)."""
    global _cache, _layers
    _cache = None
    _layers = None
    _knowledge.clear()


_layers: tuple[float, Any] | None = None
_knowledge: dict[int, tuple[float, str]] = {}


async def prompt_layers(factory: Factory) -> Any:
    """The published base prompt and industry templates (app/services/prompt_builder.Layers)."""
    global _layers
    from app.db.models import BasePromptVersion, IndustryTemplateVersion
    from app.services.prompt_builder import Layers

    if _layers and time.monotonic() - _layers[0] < CACHE_SECONDS:
        return _layers[1]
    try:
        async with asyncio.timeout(LOOKUP_TIMEOUT):
            async with factory() as session:
                base = await session.scalar(
                    select(BasePromptVersion.body).where(BasePromptVersion.status == "published")
                )
                published = IndustryTemplateVersion.status == "published"
                query = select(IndustryTemplateVersion).where(published)
                versions = (await session.scalars(query)).all()
    except Exception as exc:
        log.warning("prompt_layers_unavailable", error=type(exc).__name__)
        return Layers()
    layers = Layers(base=base, templates={
        v.template_key: {"role_prompt": v.role_prompt, "default_greeting": v.default_greeting,
                         "default_actions": v.default_actions, "guard_rules": v.guard_rules,
                         "stt_hints": v.stt_hints, "sample_instructions": v.sample_instructions}
        for v in versions
    })  # fmt: skip
    _layers = (time.monotonic(), layers)
    return layers


async def knowledge_text(factory: Factory, tenant_id: int) -> str:
    """The client's knowledge files as plain text (ready ones), cached for a minute."""
    from app.db.models import KnowledgeFile

    hit = _knowledge.get(tenant_id)
    if hit and time.monotonic() - hit[0] < 60:
        return hit[1]
    try:
        async with asyncio.timeout(LOOKUP_TIMEOUT):
            async with factory() as session:
                query = (
                    select(KnowledgeFile)
                    .where(KnowledgeFile.tenant_id == tenant_id, KnowledgeFile.status == "ready")
                    .order_by(KnowledgeFile.id)
                )
                rows = (await session.scalars(query)).all()
    except Exception:
        return hit[1] if hit else ""
    text = "\n\n".join(
        f"[{k.filename}]\n{k.extracted_text.strip()}" for k in rows if k.extracted_text.strip()
    )
    _knowledge[tenant_id] = (time.monotonic(), text)
    return text


async def _load(
    factory: Factory,
) -> tuple[dict[str, CallTenant], dict[str, CallTenant], CallTenant]:
    global _cache
    if _cache and time.monotonic() - _cache[0] < CACHE_SECONDS:
        return _cache[1], _cache[2], _cache[3]
    async with factory() as session:
        rows = (await session.scalars(select(Tenant))).all()
        nums = (
            await session.scalars(select(PhoneNumber).where(PhoneNumber.tenant_id.is_not(None)))
        ).all()
    by_id = {
        t.id: CallTenant(
            t.id,
            t.slug,
            t.name,
            t.status,
            dict(t.agent_config or {}),
            t.industry,
            t.agent_status,
            t.live_agent_version_id,
        )
        for t in rows
    }
    by_number = {number_key(n.number): by_id[n.tenant_id] for n in nums if n.tenant_id in by_id}
    by_slug = {t.slug: t for t in by_id.values()}
    default = by_id.get(DEFAULT_TENANT_ID, DEFAULT)
    _cache = (time.monotonic(), by_number, by_slug, default)
    return by_number, by_slug, default


async def for_call(factory: Factory, called_number: str = "", hint: str = "") -> CallTenant:
    """The tenant of an incoming call: by the `tenant` parameter of the stream URL (a slug), else
    by the number that was called, else tenant 1."""
    try:
        by_number, by_slug, default = await asyncio.wait_for(_load(factory), LOOKUP_TIMEOUT)
    except Exception as exc:
        log.warning("tenant_lookup_failed", error=type(exc).__name__)
        return DEFAULT
    if hint and hint in by_slug:
        return by_slug[hint]
    key = number_key(called_number)
    return by_number.get(key, default) if key else default


async def note_caller(
    factory: Factory,
    tenant_id: int,
    *,
    phone: str,
    call_id: int | None,
    name: str = "",
    booked: bool = False,
    at: datetime | None = None,
    note: str = "",
) -> None:
    """Every caller becomes (or updates) a lead of the tenant. A booking moves a new lead to
    "converted"; a status staff already set is never overwritten."""
    phone = (phone or "").strip()[:32]
    if not digits(phone):
        return
    when = at or datetime.now(UTC)
    for _ in range(2):  # a second try if a parallel call created the row a moment ago
        async with factory() as session:
            lead = await session.scalar(
                select(Contact).where(Contact.tenant_id == tenant_id, Contact.phone == phone)
            )
            if lead is None:
                lead = Contact(tenant_id=tenant_id, phone=phone, source="call", call_count=0)
                session.add(lead)
            lead.call_count = (lead.call_count or 0) + 1
            lead.last_call_id = call_id
            lead.last_contact_at = when
            if name and not lead.name:
                lead.name = name.strip()[:100]
            if booked and lead.status in ("new", "contacted", None):
                lead.status = "converted"
            if note:  # messages and lead details the agent took on this call
                lead.notes = ((lead.notes or "").rstrip() + "\n" + note).strip()[-4000:]
            try:
                await session.commit()
                return
            except IntegrityError:
                await session.rollback()
    log.warning("lead_save_failed", tenant_id=tenant_id)
