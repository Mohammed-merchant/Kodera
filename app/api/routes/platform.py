"""Super admin console API (/console): our developers manage every client.

Roles: owner and developer may change things (support is read-only); only an owner manages the
developer team itself. Every change is written to the audit log.
"""

import json
import re
import time
from datetime import UTC, datetime, timedelta
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import case, func, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.api.routes.client import (
    MemberBody,
    MemberPatch,
    add_member,
    patch_member,
    profile_payload,
    valid_email,
)
from app.business import agent_config, tenants
from app.business import console_data as data
from app.business.appointments import schedule_from_settings
from app.core.auth import (
    PLATFORM_ROLES,
    Principal,
    audit,
    end_all_sessions,
    hash_password,
    password_problem,
    require_platform,
)
from app.core.config import Settings, get_settings
from app.db.models import (
    DEFAULT_TENANT_ID,
    Appointment,
    AuditLog,
    Call,
    Lead,
    Tenant,
    TenantNumber,
    User,
)

router = APIRouter(prefix="/platform/api", include_in_schema=False)

Read = Annotated[Principal, Depends(require_platform("read"))]
Write = Annotated[Principal, Depends(require_platform("write"))]
SettingsDep = Annotated[Settings, Depends(get_settings)]
INDUSTRIES = ("healthcare", "dental", "salon", "real_estate", "education", "hospitality",
              "automotive", "legal", "finance", "retail", "other")  # fmt: skip
PLANS = ("trial", "starter", "growth", "enterprise")


def _factory(request: Request) -> async_sessionmaker[AsyncSession]:
    factory: async_sessionmaker[AsyncSession] = request.app.state.session_factory
    return factory


def _owner(user: Principal) -> None:
    if user.role != "owner":
        raise HTTPException(status_code=403, detail="Only an owner can manage the team")


# ---------- overview ----------


@router.get("/overview")
async def overview(
    user: Read, request: Request, response: Response, settings: SettingsDep,
    days: int = Query(30, ge=7, le=90),
) -> dict[str, Any]:  # fmt: skip
    response.headers["Cache-Control"] = "no-store"
    now = datetime.now(UTC)
    since = now - timedelta(days=days)
    async with _factory(request)() as session:
        tenants_ = (await session.scalars(select(Tenant).order_by(Tenant.name))).all()
        per = {
            tid: (int(n), int(sec or 0), int(b or 0))
            for tid, n, sec, b in (
                await session.execute(
                    select(
                        Call.tenant_id, func.count(), func.sum(Call.duration_seconds),
                        func.sum(case((Call.outcome == "booked", 1), else_=0)),
                    ).where(Call.started_at >= since).group_by(Call.tenant_id)
                )
            ).all()
        }  # fmt: skip
        month = {
            tid: int(sec or 0)
            for tid, sec in (
                await session.execute(
                    select(Call.tenant_id, func.sum(Call.duration_seconds))
                    .where(Call.started_at >= data.month_start(now))
                    .group_by(Call.tenant_id)
                )
            ).all()
        }
        stamps = (
            await session.execute(
                select(Call.started_at, Call.outcome).where(Call.started_at >= since)
            )
        ).all()
        users_total = await session.scalar(select(func.count()).select_from(User))
        leads_total = await session.scalar(
            select(func.count()).select_from(Lead).where(Lead.created_at >= since)
        )
        recent_audit = (
            await session.scalars(
                select(AuditLog).order_by(AuditLog.created_at.desc(), AuditLog.id.desc()).limit(8)
            )
        ).all()
    offset = schedule_from_settings(settings).tz.utcoffset(None)
    calls_total = sum(v[0] for v in per.values())
    booked_total = sum(v[2] for v in per.values())
    names = {t.id: t.name for t in tenants_}
    rows = []
    for t in tenants_:
        n, sec, booked = per.get(t.id, (0, 0, 0))
        used = (month.get(t.id, 0) + 59) // 60
        rows.append({
            **data.tenant_row(t), "calls": n, "booked": booked, "minutes": (sec + 59) // 60,
            "minutes_this_month": used,
            "usage": round(used / t.monthly_minutes, 3) if t.monthly_minutes else 0,
        })  # fmt: skip
    rows.sort(key=lambda r: r["calls"], reverse=True)
    return {
        "days": days,
        "kpis": {
            "tenants": len(tenants_),
            "active_tenants": sum(1 for t in tenants_ if t.status == "active"),
            "calls": calls_total,
            "booked": booked_total,
            "booking_rate": round(booked_total / calls_total, 3) if calls_total else 0,
            "minutes": sum((v[1] + 59) // 60 for v in per.values()),
            "users": int(users_total or 0),
            "new_leads": int(leads_total or 0),
        },
        "series": data.daily_series(
            [(r[0], r[1]) for r in stamps], days, int(offset.total_seconds() // 60) if offset else 0
        ),
        "tenants": rows,
        "near_limit": [r for r in rows if r["usage"] >= 0.8],
        "recent_activity": [
            {
                "at": data.iso(a.created_at),
                "who": a.user_email,
                "action": a.action,
                "target": a.target,
                "tenant": names.get(a.tenant_id or 0, ""),
            }
            for a in recent_audit
        ],  # fmt: skip
    }


# ---------- tenants ----------


def _slugify(name: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
    return slug[:40] or "client"


class TenantBody(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    slug: str = Field("", max_length=48)
    industry: str = "healthcare"
    plan: str = "starter"
    status: Literal["active", "trial", "suspended"] = "active"
    monthly_minutes: int = Field(1000, ge=0, le=10_000_000)
    contact_email: str = Field("", max_length=200)
    # Optional first admin of the client, created with the client.
    admin_email: str = Field("", max_length=200)
    admin_name: str = Field("", max_length=100)
    admin_password: str = Field("", max_length=200)

    @field_validator("industry")
    @classmethod
    def _industry(cls, v: str) -> str:
        if v not in INDUSTRIES:
            raise ValueError("unknown industry")
        return v

    @field_validator("plan")
    @classmethod
    def _plan(cls, v: str) -> str:
        if v not in PLANS:
            raise ValueError("unknown plan")
        return v

    @field_validator("slug")
    @classmethod
    def _slug(cls, v: str) -> str:
        if v and not re.fullmatch(r"[a-z0-9][a-z0-9-]{1,46}", v):
            raise ValueError("lower-case letters, digits and dashes only")
        return v


@router.get("/tenants")
async def list_tenants(
    user: Read, request: Request, q: str = "", status: str = ""
) -> dict[str, Any]:
    stmt = select(Tenant).order_by(Tenant.name)
    if q.strip():
        pattern = data.like(q)
        stmt = stmt.where(Tenant.name.ilike(pattern) | Tenant.slug.ilike(pattern))
    if status:
        stmt = stmt.where(Tenant.status == status)
    async with _factory(request)() as session:
        rows = (await session.scalars(stmt)).all()
        counts = dict(
            (
                await session.execute(select(User.tenant_id, func.count()).group_by(User.tenant_id))
            ).all()
        )
        nums = dict(
            (
                await session.execute(
                    select(TenantNumber.tenant_id, func.count()).group_by(TenantNumber.tenant_id)
                )
            ).all()
        )
    return {
        "items": [
            {**data.tenant_row(t), "users": int(counts.get(t.id, 0)),
             "numbers": int(nums.get(t.id, 0))}
            for t in rows
        ],
        "industries": list(INDUSTRIES),
        "plans": list(PLANS),
    }  # fmt: skip


@router.post("/tenants")
async def create_tenant(body: TenantBody, user: Write, request: Request) -> dict[str, Any]:
    if body.admin_email:
        try:
            valid_email(body.admin_email)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail="admin_email: " + str(exc)) from exc
        if problem := password_problem(body.admin_password):
            raise HTTPException(status_code=422, detail="admin_password: " + problem)
    tenant = Tenant(
        name=body.name.strip(), slug=body.slug or _slugify(body.name), industry=body.industry,
        plan=body.plan, status=body.status, monthly_minutes=body.monthly_minutes,
        contact_email=body.contact_email.strip(),
        agent_config={"business_name": body.name.strip()},
    )  # fmt: skip
    async with _factory(request)() as session:
        session.add(tenant)
        try:
            await session.commit()
        except IntegrityError as exc:
            raise HTTPException(status_code=409, detail="That slug is taken.") from exc
        await session.refresh(tenant)
    if body.admin_email:
        await add_member(
            request,
            tenant.id,
            MemberBody(email=body.admin_email, name=body.admin_name, role="admin",
                       password=body.admin_password),
        )  # fmt: skip
    tenants.forget()
    await audit(
        _factory(request), user, "tenant.created", tenant_id=tenant.id, target=tenant.slug,
        data={"plan": tenant.plan, "industry": tenant.industry},
    )  # fmt: skip
    return data.tenant_row(tenant)


async def _get_tenant(request: Request, tenant_id: int) -> Tenant:
    async with _factory(request)() as session:
        tenant = await session.get(Tenant, tenant_id)
    if tenant is None:
        raise HTTPException(status_code=404, detail="Client not found")
    return tenant


@router.get("/tenants/{tenant_id}")
async def get_tenant(
    tenant_id: int, user: Read, request: Request, settings: SettingsDep
) -> dict[str, Any]:
    tenant = await _get_tenant(request, tenant_id)
    now = datetime.now(UTC)
    async with _factory(request)() as session:
        numbers = await data.numbers_of(session, tenant_id)
        members = (
            await session.scalars(select(User).where(User.tenant_id == tenant_id).order_by(User.id))
        ).all()
        used = await data.minutes_used(session, tenant_id, data.month_start(now))
        stats = (
            await session.execute(
                select(func.count(), func.max(Call.started_at)).where(Call.tenant_id == tenant_id)
            )
        ).one()
        appts = await session.scalar(
            select(func.count()).select_from(Appointment).where(Appointment.tenant_id == tenant_id)
        )
    return {
        "tenant": data.tenant_row(tenant),
        "numbers": numbers,
        "users": [data.user_row(u) for u in members],
        "agent": profile_payload(tenant, settings, agent_config.ALL_FIELDS),
        "client_fields": sorted(agent_config.CLIENT_FIELDS),
        "usage": {
            "minutes_this_month": used,
            "monthly_minutes": tenant.monthly_minutes,
            "calls_total": int(stats[0] or 0),
            "last_call_at": data.iso(stats[1]),
            "appointments_total": int(appts or 0),
        },  # fmt: skip
        "routing": {
            "default": tenant.id == DEFAULT_TENANT_ID,
            "stream_hint": f"?tenant={tenant.slug}",
        },
        "industries": list(INDUSTRIES),
        "plans": list(PLANS),
    }


class TenantPatch(BaseModel):
    name: str | None = Field(None, min_length=2, max_length=120)
    industry: str | None = None
    plan: str | None = None
    status: Literal["active", "trial", "suspended"] | None = None
    monthly_minutes: int | None = Field(None, ge=0, le=10_000_000)
    contact_email: str | None = Field(None, max_length=200)


@router.patch("/tenants/{tenant_id}")
async def update_tenant(
    tenant_id: int, body: TenantPatch, user: Write, request: Request
) -> dict[str, Any]:
    changes = body.model_dump(exclude_none=True)
    if "industry" in changes and changes["industry"] not in INDUSTRIES:
        raise HTTPException(status_code=422, detail="Unknown industry")
    if "plan" in changes and changes["plan"] not in PLANS:
        raise HTTPException(status_code=422, detail="Unknown plan")
    if changes.get("status") == "suspended" and tenant_id == DEFAULT_TENANT_ID:
        raise HTTPException(status_code=422, detail="The default client cannot be suspended.")
    async with _factory(request)() as session:
        tenant = await session.get(Tenant, tenant_id)
        if tenant is None:
            raise HTTPException(status_code=404, detail="Client not found")
        for key, value in changes.items():
            setattr(tenant, key, value.strip() if isinstance(value, str) else value)
        await session.commit()
        await session.refresh(tenant)
    tenants.forget()
    await audit(
        _factory(request), user, "tenant.updated", tenant_id=tenant_id, target=tenant.slug,
        data=changes,
    )  # fmt: skip
    return data.tenant_row(tenant)


# ---------- agent configuration ----------


@router.put("/tenants/{tenant_id}/agent")
async def save_agent(
    tenant_id: int, changes: dict[str, Any], user: Write, request: Request, settings: SettingsDep
) -> dict[str, Any]:
    async with _factory(request)() as session:
        tenant = await session.get(Tenant, tenant_id)
        if tenant is None:
            raise HTTPException(status_code=404, detail="Client not found")
        before = dict(tenant.agent_config or {})
        try:
            tenant.agent_config = agent_config.merge(before, changes, agent_config.ALL_FIELDS)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=_error_text(exc)) from exc
        await session.commit()
        await session.refresh(tenant)
    tenants.forget()
    changed = sorted(
        k for k in agent_config.ALL_FIELDS if before.get(k) != tenant.agent_config.get(k)
    )
    await audit(
        _factory(request), user, "agent.config_saved", tenant_id=tenant_id, target="agent",
        data={"fields": changed},
    )  # fmt: skip
    return profile_payload(tenant, settings, agent_config.ALL_FIELDS)


def _error_text(exc: ValueError) -> str:
    errors = getattr(exc, "errors", None)
    if callable(errors):
        first = errors()[0]
        where = ".".join(str(p) for p in first.get("loc", ()))
        return f"{where}: {first.get('msg', 'invalid')}" if where else str(first.get("msg"))
    return str(exc)


@router.post("/tenants/{tenant_id}/agent/preview")
async def preview_agent(
    tenant_id: int, changes: dict[str, Any], user: Read, request: Request, settings: SettingsDep
) -> dict[str, Any]:
    """The greeting and full system prompt the agent would use with these (unsaved) changes."""
    from app.pipeline.prompts import build_greeting
    from app.pipeline.voice_pipeline import _instructions

    tenant = await _get_tenant(request, tenant_id)
    try:
        config = agent_config.merge(tenant.agent_config, changes, agent_config.ALL_FIELDS)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=_error_text(exc)) from exc
    call_settings = agent_config.apply(settings, config)
    prompt = _instructions(call_settings, config, [], None)
    return {
        "greeting": build_greeting(call_settings),
        "prompt": prompt,
        "prompt_chars": len(prompt),
        "approx_tokens": len(prompt) // 4,
    }


# ---------- phone numbers ----------


class NumberBody(BaseModel):
    number: str = Field(min_length=5, max_length=32)
    label: str = Field("", max_length=60)


@router.post("/tenants/{tenant_id}/numbers")
async def add_number(
    tenant_id: int, body: NumberBody, user: Write, request: Request
) -> dict[str, Any]:
    await _get_tenant(request, tenant_id)
    digits = tenants.digits(body.number)
    if len(digits) < 6:
        raise HTTPException(status_code=422, detail="Enter the full number with country code.")
    async with _factory(request)() as session:
        clash = [
            n
            for n in (await session.scalars(select(TenantNumber))).all()
            if tenants.number_key(n.number) == tenants.number_key(digits)
        ]
        if clash:
            raise HTTPException(status_code=409, detail="This number already rings a client.")
        row = TenantNumber(tenant_id=tenant_id, number="+" + digits, label=body.label.strip())
        session.add(row)
        await session.commit()
        await session.refresh(row)
    tenants.forget()
    await audit(_factory(request), user, "number.added", tenant_id=tenant_id, target=row.number)
    return {"id": row.id, "number": row.number, "label": row.label}


@router.delete("/tenants/{tenant_id}/numbers/{number_id}")
async def remove_number(
    tenant_id: int, number_id: int, user: Write, request: Request
) -> dict[str, bool]:
    async with _factory(request)() as session:
        row = await session.get(TenantNumber, number_id)
        if row is None or row.tenant_id != tenant_id:
            raise HTTPException(status_code=404, detail="Number not found")
        number = row.number
        await session.delete(row)
        await session.commit()
    tenants.forget()
    await audit(_factory(request), user, "number.removed", tenant_id=tenant_id, target=number)
    return {"ok": True}


# ---------- a client's users ----------


@router.post("/tenants/{tenant_id}/users")
async def add_tenant_user(
    tenant_id: int, body: MemberBody, user: Write, request: Request
) -> dict[str, Any]:
    await _get_tenant(request, tenant_id)
    member = await add_member(request, tenant_id, body)
    await audit(
        _factory(request), user, "user.created", tenant_id=tenant_id, target=member.email,
        data={"role": member.role},
    )  # fmt: skip
    return data.user_row(member)


@router.patch("/tenants/{tenant_id}/users/{user_id}")
async def update_tenant_user(
    tenant_id: int, user_id: int, body: MemberPatch, user: Write, request: Request
) -> dict[str, Any]:
    member = await patch_member(request, tenant_id, user_id, body, acting_id=-1)
    await audit(
        _factory(request), user, "user.updated", tenant_id=tenant_id, target=member.email,
        data=body.model_dump(exclude_none=True, exclude={"password"}),
    )  # fmt: skip
    return data.user_row(member)


# ---------- the developer team ----------


class TeamBody(BaseModel):
    email: str = Field(max_length=200)
    name: str = Field("", max_length=100)
    role: Literal["owner", "developer", "support"] = "developer"
    password: str = Field(max_length=200)

    @field_validator("email")
    @classmethod
    def _email(cls, v: str) -> str:
        return valid_email(v)


@router.get("/team")
async def team(user: Read, request: Request) -> dict[str, Any]:
    async with _factory(request)() as session:
        rows = (
            await session.scalars(select(User).where(User.scope == "platform").order_by(User.id))
        ).all()
    return {
        "items": [data.user_row(u) for u in rows],
        "roles": list(PLATFORM_ROLES),
        "me": user.id,
        "can_manage": user.role == "owner",
    }


@router.post("/team")
async def add_teammate(body: TeamBody, user: Write, request: Request) -> dict[str, Any]:
    _owner(user)
    if problem := password_problem(body.password):
        raise HTTPException(status_code=422, detail=problem)
    row = User(
        email=body.email, name=body.name.strip(), role=body.role, scope="platform",
        password_hash=hash_password(body.password),
    )  # fmt: skip
    async with _factory(request)() as session:
        session.add(row)
        try:
            await session.commit()
        except IntegrityError as exc:
            raise HTTPException(
                status_code=409, detail="This e-mail already has an account."
            ) from exc
        await session.refresh(row)
    await audit(_factory(request), user, "team.added", target=row.email, data={"role": row.role})
    return data.user_row(row)


class TeamPatch(BaseModel):
    name: str | None = Field(None, max_length=100)
    role: Literal["owner", "developer", "support"] | None = None
    active: bool | None = None
    password: str | None = Field(None, max_length=200)


@router.patch("/team/{user_id}")
async def update_teammate(
    user_id: int, body: TeamPatch, user: Write, request: Request
) -> dict[str, Any]:
    _owner(user)
    if user_id == user.id and (body.active is False or body.role not in (None, "owner")):
        raise HTTPException(status_code=422, detail="You cannot lock yourself out.")
    if body.password is not None and (problem := password_problem(body.password)):
        raise HTTPException(status_code=422, detail=problem)
    async with _factory(request)() as session:
        row = await session.get(User, user_id)
        if row is None or row.scope != "platform":
            raise HTTPException(status_code=404, detail="User not found")
        for key in ("name", "role", "active"):
            value = getattr(body, key)
            if value is not None:
                setattr(row, key, value)
        if body.password:
            row.password_hash = hash_password(body.password)
        await session.commit()
        await session.refresh(row)
    if body.active is False or body.password:
        await end_all_sessions(_factory(request), user_id)
    await audit(
        _factory(request), user, "team.updated", target=row.email,
        data=body.model_dump(exclude_none=True, exclude={"password"}),
    )  # fmt: skip
    return data.user_row(row)


# ---------- live calls, health, audit ----------


@router.get("/live")
async def live(user: Read, request: Request) -> dict[str, Any]:
    """Calls happening right now (the recorder keeps them in Redis until they are saved)."""
    redis = request.app.state.redis
    async with _factory(request)() as session:
        names = {t.id: t.name for t in (await session.scalars(select(Tenant))).all()}
    items = []
    try:
        async for key in redis.scan_iter(match="callrec:*:meta", count=200):
            meta = {
                (k.decode() if isinstance(k, bytes) else k): (
                    v.decode() if isinstance(v, bytes) else v
                )
                for k, v in (await redis.hgetall(key)).items()
            }
            if meta.get("state") != "live":
                continue
            raw = meta.get("tenant_id", "")
            tid = int(raw) if raw.isdigit() else DEFAULT_TENANT_ID
            items.append({
                "call_sid": (key.decode() if isinstance(key, bytes) else key).split(":")[1][-8:],
                "tenant_id": tid, "tenant": names.get(tid, ""),
                "caller": _mask(meta.get("caller", "")), "started_at": meta.get("started_at"),
            })  # fmt: skip
    except Exception:
        return {"items": [], "error": "Redis is not reachable"}
    items.sort(key=lambda x: x.get("started_at") or "")
    return {"items": items[:200]}


def _mask(number: str) -> str:
    d = tenants.digits(number)
    return f"••••{d[-4:]}" if len(d) >= 4 else ""


@router.get("/health")
async def health(user: Read, request: Request, settings: SettingsDep) -> dict[str, Any]:
    out: dict[str, Any] = {}
    started = time.perf_counter()
    try:
        async with _factory(request)() as session:
            await session.execute(text("SELECT 1"))
        out["postgres"] = {"ok": True, "ms": round((time.perf_counter() - started) * 1000, 1)}
    except Exception as exc:
        out["postgres"] = {"ok": False, "error": type(exc).__name__}
    started = time.perf_counter()
    try:
        await request.app.state.redis.ping()
        out["redis"] = {"ok": True, "ms": round((time.perf_counter() - started) * 1000, 1)}
    except Exception as exc:
        out["redis"] = {"ok": False, "error": type(exc).__name__}
    out["config"] = {
        "carrier": settings.call_provider,
        "booking_backend": settings.booking_backend,
        "voice_agent": settings.voice_agent_enabled,
        "llm_model": settings.llm_model,
        "environment": settings.app_env,
    }
    return out


@router.get("/audit")
async def audit_log(
    user: Read, request: Request, tenant_id: int | None = None, page: int = 1
) -> dict[str, Any]:
    stmt = select(AuditLog).order_by(AuditLog.created_at.desc(), AuditLog.id.desc())
    if tenant_id is not None:
        stmt = stmt.where(AuditLog.tenant_id == tenant_id)
    async with _factory(request)() as session:
        rows, total = await data.paged(session, stmt, page, 50)
        names = {t.id: t.name for t in (await session.scalars(select(Tenant))).all()}
    return {
        "items": [
            {"at": data.iso(a.created_at), "who": a.user_email, "action": a.action,
             "target": a.target, "tenant": names.get(a.tenant_id or 0, ""),
             "data": json.loads(json.dumps(a.data, default=str))}
            for a in rows
        ],
        "total": total,
    }  # fmt: skip
