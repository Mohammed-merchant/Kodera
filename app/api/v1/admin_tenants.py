"""/api/v1/admin: one client in depth (users, limits, agent versions, usage, invoices) and the
live-call controls (end a call, read its transcript as it happens)."""

import json
import re
from datetime import UTC, datetime, timedelta
from typing import Annotated, Any

from fastapi import APIRouter, Request
from pydantic import BaseModel, Field
from sqlalchemy import select

from app.api.v1.deps import Factory, Principal, RedisDep, require
from app.api.v1.errors import ApiError, not_found
from app.db.models import Call, Invoice, Plan, Tenant, TenantLimits, User
from app.pipeline import control
from app.pipeline.call_recorder import keys
from app.schemas import MemberPatch, UserOut
from app.services import agents, audit, usage
from app.services import auth as auth_service

router = APIRouter(prefix="/admin", tags=["admin"])
ReadT = Annotated[Principal, require("tenants:read")]
WriteT = Annotated[Principal, require("tenants:write")]
SID = re.compile(r"^[A-Za-z0-9_-]{6,64}$")


async def _tenant(factory: Factory, tenant_id: int) -> Tenant:
    async with factory() as session:
        t = await session.get(Tenant, tenant_id)
    if t is None:
        raise not_found("Client")
    return t


def _agent_error(exc: agents.AgentError) -> ApiError:
    details = {"fields": [{"field": exc.field, "message": exc.message}]} if exc.field else {}
    return ApiError(exc.status, exc.code, exc.message, details)


# ---------- users ----------


@router.get("/tenants/{tenant_id}/users", response_model=list[UserOut])
async def tenant_users(tenant_id: int, who: ReadT, factory: Factory) -> list[UserOut]:
    await _tenant(factory, tenant_id)
    async with factory() as session:
        rows = (
            await session.scalars(select(User).where(User.tenant_id == tenant_id).order_by(User.id))
        ).all()
    return [UserOut.model_validate(u) for u in rows]


@router.patch("/tenants/{tenant_id}/users/{user_id}", response_model=UserOut)
async def update_tenant_user(
    tenant_id: int, user_id: int, body: MemberPatch, who: WriteT, factory: Factory
) -> UserOut:
    async with factory() as session:
        user = await session.scalar(
            select(User).where(User.id == user_id, User.tenant_id == tenant_id)
        )
        if user is None:
            raise not_found("User")
        for k, v in body.model_dump(exclude_none=True).items():
            setattr(user, k, v)
        await session.commit()
        await session.refresh(user)
    if body.active is False:
        await auth_service.revoke_user(factory, user_id)
    await audit.by(
        factory,
        who,
        "user.updated",
        tenant_id=tenant_id,
        target=user.email,
        data=body.model_dump(exclude_none=True),
    )
    return UserOut.model_validate(user)


# ---------- limits ----------


class LimitsIn(BaseModel):
    included_minutes: int | None = Field(None, ge=0)
    max_concurrent_calls: int | None = Field(None, ge=1, le=1000)
    soft_warning_pct: int = Field(80, ge=1, le=100)
    hard_block: bool = True


async def _limits(factory: Factory, tenant: Tenant) -> dict[str, Any]:
    async with factory() as session:
        plan = await session.get(Plan, tenant.plan_key)
        over = await session.get(TenantLimits, tenant.id)
        eff = await usage.limits_for(session, tenant)
        used = await usage.minutes_used(session, tenant.id)
    return {
        "plan": {
            "key": tenant.plan_key,
            "included_minutes": plan.included_minutes if plan else 0,
            "max_concurrent_calls": plan.max_concurrent_calls if plan else 1,
        },
        "override": {
            "included_minutes": over.included_minutes if over else None,
            "max_concurrent_calls": over.max_concurrent_calls if over else None,
            "soft_warning_pct": over.soft_warning_pct if over else 80,
            "hard_block": over.hard_block if over else True,
        },
        "effective": {
            "included_minutes": eff.included_minutes,
            "max_concurrent_calls": eff.max_concurrent_calls,
            "soft_warning_pct": eff.soft_warning_pct,
            "hard_block": eff.hard_block,
        },
        "minutes_this_month": used,
    }


@router.get("/tenants/{tenant_id}/limits")
async def get_limits(tenant_id: int, who: ReadT, factory: Factory) -> dict[str, Any]:
    return await _limits(factory, await _tenant(factory, tenant_id))


@router.put("/tenants/{tenant_id}/limits")
async def put_limits(
    tenant_id: int,
    body: LimitsIn,
    who: Annotated[Principal, require("plans:write")],
    factory: Factory,
) -> dict[str, Any]:
    tenant = await _tenant(factory, tenant_id)
    async with factory() as session, session.begin():
        row = await session.get(TenantLimits, tenant_id)
        if row is None:
            row = TenantLimits(tenant_id=tenant_id)
            session.add(row)
        for k, v in body.model_dump().items():
            setattr(row, k, v)
    await audit.by(
        factory,
        who,
        "limits.saved",
        tenant_id=tenant_id,
        target=tenant.slug,
        data=body.model_dump(),
    )
    return await _limits(factory, tenant)


# ---------- agent versions ----------


class AgentSaveIn(BaseModel):
    config: dict[str, Any]
    note: str = Field("", max_length=300)
    publish: bool = False


@router.get("/tenants/{tenant_id}/agent")
async def get_agent(tenant_id: int, who: ReadT, factory: Factory) -> dict[str, Any]:
    tenant = await _tenant(factory, tenant_id)
    rows = await agents.list_versions(factory, tenant_id)
    live = next((v for v in rows if v.id == tenant.live_agent_version_id), None)
    return {"live": agents.row(live) if live else None, "versions": [agents.row(v) for v in rows]}


@router.post("/tenants/{tenant_id}/agent", status_code=201)
async def save_agent(
    tenant_id: int, body: AgentSaveIn, who: WriteT, factory: Factory
) -> dict[str, Any]:
    await _tenant(factory, tenant_id)
    try:
        v = await agents.save_draft(factory, tenant_id, body.config, who.user_id, body.note)
        if body.publish:
            v = await agents.publish(factory, tenant_id, v.version, who.user_id)
    except agents.AgentError as exc:
        raise _agent_error(exc) from exc
    await audit.by(
        factory,
        who,
        "agent.published" if body.publish else "agent.draft_saved",
        tenant_id=tenant_id,
        target=f"v{v.version}",
    )
    return agents.row(v)


@router.post("/tenants/{tenant_id}/agent/{version}/publish")
async def publish_agent(
    tenant_id: int, version: int, who: WriteT, factory: Factory
) -> dict[str, Any]:
    try:
        v = await agents.publish(factory, tenant_id, version, who.user_id)
    except agents.AgentError as exc:
        raise _agent_error(exc) from exc
    await audit.by(factory, who, "agent.published", tenant_id=tenant_id, target=f"v{version}")
    return agents.row(v)


@router.post("/tenants/{tenant_id}/agent/{version}/rollback")
async def rollback_agent(
    tenant_id: int, version: int, who: WriteT, factory: Factory
) -> dict[str, Any]:
    try:
        v = await agents.rollback(factory, tenant_id, version, who.user_id)
    except agents.AgentError as exc:
        raise _agent_error(exc) from exc
    await audit.by(factory, who, "agent.rolled_back", tenant_id=tenant_id, target=f"v{version}")
    return agents.row(v)


# ---------- usage, invoices ----------


@router.get("/tenants/{tenant_id}/usage")
async def tenant_usage(tenant_id: int, who: ReadT, factory: Factory) -> dict[str, Any]:
    """The last six months: calls, minutes and cost."""
    await _tenant(factory, tenant_id)
    since = (usage.month_start() - timedelta(days=160)).replace(day=1)
    async with factory() as session:
        rows = (
            await session.execute(
                select(
                    Call.started_at,
                    Call.duration_seconds,
                    Call.cost_telephony,
                    Call.cost_stt,
                    Call.cost_llm,
                    Call.cost_tts,
                ).where(Call.tenant_id == tenant_id, Call.started_at >= since)
            )
        ).all()
    months: dict[str, dict[str, int]] = {}
    for started, secs, tel, stt, llm, tts in rows:
        m = (started if started.tzinfo else started.replace(tzinfo=UTC)).strftime("%Y-%m")
        b = months.setdefault(m, {"calls": 0, "seconds": 0, "cost": 0})
        b["calls"] += 1
        b["seconds"] += secs or 0
        b["cost"] += (tel or 0) + (stt or 0) + (llm or 0) + (tts or 0)
    return {
        "months": [
            {
                "month": m,
                "calls": b["calls"],
                "minutes": (b["seconds"] + 59) // 60,
                "cost": b["cost"],
            }
            for m, b in sorted(months.items())
        ]
    }


@router.get("/tenants/{tenant_id}/invoices")
async def tenant_invoices(tenant_id: int, who: ReadT, factory: Factory) -> dict[str, Any]:
    await _tenant(factory, tenant_id)
    async with factory() as session:
        rows = (
            await session.scalars(
                select(Invoice)
                .where(Invoice.tenant_id == tenant_id)
                .order_by(Invoice.period.desc())
            )
        ).all()
    return {
        "items": [
            {
                "id": i.id,
                "period": i.period,
                "amount": i.amount,
                "currency": i.currency,
                "status": i.status,
            }
            for i in rows
        ]
    }


# ---------- live call controls ----------


@router.post("/live/calls/{call_sid}/end")
async def end_live_call(
    call_sid: str,
    who: Annotated[Principal, require("calls:control")],
    redis: RedisDep,
    factory: Factory,
) -> dict[str, Any]:
    if not SID.match(call_sid):
        raise ApiError(422, "invalid_call", "Unknown call id.")
    try:
        heard = await control.end_call(redis, call_sid)
    except Exception as exc:
        raise ApiError(
            503, "redis_unavailable", "Live control needs Redis, which is not reachable."
        ) from exc
    await audit.by(factory, who, "call.ended_by_admin", tenant_id=None, target=call_sid[-12:])
    return {"ok": heard > 0, "delivered": heard}


@router.get("/live/calls/{call_sid}/transcript")
async def live_transcript(
    call_sid: str,
    who: Annotated[Principal, require("platform:read")],
    redis: RedisDep,
    factory: Factory,
    request: Request,
) -> dict[str, Any]:
    if not SID.match(call_sid):
        raise ApiError(422, "invalid_call", "Unknown call id.")
    # A call in progress, listened to by platform staff (polled: one entry per 5 minutes).
    async with factory() as session:
        owner = await session.scalar(
            select(Call.tenant_id).where(Call.provider_call_id == call_sid)
        )
    await audit.viewed(
        factory, who, request, "phi.live_transcript_viewed", f"call:{call_sid}", tenant_id=owner
    )
    _, turns_key, _ = keys(call_sid)
    try:
        raw = await redis.lrange(turns_key, 0, -1)
    except Exception as exc:
        raise ApiError(
            503, "redis_unavailable", "Live transcripts need Redis, which is not reachable."
        ) from exc
    turns = []
    for item in raw:
        try:
            t = json.loads(item)
            turns.append({"role": t.get("role"), "text": t.get("text"), "at": t.get("at")})
        except (ValueError, TypeError):
            continue
    return {"turns": turns, "now": datetime.now(UTC).isoformat()}
