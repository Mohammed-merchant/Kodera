"""/api/v1/tenant: outbound calling campaigns and the do-not-call list
(app/services/campaigns.py has the queue).

    POST   /campaigns/parse?filename=       a file (raw body) -> the numbers found in it
    POST   /campaigns                       create (numbers, message, schedule, window)
    GET    /campaigns                       list with progress
    GET    /campaigns/{id}                  one, with progress
    GET    /campaigns/{id}/contacts         its numbers and their results
    POST   /campaigns/{id}/pause|resume|cancel
    GET / POST / DELETE  /do-not-call       numbers no campaign ever calls

Reading: campaigns:read (every role). Changing: campaigns:write (owners and managers).
"""

import re
from datetime import UTC, datetime
from typing import Annotated, Any, Literal
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel, Field, field_validator, model_validator
from sqlalchemy import delete, select, update

from app.api.v1.deps import Factory, Page, Principal, Scope, paging, require
from app.api.v1.errors import ApiError, not_found
from app.db.models import Campaign, CampaignContact, DoNotCall, Plan, Tenant
from app.repositories import page_of, sorted_by
from app.schemas import Model, PageOut
from app.services import audit, campaigns, twilio_account

router = APIRouter(prefix="/tenant", tags=["tenant"])
CanRead = Annotated[Principal, require("campaigns:read")]
CanWrite = Annotated[Principal, require("campaigns:write")]
HHMM = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")


def _err(exc: campaigns.CampaignError) -> ApiError:
    return ApiError(exc.status, exc.code, exc.message)


async def _tenant(factory: Factory, scope: Scope) -> Tenant:
    async with factory() as session:
        t = await session.get(Tenant, scope.tenant_id)
    assert t is not None
    return t


def _country(tz: str) -> str:
    """Numbers without a country code get the client's: +1 in the Americas, else +91."""
    return "1" if tz.startswith("America/") else "91"


# ---------- reading a file ----------


class ParsedOut(BaseModel):
    phone: str
    name: str
    raw: str
    valid: bool
    reason: str


class ParseOut(BaseModel):
    numbers: list[ParsedOut]
    valid: int
    invalid: int
    duplicates: int
    blocked: int  # valid, but on the do-not-call list


@router.post("/campaigns/parse", response_model=ParseOut)
async def parse_file(
    request: Request,
    scope: Scope,
    factory: Factory,
    who: CanWrite,
    filename: Annotated[str, Query(min_length=1, max_length=200)],
) -> ParseOut:
    """The file is the raw request body (Excel .xlsx, CSV or text), at most 2 MB."""
    if int(request.headers.get("content-length") or 0) > campaigns.MAX_FILE_BYTES:
        raise ApiError(413, "file_too_large", "Files can be at most 2 MB.")
    tenant = await _tenant(factory, scope)
    try:
        rows = campaigns.parse_numbers(filename, await request.body(), _country(tenant.timezone))
    except campaigns.CampaignError as exc:
        raise _err(exc) from exc
    async with factory() as session:
        blocked = set(
            (
                await session.scalars(
                    select(DoNotCall.phone).where(DoNotCall.tenant_id == scope.tenant_id)
                )
            ).all()
        )
    out = [ParsedOut(**r.__dict__) for r in rows]
    for r in out:
        if r.valid and r.phone in blocked:
            r.valid, r.reason = False, "do_not_call"
    return ParseOut(
        numbers=out,
        valid=sum(r.valid for r in out),
        invalid=sum(r.reason == "invalid" for r in out),
        duplicates=sum(r.reason == "duplicate" for r in out),
        blocked=sum(r.reason == "do_not_call" for r in out),
    )


# ---------- campaigns ----------


class NumberIn(BaseModel):
    phone: str = Field(max_length=32)
    name: str = Field("", max_length=100)


class CampaignIn(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    opening: str = Field(min_length=5, max_length=400)
    instructions: str = Field("", max_length=4000)
    start_at: datetime  # without an offset: the client's own clock
    call_days: list[int] = Field(default_factory=lambda: [0, 1, 2, 3, 4, 5], min_length=1)
    window_start: str = "10:00"
    window_end: str = "19:00"
    max_concurrent: int = Field(1, ge=1, le=10)
    max_attempts: int = Field(2, ge=1, le=5)
    retry_minutes: int = Field(60, ge=15, le=1440)
    numbers: list[NumberIn] = Field(min_length=1, max_length=campaigns.MAX_NUMBERS)

    @field_validator("call_days")
    @classmethod
    def _days(cls, v: list[int]) -> list[int]:
        if not all(0 <= d <= 6 for d in v):
            raise ValueError("days are 0 (Monday) to 6 (Sunday)")
        return sorted(set(v))

    @model_validator(mode="after")
    def _window(self) -> "CampaignIn":
        if not (HHMM.match(self.window_start) and HHMM.match(self.window_end)):
            raise ValueError("calling hours are like 10:00")
        if self.window_start >= self.window_end:
            raise ValueError("the calling window must end after it starts")
        return self


class CampaignOut(Model):
    id: int
    name: str
    opening: str
    instructions: str
    status: str
    start_at: datetime
    call_days: list[int]
    window_start: str
    window_end: str
    max_concurrent: int
    max_attempts: int
    retry_minutes: int
    created_at: datetime
    finished_at: datetime | None
    stats: dict[str, int] = Field(default_factory=dict)


class ContactOut(Model):
    id: int
    phone: str
    name: str
    status: str
    attempts: int
    next_attempt_at: datetime | None
    last_called_at: datetime | None
    duration_seconds: int | None
    note: str


async def _get(factory: Factory, scope: Scope, campaign_id: int) -> CampaignOut:
    async with factory() as session:
        c = await session.scalar(
            select(Campaign).where(
                Campaign.id == campaign_id, Campaign.tenant_id == scope.tenant_id
            )
        )
        if c is None:
            raise not_found("Campaign")
        out = CampaignOut.model_validate(c)
        out.stats = await campaigns.stats(session, c.id)
    return out


@router.post("/campaigns", response_model=CampaignOut, status_code=201)
async def create_campaign(
    body: CampaignIn, scope: Scope, factory: Factory, who: CanWrite
) -> CampaignOut:
    tenant = await _tenant(factory, scope)
    async with factory() as session:
        plan = await session.get(Plan, tenant.plan_key)
    if plan is not None and body.max_concurrent > plan.max_concurrent_calls:
        raise ApiError(
            422, "over_plan", f"Your plan allows {plan.max_concurrent_calls} calls at once."
        )
    start = body.start_at
    if start.tzinfo is None:
        start = start.replace(tzinfo=ZoneInfo(tenant.timezone or "Asia/Kolkata"))
    data = body.model_dump(exclude={"numbers", "start_at"})
    try:
        c = await campaigns.create(
            factory, scope.tenant_id, {**data, "start_at": start.astimezone(UTC)},
            [n.model_dump() for n in body.numbers], who.user_id,
        )  # fmt: skip
    except campaigns.CampaignError as exc:
        raise _err(exc) from exc
    await audit.by(factory, who, "campaign.created", target=f"campaign:{c.id}",
                   data={"numbers": len(body.numbers), "start_at": start.isoformat()})  # fmt: skip
    return await _get(factory, scope, c.id)


@router.get("/campaigns", response_model=list[CampaignOut])
async def list_campaigns(scope: Scope, factory: Factory, who: CanRead) -> list[CampaignOut]:
    async with factory() as session:
        rows = (
            await session.scalars(
                select(Campaign).where(Campaign.tenant_id == scope.tenant_id)
                .order_by(Campaign.created_at.desc()).limit(200)
            )
        ).all()  # fmt: skip
        out = []
        for c in rows:
            item = CampaignOut.model_validate(c)
            item.stats = await campaigns.stats(session, c.id)
            out.append(item)
    return out


@router.get("/campaigns/{campaign_id}", response_model=CampaignOut)
async def get_campaign(
    campaign_id: int, scope: Scope, factory: Factory, who: CanRead
) -> CampaignOut:
    return await _get(factory, scope, campaign_id)


@router.get("/campaigns/{campaign_id}/contacts", response_model=PageOut[ContactOut])
async def campaign_contacts(
    campaign_id: int,
    scope: Scope,
    factory: Factory,
    who: CanRead,
    page: Annotated[Page, Depends(paging("id"))],
    status: str = "",
) -> PageOut[ContactOut]:
    await _get(factory, scope, campaign_id)  # 404 for another client's campaign
    stmt = select(CampaignContact).where(
        CampaignContact.campaign_id == campaign_id, CampaignContact.tenant_id == scope.tenant_id
    )
    if status:
        stmt = stmt.where(CampaignContact.status == status)
    stmt = sorted_by(stmt, page.sort, {"id": CampaignContact.id, "status": CampaignContact.status})
    async with factory() as session:
        rows, total = await page_of(session, stmt, page.offset, page.page_size)
    return PageOut(items=[ContactOut.model_validate(r) for r in rows], total=total,
                   page=page.page, page_size=page.page_size)  # fmt: skip


# Which status each action may change, and to what.
ACTIONS: dict[str, tuple[tuple[str, ...], str]] = {
    "pause": (("scheduled", "running"), "paused"),
    "resume": (("paused",), "running"),
    "cancel": (("scheduled", "running", "paused"), "cancelled"),
}


@router.post("/campaigns/{campaign_id}/{action}", response_model=CampaignOut)
async def control_campaign(
    campaign_id: int,
    action: Literal["pause", "resume", "cancel"],
    scope: Scope,
    factory: Factory,
    who: CanWrite,
) -> CampaignOut:
    allowed_from, to = ACTIONS[action]
    async with factory() as session, session.begin():
        c = await session.scalar(
            select(Campaign).where(
                Campaign.id == campaign_id, Campaign.tenant_id == scope.tenant_id
            )
        )
        if c is None:
            raise not_found("Campaign")
        if c.status not in allowed_from:
            raise ApiError(409, "bad_state", f"A {c.status} campaign cannot be {action}d.")
        c.status = to
        if to == "cancelled":
            c.finished_at = datetime.now(UTC)
    await audit.by(factory, who, f"campaign.{action}", target=f"campaign:{campaign_id}")
    return await _get(factory, scope, campaign_id)


# ---------- do not call ----------


class DncIn(BaseModel):
    phone: str = Field(max_length=32)
    reason: str = Field("", max_length=120)


class DncOut(Model):
    id: int
    phone: str
    reason: str
    created_at: datetime


@router.get("/do-not-call", response_model=list[DncOut])
async def list_dnc(scope: Scope, factory: Factory, who: CanRead) -> list[DncOut]:
    async with factory() as session:
        rows = (
            await session.scalars(
                select(DoNotCall).where(DoNotCall.tenant_id == scope.tenant_id)
                .order_by(DoNotCall.created_at.desc()).limit(5000)
            )
        ).all()  # fmt: skip
    return [DncOut.model_validate(r) for r in rows]


@router.post("/do-not-call", response_model=DncOut, status_code=201)
async def add_dnc(body: DncIn, scope: Scope, factory: Factory, who: CanWrite) -> DncOut:
    tenant = await _tenant(factory, scope)
    phone = twilio_account.e164(body.phone, _country(tenant.timezone))
    if len(phone) < 11:
        raise ApiError(422, "invalid_number", "Enter a full phone number.")
    async with factory() as session, session.begin():
        row = await session.scalar(
            select(DoNotCall).where(
                DoNotCall.tenant_id == scope.tenant_id, DoNotCall.phone == phone
            )
        )
        if row is None:
            row = DoNotCall(tenant_id=scope.tenant_id, phone=phone, reason=body.reason.strip())
            session.add(row)
        # Numbers still waiting in a campaign are skipped from now on.
        await session.execute(
            update(CampaignContact)
            .where(CampaignContact.tenant_id == scope.tenant_id, CampaignContact.phone == phone,
                   CampaignContact.status == "pending")
            .values(status="skipped", note="On the do-not-call list")
        )  # fmt: skip
        await session.flush()
        out = DncOut.model_validate(row)
    await audit.by(factory, who, "do_not_call.added", target=phone[-4:])
    return out


@router.delete("/do-not-call/{dnc_id}", response_model=dict[str, Any])
async def remove_dnc(dnc_id: int, scope: Scope, factory: Factory, who: CanWrite) -> dict[str, Any]:
    async with factory() as session, session.begin():
        done = await session.execute(
            delete(DoNotCall).where(DoNotCall.id == dnc_id, DoNotCall.tenant_id == scope.tenant_id)
        )
    if not done.rowcount:  # type: ignore[attr-defined]
        raise not_found("Number")
    await audit.by(factory, who, "do_not_call.removed", target=str(dnc_id))
    return {"ok": True}
