"""Client dashboard API (/app). Every query is limited to the signed-in user's own client.

Developers use the same API for any client by sending X-Tenant: <id> (see require_tenant), so
the super admin console opens exactly the dashboard the client sees.
"""

import csv
import io
import re
from datetime import UTC, datetime, timedelta
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.business import agent_config, tenants
from app.business import console_data as data
from app.business.appointments import normalize_phone, schedule_from_settings
from app.business.dashboard_stats import call_detail
from app.core.auth import (
    TENANT_ROLES,
    TenantAccess,
    audit,
    end_all_sessions,
    hash_password,
    password_problem,
    require_tenant,
)
from app.core.config import Settings, get_settings
from app.db.models import (
    LEAD_STATUSES,
    Appointment,
    AuditLog,
    Call,
    Lead,
    Tenant,
    User,
)

router = APIRouter(prefix="/app/api", include_in_schema=False)

Read = Annotated[TenantAccess, Depends(require_tenant("read"))]
Write = Annotated[TenantAccess, Depends(require_tenant("write"))]
Admin = Annotated[TenantAccess, Depends(require_tenant("admin"))]
SettingsDep = Annotated[Settings, Depends(get_settings)]
APPOINTMENT_STATUSES = ("booked", "cancelled", "completed", "no_show")


def _factory(request: Request) -> async_sessionmaker[AsyncSession]:
    factory: async_sessionmaker[AsyncSession] = request.app.state.session_factory
    return factory


async def _tenant(request: Request, tenant_id: int) -> Tenant:
    async with _factory(request)() as session:
        tenant = await session.get(Tenant, tenant_id)
    if tenant is None:
        raise HTTPException(status_code=404, detail="Client not found")
    return tenant


@router.get("/context")
async def context(
    access: Read, request: Request, response: Response, settings: SettingsDep
) -> dict[str, Any]:
    """Who is looking at which client: drives the sidebar, the role badges and what is editable."""
    response.headers["Cache-Control"] = "no-store"
    tenant = await _tenant(request, access.tenant_id)
    async with _factory(request)() as session:
        numbers = await data.numbers_of(session, tenant.id)
    t_settings = data.tenant_settings(settings, tenant)
    return {
        "tenant": {
            **data.tenant_row(tenant),
            "timezone": t_settings.clinic_timezone_name,
            "agent_name": t_settings.agent_name,
            "numbers": numbers,
        },
        "user": {
            "id": access.user.id,
            "name": access.user.name,
            "email": access.user.email,
            "role": access.role,
            "is_developer": access.user.is_platform,
        },
        "can": {"write": access.can("write"), "admin": access.can("admin")},
        "booking_backend": t_settings.booking_backend,
    }


@router.get("/overview")
async def overview(
    access: Read, request: Request, settings: SettingsDep, days: int = Query(30, ge=7, le=90)
) -> dict[str, Any]:
    tenant = await _tenant(request, access.tenant_id)
    async with _factory(request)() as session:
        return await data.tenant_overview(session, settings, tenant, days)


# ---------- calls ----------


@router.get("/calls")
async def calls(
    access: Read,
    request: Request,
    q: str = "",
    outcome: str = "",
    days: int = Query(0, ge=0, le=365),
    page: int = 1,
    size: int = 25,
) -> dict[str, Any]:
    stmt = select(Call).where(Call.tenant_id == access.tenant_id)
    stmt = data.call_search(stmt, q)
    if outcome:
        stmt = stmt.where(Call.outcome == outcome)
    if days:
        stmt = stmt.where(Call.started_at >= datetime.now(UTC) - timedelta(days=days))
    async with _factory(request)() as session:
        rows, total = await data.paged(session, stmt.order_by(Call.started_at.desc()), page, size)
    return {"items": [data.call_row(c) for c in rows], "total": total}


@router.get("/calls/{call_id}")
async def call(
    call_id: int, access: Read, request: Request, settings: SettingsDep
) -> dict[str, Any]:
    tenant = await _tenant(request, access.tenant_id)
    async with _factory(request)() as session:
        row = await session.get(Call, call_id)
        if row is None or row.tenant_id != access.tenant_id:
            raise HTTPException(status_code=404, detail="Call not found")
        lead = await session.scalar(
            select(Lead).where(Lead.tenant_id == access.tenant_id, Lead.phone == row.from_number)
        )
    detail = await call_detail(_factory(request), data.tenant_settings(settings, tenant), call_id)
    if detail is None:
        raise HTTPException(status_code=404, detail="Call not found")
    detail["call"] = {**detail["call"], **data.call_row(row)}  # full number for the client
    detail["lead"] = data.lead_row(lead) if lead else None
    return detail


# ---------- appointments ----------


@router.get("/appointments")
async def appointments(
    access: Read,
    request: Request,
    view: Literal["upcoming", "past", "cancelled", "all"] = "upcoming",
    q: str = "",
    page: int = 1,
    size: int = 25,
) -> dict[str, Any]:
    now = datetime.now(UTC)
    stmt = select(Appointment).where(Appointment.tenant_id == access.tenant_id)
    if view == "upcoming":
        stmt = stmt.where(Appointment.status == "booked", Appointment.slot_start >= now)
        stmt = stmt.order_by(Appointment.slot_start)
    elif view == "past":
        stmt = stmt.where(Appointment.status != "cancelled", Appointment.slot_start < now)
        stmt = stmt.order_by(Appointment.slot_start.desc())
    elif view == "cancelled":
        stmt = stmt.where(Appointment.status == "cancelled").order_by(Appointment.slot_start.desc())
    else:
        stmt = stmt.order_by(Appointment.slot_start.desc())
    if q.strip():
        pattern = data.like(q)
        stmt = stmt.where(
            or_(Appointment.patient_name.ilike(pattern), Appointment.phone.like(pattern))
        )
    async with _factory(request)() as session:
        rows, total = await data.paged(session, stmt, page, size)
        counts = dict(
            (
                await session.execute(
                    select(Appointment.status, func.count())
                    .where(Appointment.tenant_id == access.tenant_id)
                    .group_by(Appointment.status)
                )
            ).all()
        )
    return {
        "items": [data.appointment_row(a) for a in rows],
        "total": total,
        "counts": {k: int(v) for k, v in counts.items()},
    }


@router.get("/appointments/{appt_id}")
async def appointment(appt_id: int, access: Read, request: Request) -> dict[str, Any]:
    async with _factory(request)() as session:
        appt = await session.get(Appointment, appt_id)
    if appt is None or appt.tenant_id != access.tenant_id:
        raise HTTPException(status_code=404, detail="Appointment not found")
    return data.appointment_row(appt)


class AppointmentBody(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    phone: str = Field(min_length=5, max_length=32)
    slot: datetime  # local time of the client when no offset is given
    reason: str = Field("", max_length=300)
    doctor: str = Field("", max_length=100)


def _local(slot: datetime, settings: Settings, tenant: Tenant) -> datetime:
    if slot.tzinfo is None:
        tz = schedule_from_settings(data.tenant_settings(settings, tenant)).tz
        slot = slot.replace(tzinfo=tz)
    return slot.astimezone(UTC)


@router.post("/appointments")
async def create_appointment(
    body: AppointmentBody, access: Write, request: Request, settings: SettingsDep
) -> dict[str, Any]:
    tenant = await _tenant(request, access.tenant_id)
    appt = Appointment(
        tenant_id=access.tenant_id,
        patient_name=body.name.strip(),
        phone=normalize_phone(body.phone) or body.phone.strip(),
        reason=body.reason.strip() or None,
        doctor=body.doctor.strip(),
        slot_start=_local(body.slot, settings, tenant),
        source="manual",
    )
    async with _factory(request)() as session:
        session.add(appt)
        try:
            await session.commit()
        except IntegrityError as exc:
            raise HTTPException(status_code=409, detail="That time is already booked.") from exc
        await session.refresh(appt)
    await audit(
        _factory(request), access.user, "appointment.created", tenant_id=access.tenant_id,
        target=f"appointment:{appt.id}",
    )  # fmt: skip
    return data.appointment_row(appt)


class AppointmentPatch(BaseModel):
    status: Literal["booked", "cancelled", "completed", "no_show"] | None = None
    slot: datetime | None = None
    reason: str | None = Field(None, max_length=300)


@router.patch("/appointments/{appt_id}")
async def update_appointment(
    appt_id: int, body: AppointmentPatch, access: Write, request: Request, settings: SettingsDep
) -> dict[str, Any]:
    tenant = await _tenant(request, access.tenant_id)
    async with _factory(request)() as session:
        appt = await session.get(Appointment, appt_id)
        if appt is None or appt.tenant_id != access.tenant_id:
            raise HTTPException(status_code=404, detail="Appointment not found")
        changes: dict[str, Any] = {}
        if body.status is not None and body.status != appt.status:
            changes["status"] = [appt.status, body.status]
            appt.status = body.status
        if body.slot is not None:
            new = _local(body.slot, settings, tenant)
            changes["slot"] = [data.iso(appt.slot_start), new.isoformat()]
            appt.slot_start = new
        if body.reason is not None:
            appt.reason = body.reason.strip() or None
        try:
            await session.commit()
        except IntegrityError as exc:
            raise HTTPException(status_code=409, detail="That time is already booked.") from exc
        await session.refresh(appt)
    await audit(
        _factory(request), access.user, "appointment.updated", tenant_id=access.tenant_id,
        target=f"appointment:{appt_id}", data=changes,
    )  # fmt: skip
    return data.appointment_row(appt)


# ---------- leads ----------


@router.get("/leads")
async def leads(
    access: Read, request: Request, status: str = "", q: str = "", page: int = 1, size: int = 25
) -> dict[str, Any]:
    stmt = select(Lead).where(Lead.tenant_id == access.tenant_id)
    if status:
        stmt = stmt.where(Lead.status == status)
    if q.strip():
        pattern = data.like(q)
        stmt = stmt.where(
            or_(Lead.name.ilike(pattern), Lead.phone.like(pattern), Lead.email.ilike(pattern))
        )
    stmt = stmt.order_by(Lead.last_contact_at.desc().nulls_last(), Lead.id.desc())
    async with _factory(request)() as session:
        rows, total = await data.paged(session, stmt, page, size)
        counts = dict(
            (
                await session.execute(
                    select(Lead.status, func.count())
                    .where(Lead.tenant_id == access.tenant_id)
                    .group_by(Lead.status)
                )
            ).all()
        )
    return {
        "items": [data.lead_row(x) for x in rows],
        "total": total,
        "counts": {k: int(v) for k, v in counts.items()},
        "statuses": list(LEAD_STATUSES),
    }


@router.get("/leads/{lead_id}")
async def lead(lead_id: int, access: Read, request: Request) -> dict[str, Any]:
    async with _factory(request)() as session:
        row = await session.get(Lead, lead_id)
        if row is None or row.tenant_id != access.tenant_id:
            raise HTTPException(status_code=404, detail="Lead not found")
        their_calls = (
            await session.scalars(
                select(Call)
                .where(Call.tenant_id == access.tenant_id, Call.from_number == row.phone)
                .order_by(Call.started_at.desc())
                .limit(20)
            )
        ).all()
        their_appts = (
            await session.scalars(
                select(Appointment)
                .where(Appointment.tenant_id == access.tenant_id, Appointment.phone == row.phone)
                .order_by(Appointment.slot_start.desc())
                .limit(20)
            )
        ).all()
    return {
        "lead": data.lead_row(row),
        "calls": [data.call_row(c) for c in their_calls],
        "appointments": [data.appointment_row(a) for a in their_appts],
    }


class LeadBody(BaseModel):
    name: str = Field("", max_length=100)
    phone: str = Field(min_length=5, max_length=32)
    email: str = Field("", max_length=200)
    status: Literal["new", "contacted", "qualified", "converted", "lost"] = "new"
    notes: str = Field("", max_length=5000)


@router.post("/leads")
async def create_lead(body: LeadBody, access: Write, request: Request) -> dict[str, Any]:
    row = Lead(
        tenant_id=access.tenant_id, name=body.name.strip(), phone=body.phone.strip(),
        email=body.email.strip(), status=body.status, notes=body.notes, source="manual",
        call_count=0,
    )  # fmt: skip
    async with _factory(request)() as session:
        session.add(row)
        try:
            await session.commit()
        except IntegrityError as exc:
            raise HTTPException(status_code=409, detail="A lead with this phone exists.") from exc
        await session.refresh(row)
    await audit(
        _factory(request), access.user, "lead.created", tenant_id=access.tenant_id,
        target=f"lead:{row.id}",
    )  # fmt: skip
    return data.lead_row(row)


class LeadPatch(BaseModel):
    name: str | None = Field(None, max_length=100)
    email: str | None = Field(None, max_length=200)
    status: Literal["new", "contacted", "qualified", "converted", "lost"] | None = None
    notes: str | None = Field(None, max_length=5000)


@router.patch("/leads/{lead_id}")
async def update_lead(
    lead_id: int, body: LeadPatch, access: Write, request: Request
) -> dict[str, Any]:
    async with _factory(request)() as session:
        row = await session.get(Lead, lead_id)
        if row is None or row.tenant_id != access.tenant_id:
            raise HTTPException(status_code=404, detail="Lead not found")
        changes = body.model_dump(exclude_none=True)
        for key, value in changes.items():
            setattr(row, key, value.strip() if isinstance(value, str) and key != "notes" else value)
        await session.commit()
        await session.refresh(row)
    await audit(
        _factory(request), access.user, "lead.updated", tenant_id=access.tenant_id,
        target=f"lead:{lead_id}", data={k: v for k, v in changes.items() if k != "notes"},
    )  # fmt: skip
    return data.lead_row(row)


@router.delete("/leads/{lead_id}")
async def delete_lead(lead_id: int, access: Admin, request: Request) -> dict[str, bool]:
    async with _factory(request)() as session:
        row = await session.get(Lead, lead_id)
        if row is None or row.tenant_id != access.tenant_id:
            raise HTTPException(status_code=404, detail="Lead not found")
        await session.delete(row)
        await session.commit()
    await audit(
        _factory(request), access.user, "lead.deleted", tenant_id=access.tenant_id,
        target=f"lead:{lead_id}",
    )  # fmt: skip
    return {"ok": True}


# ---------- team ----------


@router.get("/team")
async def team(access: Read, request: Request) -> dict[str, Any]:
    async with _factory(request)() as session:
        rows = (
            await session.scalars(
                select(User).where(User.tenant_id == access.tenant_id).order_by(User.id)
            )
        ).all()
    return {"items": [data.user_row(u) for u in rows], "roles": list(TENANT_ROLES)}


EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def valid_email(value: str) -> str:
    value = value.strip().lower()
    if not EMAIL_RE.match(value):
        raise ValueError("Enter a valid e-mail address")
    return value


class MemberBody(BaseModel):
    email: str = Field(max_length=200)
    name: str = Field("", max_length=100)
    role: Literal["admin", "manager", "viewer"] = "viewer"
    password: str = Field(max_length=200)

    @field_validator("email")
    @classmethod
    def _email(cls, v: str) -> str:
        return valid_email(v)


async def add_member(request: Request, tenant_id: int, body: MemberBody) -> User:
    """Shared with the super admin console (developers create a client's first admin)."""
    if problem := password_problem(body.password):
        raise HTTPException(status_code=422, detail=problem)
    user = User(
        email=body.email, name=body.name.strip(), role=body.role, scope="tenant",
        tenant_id=tenant_id, password_hash=hash_password(body.password),
    )  # fmt: skip
    async with _factory(request)() as session:
        session.add(user)
        try:
            await session.commit()
        except IntegrityError as exc:
            raise HTTPException(
                status_code=409, detail="This e-mail already has an account."
            ) from exc
        await session.refresh(user)
    return user


@router.post("/team")
async def create_member(body: MemberBody, access: Admin, request: Request) -> dict[str, Any]:
    user = await add_member(request, access.tenant_id, body)
    await audit(
        _factory(request), access.user, "user.created", tenant_id=access.tenant_id,
        target=user.email, data={"role": user.role},
    )  # fmt: skip
    return data.user_row(user)


class MemberPatch(BaseModel):
    name: str | None = Field(None, max_length=100)
    role: Literal["admin", "manager", "viewer"] | None = None
    active: bool | None = None
    password: str | None = Field(None, max_length=200)


async def patch_member(
    request: Request, tenant_id: int | None, user_id: int, body: MemberPatch, acting_id: int
) -> User:
    if body.password is not None and (problem := password_problem(body.password)):
        raise HTTPException(status_code=422, detail=problem)
    if user_id == acting_id and (body.active is False or body.role not in (None, "admin")):
        raise HTTPException(status_code=422, detail="You cannot lock yourself out.")
    async with _factory(request)() as session:
        user = await session.get(User, user_id)
        if (
            user is None
            or user.scope != "tenant"
            or (tenant_id is not None and user.tenant_id != tenant_id)
        ):
            raise HTTPException(status_code=404, detail="User not found")
        if body.name is not None:
            user.name = body.name.strip()
        if body.role is not None:
            user.role = body.role
        if body.active is not None:
            user.active = body.active
        if body.password:
            user.password_hash = hash_password(body.password)
        await session.commit()
        await session.refresh(user)
    if body.active is False or body.password:
        await end_all_sessions(_factory(request), user_id)
    return user


@router.patch("/team/{user_id}")
async def update_member(
    user_id: int, body: MemberPatch, access: Admin, request: Request
) -> dict[str, Any]:
    user = await patch_member(request, access.tenant_id, user_id, body, access.user.id)
    await audit(
        _factory(request), access.user, "user.updated", tenant_id=access.tenant_id,
        target=user.email, data=body.model_dump(exclude_none=True, exclude={"password"}),
    )  # fmt: skip
    return data.user_row(user)


@router.delete("/team/{user_id}")
async def delete_member(user_id: int, access: Admin, request: Request) -> dict[str, bool]:
    if user_id == access.user.id:
        raise HTTPException(status_code=422, detail="You cannot remove yourself.")
    async with _factory(request)() as session:
        user = await session.get(User, user_id)
        if user is None or user.tenant_id != access.tenant_id:
            raise HTTPException(status_code=404, detail="User not found")
        email = user.email
        await session.delete(user)
        await session.commit()
    await audit(
        _factory(request), access.user, "user.deleted", tenant_id=access.tenant_id, target=email
    )
    return {"ok": True}


# ---------- business profile (the agent facts the client may edit) ----------


def profile_payload(tenant: Tenant, settings: Settings, fields: frozenset[str]) -> dict[str, Any]:
    stored = agent_config.clean(tenant.agent_config).model_dump()
    base = settings  # .env values: what an empty field falls back to
    defaults = {
        "agent_name": base.agent_name, "business_name": base.clinic_name,
        "contact_person": base.clinic_doctor, "greeting": base.agent_greeting,
        "address": base.clinic_address, "pricing": base.clinic_fees, "knowledge": "",
        "open_days": [int(d) for d in base.clinic_open_days.split(",") if d.strip()],
        "sessions": [s.strip() for s in base.clinic_sessions.split(",") if s.strip()],
        "slot_minutes": base.clinic_slot_minutes, "timezone": base.clinic_timezone_name,
        "tone": None, "custom_instructions": "", "system_prompt_override": "",
        "llm_max_tokens": base.llm_max_tokens, "turn_wait_seconds": base.agent_turn_wait_seconds,
        "idle_seconds": base.agent_idle_seconds, "noise_suppression": base.noise_suppression,
    }  # fmt: skip
    return {
        "values": {k: stored.get(k) for k in sorted(fields)},
        "defaults": {k: defaults.get(k) for k in sorted(fields)},
        "editable": sorted(fields),
    }


@router.get("/profile")
async def profile(access: Read, request: Request, settings: SettingsDep) -> dict[str, Any]:
    tenant = await _tenant(request, access.tenant_id)
    return profile_payload(tenant, settings, agent_config.CLIENT_FIELDS)


@router.put("/profile")
async def save_profile(
    changes: dict[str, Any], access: Write, request: Request, settings: SettingsDep
) -> dict[str, Any]:
    async with _factory(request)() as session:
        tenant = await session.get(Tenant, access.tenant_id)
        if tenant is None:
            raise HTTPException(status_code=404)
        try:
            tenant.agent_config = agent_config.merge(
                tenant.agent_config, changes, agent_config.CLIENT_FIELDS
            )
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=_first_error(exc)) from exc
        await session.commit()
        await session.refresh(tenant)
    tenants.forget()
    await audit(
        _factory(request), access.user, "agent.profile_saved", tenant_id=access.tenant_id,
        target="agent", data={"fields": sorted(changes)},
    )  # fmt: skip
    return profile_payload(tenant, settings, agent_config.CLIENT_FIELDS)


def _first_error(exc: ValueError) -> str:
    errors = getattr(exc, "errors", None)
    if callable(errors):
        first = errors()[0]
        where = ".".join(str(p) for p in first.get("loc", ()))
        return f"{where}: {first.get('msg', 'invalid')}" if where else str(first.get("msg"))
    return str(exc)


# ---------- activity and export ----------


@router.get("/activity")
async def activity(access: Admin, request: Request, page: int = 1) -> dict[str, Any]:
    stmt = (
        select(AuditLog)
        .where(AuditLog.tenant_id == access.tenant_id)
        .order_by(AuditLog.created_at.desc(), AuditLog.id.desc())
    )
    async with _factory(request)() as session:
        rows, total = await data.paged(session, stmt, page, 50)
    return {
        "items": [
            {"at": data.iso(a.created_at), "who": a.user_email, "action": a.action,
             "target": a.target, "data": a.data}
            for a in rows
        ],
        "total": total,
    }  # fmt: skip


@router.get("/export/{kind}.csv")
async def export(
    kind: Literal["calls", "leads", "appointments"], access: Read, request: Request
) -> Response:
    out = io.StringIO()
    writer = csv.writer(out)
    async with _factory(request)() as session:
        if kind == "calls":
            calls_ = (
                await session.scalars(
                    select(Call).where(Call.tenant_id == access.tenant_id)
                    .order_by(Call.started_at.desc()).limit(50_000)
                )
            ).all()  # fmt: skip
            writer.writerow(["id", "started_at", "from", "to", "status", "outcome", "seconds",
                             "turns", "avg_response_ms"])  # fmt: skip
            for c in calls_:
                writer.writerow([c.id, data.iso(c.started_at), _cell(c.from_number),
                                 _cell(c.to_number), c.status, c.outcome or "", c.duration_seconds,
                                 c.turn_count, c.avg_response_ms])  # fmt: skip
        elif kind == "leads":
            leads_ = (
                await session.scalars(
                    select(Lead).where(Lead.tenant_id == access.tenant_id).order_by(Lead.id)
                )
            ).all()
            writer.writerow(["id", "name", "phone", "email", "status", "source", "calls",
                             "last_contact_at", "notes"])  # fmt: skip
            for x in leads_:
                writer.writerow([x.id, _cell(x.name), _cell(x.phone), _cell(x.email), x.status,
                                 x.source, x.call_count, data.iso(x.last_contact_at),
                                 _cell(x.notes)])  # fmt: skip
        else:
            appts = (
                await session.scalars(
                    select(Appointment).where(Appointment.tenant_id == access.tenant_id)
                    .order_by(Appointment.slot_start.desc()).limit(50_000)
                )
            ).all()  # fmt: skip
            writer.writerow(["id", "slot_start", "name", "phone", "reason", "doctor", "status",
                             "source"])  # fmt: skip
            for a in appts:
                writer.writerow([a.id, data.iso(a.slot_start), _cell(a.patient_name),
                                 _cell(a.phone), _cell(a.reason or ""), _cell(a.doctor),
                                 a.status, a.source])  # fmt: skip
    await audit(_factory(request), access.user, "export", tenant_id=access.tenant_id, target=kind)
    return Response(
        out.getvalue(),
        media_type="text/csv; charset=utf-8",
        headers={
            "Content-Disposition": f'attachment; filename="{kind}.csv"',
            "Cache-Control": "no-store",
        },
    )


def _cell(value: str | None) -> str:
    """Text a caller said can start with = + - @: a spreadsheet would run it as a formula."""
    text = value or ""
    if re.fullmatch(r"\+?[\d\s()-]+", text):  # a phone number stays as it is
        return text
    return "'" + text if text[:1] in ("=", "+", "-", "@", "\t", "\r") else text
