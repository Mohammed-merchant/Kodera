"""/api/v1/tenant: a client's own data. Every route takes `Scope` (the tenant from the session,
never from the request), and every query filters on scope.tenant_id; Postgres row-level
security enforces the same rule a second time.

Phase 2: overview, calls, appointments, contacts, members. Phase 5 adds the calendar, analytics,
recordings; Phase 6 the agent; Phase 7 notifications and webhooks.
"""

from collections import Counter
from datetime import UTC, datetime, timedelta
from typing import Annotated, Literal
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError

from app.api.v1.admin import _invite
from app.api.v1.deps import Factory, Page, Principal, Scope, SettingsDep, paging, require
from app.api.v1.errors import ApiError, not_found
from app.business.appointments import normalize_phone
from app.db.models import Appointment, Call, Contact, Tenant, TranscriptTurn, User
from app.repositories import like, page_of, sorted_by
from app.schemas import (
    AppointmentIn,
    AppointmentOut,
    AppointmentPatch,
    CallDetailOut,
    CallOut,
    CallPatch,
    ContactIn,
    ContactOut,
    ContactPatch,
    InviteIn,
    InviteOut,
    MemberPatch,
    Ok,
    OverviewOut,
    PageOut,
    TurnOut,
    UserOut,
)
from app.services import audit, usage
from app.services import auth as auth_service

router = APIRouter(prefix="/tenant", tags=["tenant"])


# One alias per permission: `who: CanCallsRead` checks it and gives the Principal.
CanAppointmentsRead = Annotated[Principal, require("appointments:read")]
CanAppointmentsWrite = Annotated[Principal, require("appointments:write")]
CanCallsRead = Annotated[Principal, require("calls:read")]
CanCallsWrite = Annotated[Principal, require("calls:write")]
CanContactsDelete = Annotated[Principal, require("contacts:delete")]
CanContactsRead = Annotated[Principal, require("contacts:read")]
CanContactsWrite = Annotated[Principal, require("contacts:write")]
CanMembersRead = Annotated[Principal, require("members:read")]
CanMembersWrite = Annotated[Principal, require("members:write")]
CanTenantRead = Annotated[Principal, require("tenant:read")]


async def _tenant(factory: Factory, scope: Scope) -> Tenant:
    async with factory() as session:
        tenant = await session.get(Tenant, scope.tenant_id)
    if tenant is None:
        raise not_found("Client")
    return tenant


def _tz(tenant: Tenant) -> ZoneInfo:
    try:
        return ZoneInfo(tenant.timezone)
    except Exception:
        return ZoneInfo("UTC")


def _aware(dt: datetime) -> datetime:
    return dt if dt.tzinfo else dt.replace(tzinfo=UTC)


# ---------- overview ----------


@router.get("/overview", response_model=OverviewOut)
async def overview(
    scope: Scope,
    factory: Factory,
    _: CanTenantRead,
    days: Annotated[int, Query(ge=1, le=90)] = 30,
) -> OverviewOut:
    tenant = await _tenant(factory, scope)
    tz = _tz(tenant)
    since = datetime.now(UTC) - timedelta(days=days)
    async with factory() as session:
        rows = (
            await session.execute(
                select(
                    Call.started_at,
                    Call.outcome,
                    Call.duration_seconds,
                    Call.avg_response_ms,
                    Call.missed,
                    Call.sentiment_label,
                ).where(Call.tenant_id == scope.tenant_id, Call.started_at >= since)
            )
        ).all()
        new_contacts = await session.scalar(
            select(func.count())
            .select_from(Contact)
            .where(Contact.tenant_id == scope.tenant_id, Contact.created_at >= since)
        )
        limits = await usage.limits_for(session, tenant)
        used = await usage.minutes_used(session, scope.tenant_id)
    today = datetime.now(tz).date()
    first = today - timedelta(days=days - 1)
    buckets: dict[str, Counter[str]] = {
        (first + timedelta(days=i)).isoformat(): Counter() for i in range(days)
    }
    for started, outcome, *_rest in rows:
        key = _aware(started).astimezone(tz).date().isoformat()
        if key in buckets:
            buckets[key]["calls"] += 1
            buckets[key]["booked"] += outcome == "booked"
    durations = [r[2] for r in rows if r[2] is not None]
    replies = [r[3] for r in rows if r[3] is not None]
    return OverviewOut(
        days=days,
        calls=len(rows),
        missed=sum(1 for r in rows if r[4]),
        answered=sum(1 for r in rows if not r[4]),
        booked=sum(1 for r in rows if r[1] == "booked"),
        contacts_new=int(new_contacts or 0),
        avg_duration_seconds=round(sum(durations) / len(durations)) if durations else 0,
        avg_response_ms=round(sum(replies) / len(replies)) if replies else None,
        minutes_this_month=used,
        included_minutes=limits.included_minutes,
        agent_status=tenant.agent_status,
        series=[
            {"date": d, "calls": c["calls"], "booked": c["booked"]} for d, c in buckets.items()
        ],
        outcomes=dict(Counter(r[1] or "unknown" for r in rows)),
        sentiment=dict(Counter(r[5] for r in rows if r[5])),
    )


# ---------- calls ----------

CALL_SORTS = {"started_at": Call.started_at, "duration": Call.duration_seconds}


@router.get("/calls", response_model=PageOut[CallOut])
async def list_calls(
    scope: Scope,
    factory: Factory,
    _: CanCallsRead,
    page: Annotated[Page, Depends(paging("-started_at"))],
    q: Annotated[str, Query(max_length=80)] = "",
    outcome: str = "",
    sentiment: str = "",
    reviewed: bool | None = None,
    date_from: datetime | None = None,
    date_to: datetime | None = None,
) -> PageOut[CallOut]:
    stmt = select(Call).where(Call.tenant_id == scope.tenant_id)
    if q.strip():
        pattern = like(q)
        stmt = stmt.where(
            or_(
                Call.from_number.like(pattern),
                Call.summary.ilike(pattern),
                Call.id.in_(
                    select(TranscriptTurn.call_id).where(
                        TranscriptTurn.tenant_id == scope.tenant_id,
                        TranscriptTurn.text.ilike(pattern),
                    )
                ),
            )
        )
    if outcome:
        stmt = stmt.where(Call.outcome == outcome)
    if sentiment:
        stmt = stmt.where(Call.sentiment_label == sentiment)
    if reviewed is not None:
        stmt = stmt.where(Call.reviewed_at.is_not(None) if reviewed else Call.reviewed_at.is_(None))
    if date_from:
        stmt = stmt.where(Call.started_at >= date_from)
    if date_to:
        stmt = stmt.where(Call.started_at < date_to)
    stmt = sorted_by(stmt, page.sort, CALL_SORTS)
    async with factory() as session:
        rows, total = await page_of(session, stmt, page.offset, page.page_size)
    return PageOut(
        items=[CallOut.model_validate(c) for c in rows],
        total=total,
        page=page.page,
        page_size=page.page_size,
    )


async def _call(factory: Factory, scope: Scope, call_id: int) -> Call:
    async with factory() as session:
        row = await session.scalar(
            select(Call).where(Call.id == call_id, Call.tenant_id == scope.tenant_id)
        )
    if row is None:
        raise not_found("Call")
    return row


@router.get("/calls/{call_id}", response_model=CallDetailOut)
async def get_call(
    call_id: int,
    scope: Scope,
    factory: Factory,
    who: CanCallsRead,
    request: Request,
) -> CallDetailOut:
    call = await _call(factory, scope, call_id)
    # The call with its transcript and summary: patient data (access log).
    await audit.viewed(factory, who, request, "phi.call_viewed", f"call:{call.id}")
    async with factory() as session:
        turns = (
            await session.scalars(
                select(TranscriptTurn)
                .where(
                    TranscriptTurn.call_id == call.id, TranscriptTurn.tenant_id == scope.tenant_id
                )
                .order_by(TranscriptTurn.created_at, TranscriptTurn.id)
            )
        ).all()
        appts = (
            await session.scalars(
                select(Appointment).where(
                    Appointment.tenant_id == scope.tenant_id,
                    or_(
                        Appointment.call_id == call.id,
                        Appointment.booked_via_call == call.provider_call_id,
                    ),
                )
            )
        ).all()
        contact = await session.scalar(
            select(Contact).where(
                Contact.tenant_id == scope.tenant_id, Contact.phone == (call.from_number or "")
            )
        )
    return CallDetailOut(
        call=CallOut.model_validate(call),
        extracted=call.extracted or {},
        sentiment=call.sentiment,
        cost={
            "telephony": call.cost_telephony,
            "stt": call.cost_stt,
            "llm": call.cost_llm,
            "tts": call.cost_tts,
            "total": call.cost_telephony + call.cost_stt + call.cost_llm + call.cost_tts,
        },
        turns=[TurnOut.model_validate(t) for t in turns],
        appointments=[AppointmentOut.model_validate(a) for a in appts],
        contact=ContactOut.model_validate(contact) if contact else None,
    )


@router.patch("/calls/{call_id}", response_model=CallOut)
async def update_call(
    call_id: int,
    body: CallPatch,
    scope: Scope,
    factory: Factory,
    who: CanCallsWrite,
) -> CallOut:
    async with factory() as session:
        call = await session.scalar(
            select(Call).where(Call.id == call_id, Call.tenant_id == scope.tenant_id)
        )
        if call is None:
            raise not_found("Call")
        if body.reviewed is not None:
            call.reviewed_at = datetime.now(UTC) if body.reviewed else None
            call.reviewed_by = who.user_id if body.reviewed else None
        if body.tags is not None:
            call.tags = sorted({t.strip()[:30] for t in body.tags if t.strip()})
        await session.commit()
        await session.refresh(call)
    return CallOut.model_validate(call)


# ---------- appointments ----------


@router.get("/appointments", response_model=PageOut[AppointmentOut])
async def list_appointments(
    scope: Scope,
    factory: Factory,
    _: CanAppointmentsRead,
    page: Annotated[Page, Depends(paging("slot_start"))],
    view: Literal["upcoming", "past", "cancelled", "all"] = "upcoming",
    q: Annotated[str, Query(max_length=80)] = "",
    date_from: datetime | None = None,
    date_to: datetime | None = None,
) -> PageOut[AppointmentOut]:
    now = datetime.now(UTC)
    stmt = select(Appointment).where(Appointment.tenant_id == scope.tenant_id)
    if view == "upcoming":
        stmt = stmt.where(Appointment.status == "booked", Appointment.slot_start >= now)
    elif view == "past":
        stmt = stmt.where(Appointment.status != "cancelled", Appointment.slot_start < now)
    elif view == "cancelled":
        stmt = stmt.where(Appointment.status == "cancelled")
    if date_from:
        stmt = stmt.where(Appointment.slot_start >= date_from)
    if date_to:
        stmt = stmt.where(Appointment.slot_start < date_to)
    if q.strip():
        stmt = stmt.where(
            or_(Appointment.patient_name.ilike(like(q)), Appointment.phone.like(like(q)))
        )
    stmt = sorted_by(
        stmt,
        page.sort,
        {"slot_start": Appointment.slot_start, "created_at": Appointment.created_at},
    )
    async with factory() as session:
        rows, total = await page_of(session, stmt, page.offset, page.page_size)
    return PageOut(
        items=[AppointmentOut.model_validate(a) for a in rows],
        total=total,
        page=page.page,
        page_size=page.page_size,
    )


@router.get("/appointments/{appt_id}", response_model=AppointmentOut)
async def get_appointment(
    appt_id: int,
    scope: Scope,
    factory: Factory,
    who: CanAppointmentsRead,
    request: Request,
) -> AppointmentOut:
    async with factory() as session:
        row = await session.scalar(
            select(Appointment).where(
                Appointment.id == appt_id, Appointment.tenant_id == scope.tenant_id
            )
        )
    if row is None:
        raise not_found("Appointment")
    await audit.viewed(factory, who, request, "phi.appointment_viewed", f"appointment:{row.id}")
    return AppointmentOut.model_validate(row)


def _utc(slot: datetime, tenant: Tenant) -> datetime:
    return (slot if slot.tzinfo else slot.replace(tzinfo=_tz(tenant))).astimezone(UTC)


@router.post("/appointments", response_model=AppointmentOut, status_code=201)
async def create_appointment(
    body: AppointmentIn,
    scope: Scope,
    factory: Factory,
    who: CanAppointmentsWrite,
) -> AppointmentOut:
    tenant = await _tenant(factory, scope)
    row = Appointment(
        tenant_id=scope.tenant_id,
        patient_name=body.patient_name.strip(),
        phone=normalize_phone(body.phone) or body.phone.strip(),
        reason=body.reason.strip() or None,
        doctor=body.doctor.strip(),
        slot_start=_utc(body.slot_start, tenant),
        source="manual",
    )
    async with factory() as session:
        session.add(row)
        try:
            await session.commit()
        except IntegrityError as exc:
            raise ApiError(409, "slot_taken", "That time is already booked.") from exc
        await session.refresh(row)
    await audit.by(factory, who, "appointment.created", target=f"appointment:{row.id}")
    return AppointmentOut.model_validate(row)


@router.patch("/appointments/{appt_id}", response_model=AppointmentOut)
async def update_appointment(
    appt_id: int,
    body: AppointmentPatch,
    scope: Scope,
    factory: Factory,
    who: CanAppointmentsWrite,
) -> AppointmentOut:
    tenant = await _tenant(factory, scope)
    changes: dict[str, object] = {}
    async with factory() as session:
        row = await session.scalar(
            select(Appointment).where(
                Appointment.id == appt_id, Appointment.tenant_id == scope.tenant_id
            )
        )
        if row is None:
            raise not_found("Appointment")
        if body.status and body.status != row.status:
            changes["status"] = [row.status, body.status]
            row.status = body.status
        if body.slot_start is not None:
            new = _utc(body.slot_start, tenant)
            changes["slot_start"] = [_aware(row.slot_start).isoformat(), new.isoformat()]
            row.slot_start = new
        if body.reason is not None:
            row.reason = body.reason.strip() or None
        try:
            await session.commit()
        except IntegrityError as exc:
            raise ApiError(409, "slot_taken", "That time is already booked.") from exc
        await session.refresh(row)
    await audit.by(
        factory, who, "appointment.updated", target=f"appointment:{appt_id}", data=changes
    )
    return AppointmentOut.model_validate(row)


# ---------- contacts ----------


@router.get("/contacts", response_model=PageOut[ContactOut])
async def list_contacts(
    scope: Scope,
    factory: Factory,
    _: CanContactsRead,
    page: Annotated[Page, Depends(paging("-last_contact_at"))],
    q: Annotated[str, Query(max_length=80)] = "",
    status: str = "",
) -> PageOut[ContactOut]:
    stmt = select(Contact).where(Contact.tenant_id == scope.tenant_id)
    if status:
        stmt = stmt.where(Contact.status == status)
    if q.strip():
        stmt = stmt.where(
            or_(
                Contact.name.ilike(like(q)),
                Contact.phone.like(like(q)),
                Contact.email.ilike(like(q)),
            )
        )
    stmt = sorted_by(
        stmt,
        page.sort,
        {
            "last_contact_at": Contact.last_contact_at,
            "created_at": Contact.created_at,
            "name": Contact.name,
        },
    )
    async with factory() as session:
        rows, total = await page_of(session, stmt, page.offset, page.page_size)
    return PageOut(
        items=[ContactOut.model_validate(c) for c in rows],
        total=total,
        page=page.page,
        page_size=page.page_size,
    )


async def _contact(session: object, scope: Scope, contact_id: int) -> Contact:
    row = await session.scalar(  # type: ignore[attr-defined]
        select(Contact).where(Contact.id == contact_id, Contact.tenant_id == scope.tenant_id)
    )
    if row is None:
        raise not_found("Contact")
    return row  # type: ignore[no-any-return]


@router.get("/contacts/{contact_id}", response_model=ContactOut)
async def get_contact(
    contact_id: int,
    scope: Scope,
    factory: Factory,
    who: CanContactsRead,
    request: Request,
) -> ContactOut:
    async with factory() as session:
        out = ContactOut.model_validate(await _contact(session, scope, contact_id))
    await audit.viewed(factory, who, request, "phi.contact_viewed", f"contact:{contact_id}")
    return out


@router.post("/contacts", response_model=ContactOut, status_code=201)
async def create_contact(
    body: ContactIn,
    scope: Scope,
    factory: Factory,
    who: CanContactsWrite,
) -> ContactOut:
    row = Contact(
        tenant_id=scope.tenant_id,
        source="manual",
        call_count=0,
        **{**body.model_dump(), "name": body.name.strip(), "phone": body.phone.strip()},
    )
    async with factory() as session:
        session.add(row)
        try:
            await session.commit()
        except IntegrityError as exc:
            raise ApiError(
                409, "contact_exists", "A contact with this phone already exists."
            ) from exc
        await session.refresh(row)
    await audit.by(factory, who, "contact.created", target=f"contact:{row.id}")
    return ContactOut.model_validate(row)


@router.patch("/contacts/{contact_id}", response_model=ContactOut)
async def update_contact(
    contact_id: int,
    body: ContactPatch,
    scope: Scope,
    factory: Factory,
    who: CanContactsWrite,
) -> ContactOut:
    changes = body.model_dump(exclude_none=True)
    async with factory() as session:
        row = await _contact(session, scope, contact_id)
        for key, value in changes.items():
            setattr(row, key, value)
        await session.commit()
        await session.refresh(row)
    await audit.by(
        factory,
        who,
        "contact.updated",
        target=f"contact:{contact_id}",
        data={k: v for k, v in changes.items() if k != "notes"},
    )
    return ContactOut.model_validate(row)


@router.delete("/contacts/{contact_id}", response_model=Ok)
async def delete_contact(
    contact_id: int,
    scope: Scope,
    factory: Factory,
    who: CanContactsDelete,
) -> Ok:
    async with factory() as session:
        await session.delete(await _contact(session, scope, contact_id))
        await session.commit()
    await audit.by(factory, who, "contact.deleted", target=f"contact:{contact_id}")
    return Ok()


# ---------- members ----------


@router.get("/members", response_model=list[UserOut])
async def members(
    scope: Scope,
    factory: Factory,
    _: CanMembersRead,
) -> list[UserOut]:
    async with factory() as session:
        rows = (
            await session.scalars(
                select(User).where(User.tenant_id == scope.tenant_id).order_by(User.id)
            )
        ).all()
    return [UserOut.model_validate(u) for u in rows]


@router.post("/members/invitations", response_model=InviteOut, status_code=201)
async def invite_member(
    body: InviteIn,
    scope: Scope,
    factory: Factory,
    settings: SettingsDep,
    who: CanMembersWrite,
) -> InviteOut:
    tenant = await _tenant(factory, scope)
    invite = await _invite(factory, settings, tenant, body.email, body.role, who)
    await audit.by(factory, who, "user.invited", target=body.email, data={"role": body.role})
    return invite


@router.patch("/members/{user_id}", response_model=UserOut)
async def update_member(
    user_id: int,
    body: MemberPatch,
    scope: Scope,
    factory: Factory,
    who: CanMembersWrite,
) -> UserOut:
    if user_id == who.user_id and (body.active is False or body.role not in (None, "tenant_owner")):
        raise ApiError(422, "self_lockout", "You cannot remove your own access.")
    async with factory() as session:
        row = await session.scalar(
            select(User).where(User.id == user_id, User.tenant_id == scope.tenant_id)
        )
        if row is None:
            raise not_found("Member")
        for key, value in body.model_dump(exclude_none=True).items():
            setattr(row, key, value)
        await session.commit()
        await session.refresh(row)
    if body.active is False:
        await auth_service.revoke_user(factory, user_id)
    await audit.by(
        factory, who, "user.updated", target=row.email, data=body.model_dump(exclude_none=True)
    )
    return UserOut.model_validate(row)


@router.post("/members/{user_id}/two-factor/reset", response_model=UserOut)
async def reset_member_two_factor(
    user_id: int,
    scope: Scope,
    factory: Factory,
    who: CanMembersWrite,
) -> UserOut:
    """A member lost their phone: switch their two-step sign-in off so they can sign in with
    the password and set it up again. Your own: use Settings (needs your code)."""
    if user_id == who.user_id:
        raise ApiError(422, "own_account", "Switch your own off in Settings.")
    async with factory() as session, session.begin():
        row = await session.scalar(
            select(User).where(User.id == user_id, User.tenant_id == scope.tenant_id)
        )
        if row is None:
            raise not_found("Member")
        row.totp_secret, row.totp_last_step = None, None
    await audit.by(factory, who, "user.two_factor_reset", target=row.email)
    return UserOut.model_validate(row)


@router.delete("/members/{user_id}", response_model=Ok)
async def remove_member(
    user_id: int,
    scope: Scope,
    factory: Factory,
    who: CanMembersWrite,
) -> Ok:
    if user_id == who.user_id:
        raise ApiError(422, "self_lockout", "You cannot remove yourself.")
    async with factory() as session:
        row = await session.scalar(
            select(User).where(User.id == user_id, User.tenant_id == scope.tenant_id)
        )
        if row is None:
            raise not_found("Member")
        email = row.email
        await session.delete(row)
        await session.commit()
    await audit.by(factory, who, "user.removed", target=email)
    return Ok()
