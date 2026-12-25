"""/api/v1/tenant (Phase 5): recordings, CSV exports, analytics, billing, business profile and
the agent's on/off switch. /api/v1/media serves stored files through signed links."""

import asyncio
import csv
import io
import re
from collections import Counter
from datetime import UTC, datetime, timedelta
from typing import Annotated, Any, Literal
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, Query, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import or_, select

from app.api.v1.auth import Public
from app.api.v1.deps import Factory, Page, Principal, Scope, SettingsDep, paging, require
from app.api.v1.errors import ApiError, not_found
from app.business import tenants as call_routing
from app.db.models import AuditLog, Call, Contact, Invoice, Plan, Tenant
from app.repositories import page_of, sorted_by
from app.schemas import AuditOut, PageOut
from app.services import audit, retention, storage, usage

router = APIRouter(prefix="/tenant", tags=["tenant"])
media = APIRouter(tags=["media"])
CanCalls = Annotated[Principal, require("calls:read")]
CanContacts = Annotated[Principal, require("contacts:read")]
CanAccessLog = Annotated[Principal, require("access_log:read")]


def _aware(dt: datetime) -> datetime:
    return dt if dt.tzinfo else dt.replace(tzinfo=UTC)


async def _tenant(factory: Factory, scope: Scope) -> Tenant:
    async with factory() as session:
        t = await session.get(Tenant, scope.tenant_id)
    if t is None:
        raise not_found("Client")
    return t


# ---------- recordings ----------


@router.get("/calls/{call_id}/recording")
async def recording(
    call_id: int,
    scope: Scope,
    factory: Factory,
    settings: SettingsDep,
    who: CanCalls,
    request: Request,
) -> dict[str, Any]:
    async with factory() as session:
        call = await session.scalar(
            select(Call).where(Call.id == call_id, Call.tenant_id == scope.tenant_id)
        )
    if call is None:
        raise not_found("Call")
    if not call.recording_key or not storage.exists(settings, call.recording_key):
        raise ApiError(404, "no_recording", "This call was not recorded.")
    await audit.viewed(factory, who, request, "phi.recording_played", f"call:{call.id}")
    return {
        "url": storage.signed_url(settings, call.recording_key),
        "duration_ms": call.recording_duration_ms,
        "channels": {"left": "caller", "right": "agent"},
    }


@router.post("/contacts/{contact_id}/erase")
async def erase_patient(
    contact_id: int,
    scope: Scope,
    factory: Factory,
    settings: SettingsDep,
    who: Annotated[Principal, require("patient_data:delete")],
    request: Request,
) -> dict[str, int]:
    """Delete everything about this patient (by their phone number): recordings, transcripts
    and details of their calls, their appointments and patient record. Cannot be undone.
    Owners only. The log keeps that it happened and the counts, not the person."""
    async with factory() as session:
        contact = await session.scalar(
            select(Contact).where(Contact.id == contact_id, Contact.tenant_id == scope.tenant_id)
        )
    if contact is None:
        raise not_found("Contact")
    try:
        out = await retention.erase_patient(factory, settings, scope.tenant_id, contact.phone)
    except ValueError as exc:
        raise ApiError(422, "no_phone", "This patient has no phone number to match.") from exc
    counts = {
        "recordings": out.recordings,
        "calls": out.call_details,
        "appointments": out.appointments,
        "contacts": out.contacts,
    }
    await audit.by(
        factory,
        who,
        "phi.patient_erased",
        target=f"contact:{contact_id}",
        data=counts,
        ip=audit.client_ip(request),
    )
    return counts


@router.get("/access-log", response_model=PageOut[AuditOut])
async def access_log(
    scope: Scope,
    factory: Factory,
    who: CanAccessLog,
    page: Annotated[Page, Depends(paging("-created_at"))],
) -> PageOut[AuditOut]:
    """Who looked at this client's patient data: calls and transcripts, recordings, patients,
    appointments, live calls, exports. Newest first. Owners only."""
    stmt = select(AuditLog).where(
        AuditLog.tenant_id == scope.tenant_id,
        or_(AuditLog.action.like("phi.%"), AuditLog.action.like("export.%")),
    )
    stmt = sorted_by(stmt, page.sort, {"created_at": AuditLog.created_at})
    async with factory() as session:
        rows, total = await page_of(session, stmt, page.offset, page.page_size)
    return PageOut(
        items=[AuditOut.model_validate(a) for a in rows],
        total=total,
        page=page.page,
        page_size=page.page_size,
    )


@media.get("/media/{key:path}")
async def serve_media(
    key: str, exp: int, sig: str, request: Request, settings: SettingsDep, _: Public
) -> Response:
    """A signed link's file, decrypted on the way out. Byte ranges work (the player seeks)."""
    if not storage.verify(settings, key, exp, sig):
        raise ApiError(403, "link_expired", "This link has expired. Reload the page.")
    data = await asyncio.to_thread(storage.get, settings, key)
    if data is None:
        raise not_found("File")
    media_type = "audio/wav" if key.endswith(".wav") else "application/octet-stream"
    headers = {"Cache-Control": "private, max-age=600", "Accept-Ranges": "bytes"}
    wanted = re.fullmatch(r"bytes=(\d*)-(\d*)", request.headers.get("range", "").strip())
    if wanted and (wanted.group(1) or wanted.group(2)):
        size = len(data)
        if wanted.group(1):
            start = int(wanted.group(1))
            end = min(int(wanted.group(2)) if wanted.group(2) else size - 1, size - 1)
        else:  # the last N bytes
            start, end = max(size - int(wanted.group(2)), 0), size - 1
        if start >= size or start > end:
            return Response(status_code=416, headers={"Content-Range": f"bytes */{size}"})
        headers["Content-Range"] = f"bytes {start}-{end}/{size}"
        return Response(data[start : end + 1], 206, headers=headers, media_type=media_type)
    return Response(data, headers=headers, media_type=media_type)


# ---------- exports ----------


def _cell(v: object) -> str:
    """Text that a spreadsheet would run as a formula is neutralised."""
    text = "" if v is None else str(v)
    if text[:1] in ("=", "+", "-", "@") and not text.replace("+", "").replace(" ", "").isdigit():
        return "'" + text
    return text


def _csv(name: str, header: list[str], rows: list[list[object]]) -> Response:
    out = io.StringIO()
    w = csv.writer(out)
    w.writerow(header)
    for r in rows:
        w.writerow([_cell(c) for c in r])
    return Response(
        out.getvalue(),
        media_type="text/csv; charset=utf-8",
        headers={
            "Content-Disposition": f'attachment; filename="{name}"',
            "Cache-Control": "no-store",
        },
    )


@router.get("/exports/calls.csv")
async def export_calls(scope: Scope, factory: Factory, who: CanCalls) -> Response:
    async with factory() as session:
        calls = (
            await session.scalars(
                select(Call)
                .where(Call.tenant_id == scope.tenant_id)
                .order_by(Call.started_at.desc())
                .limit(50_000)
            )
        ).all()
    await audit.by(factory, who, "export.calls")
    return _csv(
        "calls.csv",
        ["id", "started_at", "from", "duration_s", "outcome", "sentiment", "summary", "tags"],
        [
            [
                c.id,
                _aware(c.started_at).isoformat(),
                c.from_number,
                c.duration_seconds,
                c.outcome,
                c.sentiment_label,
                c.summary,
                " ".join(c.tags or []),
            ]
            for c in calls
        ],
    )


@router.get("/exports/contacts.csv")
async def export_contacts(scope: Scope, factory: Factory, who: CanContacts) -> Response:
    async with factory() as session:
        rows = (
            await session.scalars(
                select(Contact).where(Contact.tenant_id == scope.tenant_id).order_by(Contact.id)
            )
        ).all()
    await audit.by(factory, who, "export.contacts")
    return _csv(
        "contacts.csv",
        [
            "id",
            "name",
            "phone",
            "email",
            "status",
            "source",
            "calls",
            "last_contact",
            "tags",
            "notes",
        ],
        [
            [
                c.id,
                c.name,
                c.phone,
                c.email,
                c.status,
                c.source,
                c.call_count,
                _aware(c.last_contact_at).isoformat() if c.last_contact_at else "",
                " ".join(c.tags or []),
                c.notes,
            ]
            for c in rows
        ],
    )


# ---------- analytics ----------


@router.get("/analytics")
async def analytics(
    scope: Scope,
    factory: Factory,
    _: Annotated[Principal, require("tenant:read")],
    days: Annotated[int, Query(ge=7, le=90)] = 30,
) -> dict[str, Any]:
    tenant = await _tenant(factory, scope)
    try:
        tz = ZoneInfo(tenant.timezone)
    except Exception:
        tz = ZoneInfo("UTC")
    since = datetime.now(UTC) - timedelta(days=days)
    async with factory() as session:
        calls = (
            await session.scalars(
                select(Call).where(Call.tenant_id == scope.tenant_id, Call.started_at >= since)
            )
        ).all()
        contacts = (
            (
                await session.execute(
                    select(Contact.status).where(Contact.tenant_id == scope.tenant_id)
                )
            )
            .scalars()
            .all()
        )
    heat = [[0] * 24 for _ in range(7)]
    per_day: Counter[str] = Counter()
    booked_day: Counter[str] = Counter()
    questions: Counter[str] = Counter()
    missed: Counter[str] = Counter()
    for c in calls:
        local = _aware(c.started_at).astimezone(tz)
        heat[local.weekday()][local.hour] += 1
        per_day[local.date().isoformat()] += 1
        if c.outcome == "booked":
            booked_day[local.date().isoformat()] += 1
        q = (c.extracted or {}).get("question") or (c.extracted or {}).get("intent")
        if q:
            questions[str(q)[:80]] += 1
        if c.missed or c.outcome == "silent":
            missed[c.end_reason or "caller said nothing"] += 1
    today = datetime.now(tz).date()
    series = [
        {
            "date": (today - timedelta(days=i)).isoformat(),
            "calls": per_day[(today - timedelta(days=i)).isoformat()],
            "booked": booked_day[(today - timedelta(days=i)).isoformat()],
        }
        for i in range(days - 1, -1, -1)
    ]
    answered = [c for c in calls if not c.missed]
    booked = sum(1 for c in calls if c.outcome == "booked")
    return {
        "days": days,
        "series": series,
        "heatmap": heat,  # [weekday 0=Mon][hour]
        "outcomes": dict(Counter(c.outcome or "unknown" for c in calls)),
        "top_questions": [{"question": q, "count": n} for q, n in questions.most_common(8)],
        "missed_reasons": [{"reason": r, "count": n} for r, n in missed.most_common(6)],
        "conversion": {
            "calls": len(calls),
            "answered": len(answered),
            "booked": booked,
            "booking_rate": round(booked / len(answered), 3) if answered else 0,
            "contacts": len(contacts),
            "converted": sum(1 for s in contacts if s == "converted"),
        },
    }


# ---------- billing, profile, agent status ----------


@router.get("/billing")
async def billing(
    scope: Scope, factory: Factory, _: Annotated[Principal, require("billing:read")]
) -> dict[str, Any]:
    tenant = await _tenant(factory, scope)
    async with factory() as session:
        plan = await session.get(Plan, tenant.plan_key)
        limits = await usage.limits_for(session, tenant)
        used = await usage.minutes_used(session, tenant.id)
        invoices = (
            await session.scalars(
                select(Invoice)
                .where(Invoice.tenant_id == tenant.id)
                .order_by(Invoice.period.desc())
            )
        ).all()
    return {
        "plan": {
            "key": tenant.plan_key,
            "name": plan.name if plan else tenant.plan_key,
            "price_month": plan.price_month if plan else 0,
            "currency": plan.currency if plan else "INR",
            "overage_rate": plan.overage_rate if plan else 0,
        },
        "included_minutes": limits.included_minutes,
        "max_concurrent_calls": limits.max_concurrent_calls,
        "minutes_this_month": used,
        "soft_warning_pct": limits.soft_warning_pct,
        "invoices": [
            {
                "id": i.id,
                "period": i.period,
                "amount": i.amount,
                "currency": i.currency,
                "status": i.status,
            }
            for i in invoices
        ],
    }


class ProfileIn(BaseModel):
    name: str | None = Field(None, min_length=2, max_length=120)
    contact_email: str | None = Field(None, max_length=200)
    timezone: str | None = Field(None, max_length=60)
    # Data retention in days (app/services/retention.py); 0 = keep until deleted by hand.
    recording_retention_days: int | None = Field(None, ge=0, le=3650)
    transcript_retention_days: int | None = Field(None, ge=0, le=3650)


def _profile(t: Tenant) -> dict[str, Any]:
    return {
        "name": t.name,
        "slug": t.slug,
        "industry": t.industry,
        "contact_email": t.contact_email,
        "timezone": t.timezone,
        "agent_status": t.agent_status,
        "plan_key": t.plan_key,
        # 0 = keep until deleted by hand
        "recording_retention_days": t.recording_retention_days or 0,
        "transcript_retention_days": t.transcript_retention_days or 0,
    }


@router.get("/profile")
async def get_profile(
    scope: Scope, factory: Factory, _: Annotated[Principal, require("tenant:read")]
) -> dict[str, Any]:
    return _profile(await _tenant(factory, scope))


@router.patch("/profile")
async def patch_profile(
    body: ProfileIn,
    scope: Scope,
    factory: Factory,
    who: Annotated[Principal, require("profile:write")],
) -> dict[str, Any]:
    changes = body.model_dump(exclude_none=True)
    if "timezone" in changes:
        try:
            ZoneInfo(changes["timezone"])
        except Exception as exc:
            raise ApiError(
                422,
                "invalid_timezone",
                "timezone: unknown time zone",
                {"fields": [{"field": "timezone", "message": "Unknown time zone"}]},
            ) from exc
    async with factory() as session:
        t = await session.get(Tenant, scope.tenant_id)
        assert t is not None
        for k, v in changes.items():
            if k.endswith("_retention_days"):
                v = v or None  # 0 = keep
            setattr(t, k, v.strip() if isinstance(v, str) else v)
        await session.commit()
        await session.refresh(t)
    await audit.by(factory, who, "profile.updated", data=changes)
    return _profile(t)


class AgentStatusIn(BaseModel):
    status: Literal["live", "paused"]


@router.put("/agent-status")
async def set_agent_status(
    body: AgentStatusIn,
    scope: Scope,
    factory: Factory,
    who: Annotated[Principal, require("agent:publish")],
) -> dict[str, str]:
    async with factory() as session:
        t = await session.get(Tenant, scope.tenant_id)
        assert t is not None
        t.agent_status = body.status
        await session.commit()
    call_routing.forget()
    await audit.by(factory, who, f"agent.{body.status}")
    return {"agent_status": body.status}
