"""Demo requests from the marketing site.

    POST  /api/v1/public/demo-requests          anyone (the "Book a demo" form)
    GET   /api/v1/admin/demo-requests           platform staff (platform:read)
    PATCH /api/v1/admin/demo-requests/{id}      new / contacted / won / lost (tenants:write)

Spam: a hidden "website" field that people never fill (bots do: accepted, not saved), and at
most 5 requests per IP an hour. The platform owner gets an e-mail when SMTP is set up.
"""

import re
from datetime import datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select

from app.api.v1.auth import Public
from app.api.v1.deps import Factory, Page, Principal, RedisDep, SettingsDep, paging, require
from app.api.v1.errors import ApiError, not_found
from app.core import ratelimit
from app.core.logging import get_logger
from app.db.models import DemoRequest
from app.repositories import page_of, sorted_by
from app.schemas import Model, PageOut
from app.services import audit, mail

log = get_logger(__name__)
public = APIRouter(prefix="/public", tags=["public"])
router = APIRouter(prefix="/admin", tags=["admin"])

PER_IP_PER_HOUR = 5
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
Status = Literal["new", "contacted", "won", "lost"]


class DemoRequestIn(BaseModel):
    name: str = Field(min_length=2, max_length=100)
    email: str = Field(max_length=200)
    phone: str = Field("", max_length=32)
    company: str = Field("", max_length=120)
    industry: str = Field("", max_length=40)
    calls_per_month: str = Field("", max_length=20)
    message: str = Field("", max_length=1000)
    source: str = Field("", max_length=200)
    website: str = Field("", max_length=200)  # honeypot: hidden from people

    @field_validator("email")
    @classmethod
    def _email(cls, v: str) -> str:
        v = v.strip().lower()
        if not EMAIL_RE.match(v):
            raise ValueError("enter a valid e-mail address")
        return v

    @field_validator("phone")
    @classmethod
    def _phone(cls, v: str) -> str:
        v = v.strip()
        if v and (sum(c.isdigit() for c in v) < 7 or any(c not in "+0123456789 ()-" for c in v)):
            raise ValueError("enter a phone number with country code")
        return v


class DemoRequestOut(Model):
    id: int
    name: str
    email: str
    phone: str
    company: str
    industry: str
    calls_per_month: str
    message: str
    source: str
    status: str
    created_at: datetime


class DemoRequestPatch(BaseModel):
    status: Status


@public.post("/demo-requests", status_code=201)
async def create_demo_request(
    body: DemoRequestIn,
    request: Request,
    factory: Factory,
    redis: RedisDep,
    settings: SettingsDep,
    _: Public,
) -> dict[str, bool]:
    ip = audit.client_ip(request)
    if not await ratelimit.hit(redis, f"demo:ip:{ip}", PER_IP_PER_HOUR, 3600):
        raise ApiError(429, "rate_limited", "Too many requests. Try again in an hour.")
    if body.website.strip():  # a bot filled the hidden field: say yes, save nothing
        log.info("demo_request_honeypot")
        return {"ok": True}
    data = body.model_dump(exclude={"website"})
    data = {k: v.strip() if isinstance(v, str) else v for k, v in data.items()}
    async with factory() as session, session.begin():
        session.add(DemoRequest(**data, ip=ip[:64]))
    log.info("demo_request_received", industry=data["industry"])
    if settings.platform_owner_email:
        await mail.send(
            settings.platform_owner_email,
            f"New demo request: {data['company'] or data['name']}",
            "\n".join(f"{k}: {v}" for k, v in data.items() if v),
            settings,
        )
    return {"ok": True}


@router.get("/demo-requests", response_model=PageOut[DemoRequestOut])
async def list_demo_requests(
    who: Annotated[Principal, require("platform:read")],
    factory: Factory,
    page: Annotated[Page, Depends(paging("-created_at"))],
    status: str = "",
) -> PageOut[DemoRequestOut]:
    stmt = select(DemoRequest)
    if status:
        stmt = stmt.where(DemoRequest.status == status)
    stmt = sorted_by(stmt, page.sort, {"created_at": DemoRequest.created_at})
    async with factory() as session:
        rows, total = await page_of(session, stmt, page.offset, page.page_size)
    return PageOut(
        items=[DemoRequestOut.model_validate(r) for r in rows],
        total=total,
        page=page.page,
        page_size=page.page_size,
    )


@router.patch("/demo-requests/{request_id}", response_model=DemoRequestOut)
async def update_demo_request(
    request_id: int,
    body: DemoRequestPatch,
    who: Annotated[Principal, require("tenants:write")],
    factory: Factory,
) -> DemoRequestOut:
    async with factory() as session, session.begin():
        row = await session.get(DemoRequest, request_id)
        if row is None:
            raise not_found("Demo request")
        row.status = body.status
    await audit.by(
        factory, who, "demo_request.updated", tenant_id=None, target=f"demo:{request_id}",
        data={"status": body.status},
    )  # fmt: skip
    return DemoRequestOut.model_validate(row)
