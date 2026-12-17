"""/api/v1/admin: the super admin side. Phase 2 has the foundation (tenants, impersonation,
numbers, plans, team, audit); Phase 4 adds the overview, templates, usage, live monitor, health.
"""

from datetime import UTC, datetime, timedelta
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query, Request, Response
from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError

from app.api.v1.auth import set_session_cookies
from app.api.v1.deps import Factory, Page, Principal, SettingsDep, paging, require
from app.api.v1.errors import ApiError, not_found
from app.business import tenants as call_routing
from app.core.passwords import hash_password, password_problem
from app.db.models import AuditLog, Call, PhoneNumber, Plan, Tenant, User
from app.repositories import like, page_of, sorted_by
from app.schemas import (
    AssignIn,
    AuditOut,
    InviteIn,
    InviteOut,
    Ok,
    PageOut,
    PhoneNumberIn,
    PhoneNumberOut,
    PlanOut,
    TeamMemberIn,
    TeamMemberPatch,
    TenantCreated,
    TenantCreateIn,
    TenantListItem,
    TenantOut,
    TenantPatch,
    UserOut,
)
from app.services import audit, mail, usage
from app.services import auth as auth_service
from app.services import tenants as tenant_service

router = APIRouter(prefix="/admin", tags=["admin"])


ReadTenants = Annotated[Principal, require("tenants:read")]
WriteTenants = Annotated[Principal, require("tenants:write")]


# ---------- tenants ----------


@router.get("/tenants", response_model=PageOut[TenantListItem])
async def list_tenants(
    who: ReadTenants,
    factory: Factory,
    page: Annotated[Page, Depends(paging("name"))],
    q: Annotated[str, Query(max_length=80)] = "",
    status: str = "",
) -> PageOut[TenantListItem]:
    stmt = select(Tenant)
    if q.strip():
        stmt = stmt.where(or_(Tenant.name.ilike(like(q)), Tenant.slug.ilike(like(q))))
    if status:
        stmt = stmt.where(Tenant.status == status)
    stmt = sorted_by(
        stmt,
        page.sort,
        {"name": Tenant.name, "created_at": Tenant.created_at, "status": Tenant.status},
    )
    since = datetime.now(UTC) - timedelta(days=30)
    async with factory() as session:
        rows, total = await page_of(session, stmt, page.offset, page.page_size)
        ids = [t.id for t in rows]
        users = dict(
            (
                await session.execute(
                    select(User.tenant_id, func.count())
                    .where(User.tenant_id.in_(ids))
                    .group_by(User.tenant_id)
                )
            ).all()
        )
        numbers = dict(
            (
                await session.execute(
                    select(PhoneNumber.tenant_id, func.count())
                    .where(PhoneNumber.tenant_id.in_(ids))
                    .group_by(PhoneNumber.tenant_id)
                )
            ).all()
        )
        calls = dict(
            (
                await session.execute(
                    select(Call.tenant_id, func.count())
                    .where(Call.tenant_id.in_(ids), Call.started_at >= since)
                    .group_by(Call.tenant_id)
                )
            ).all()
        )
        items = []
        for t in rows:
            lim = await usage.limits_for(session, t)
            items.append(
                TenantListItem(
                    **TenantOut.model_validate(t).model_dump(),
                    users=int(users.get(t.id, 0)),
                    numbers=int(numbers.get(t.id, 0)),
                    calls_30d=int(calls.get(t.id, 0)),
                    minutes_this_month=await usage.minutes_used(session, t.id),
                    included_minutes=lim.included_minutes,
                )
            )
    return PageOut(items=items, total=total, page=page.page, page_size=page.page_size)


@router.post("/tenants", response_model=TenantCreated, status_code=201)
async def create_tenant(
    body: TenantCreateIn, who: WriteTenants, factory: Factory, settings: SettingsDep
) -> TenantCreated:
    try:
        tenant = await tenant_service.create(factory, body.model_dump(), who.user_id)
    except tenant_service.TenantError as exc:
        raise ApiError(exc.status, exc.code, exc.message) from exc
    invite = None
    if body.owner_email:
        invite = await _invite(factory, settings, tenant, body.owner_email, "tenant_owner", who)
    await audit.by(
        factory,
        who,
        "tenant.created",
        tenant_id=tenant.id,
        target=tenant.slug,
        data={"industry": tenant.industry, "plan": tenant.plan_key},
    )
    return TenantCreated(tenant=TenantOut.model_validate(tenant), owner_invite=invite)


async def _invite(
    factory: Factory, settings: Any, tenant: Tenant, email: str, role: str, who: Principal
) -> InviteOut:
    async with factory() as session:
        if await session.scalar(select(User.id).where(User.email == email)):
            raise ApiError(409, "email_taken", "This e-mail already has an account.")
    token, expires = await auth_service.create_one_time(
        factory,
        kind="invite",
        email=email,
        tenant_id=tenant.id,
        role=role,
        created_by=who.user_id,
        minutes=auth_service.INVITE_DAYS * 24 * 60,
    )
    url = f"{settings.dashboard_base_url.rstrip('/')}/invite?token={token}"
    await mail.send(email, f"You're invited to {tenant.name}", f"Accept the invitation: {url}")
    return InviteOut(
        email=email,
        role=role,
        expires_at=expires,
        invite_url=url if settings.app_env != "production" else None,
    )


@router.get("/tenants/{tenant_id}", response_model=TenantOut)
async def get_tenant(tenant_id: int, who: ReadTenants, factory: Factory) -> TenantOut:
    async with factory() as session:
        tenant = await session.get(Tenant, tenant_id)
    if tenant is None:
        raise not_found("Client")
    return TenantOut.model_validate(tenant)


@router.patch("/tenants/{tenant_id}", response_model=TenantOut)
async def update_tenant(
    tenant_id: int, body: TenantPatch, who: WriteTenants, factory: Factory
) -> TenantOut:
    changes = body.model_dump(exclude_none=True)
    if "industry" in changes and changes["industry"] not in tenant_service.INDUSTRIES:
        raise ApiError(422, "unknown_industry", "Unknown industry.")
    async with factory() as session:
        tenant = await session.get(Tenant, tenant_id)
        if tenant is None:
            raise not_found("Client")
        if "plan_key" in changes and await session.get(Plan, changes["plan_key"]) is None:
            raise ApiError(422, "unknown_plan", "Unknown plan.")
        for key, value in changes.items():
            setattr(tenant, key, value.strip() if isinstance(value, str) else value)
        await session.commit()
        await session.refresh(tenant)
    call_routing.forget()
    await audit.by(
        factory, who, "tenant.updated", tenant_id=tenant_id, target=tenant.slug, data=changes
    )
    return TenantOut.model_validate(tenant)


@router.post("/tenants/{tenant_id}/invitations", response_model=InviteOut, status_code=201)
async def invite_to_tenant(
    tenant_id: int, body: InviteIn, who: WriteTenants, factory: Factory, settings: SettingsDep
) -> InviteOut:
    """Invite someone to a client (super admins invite the client's first owner)."""
    async with factory() as session:
        tenant = await session.get(Tenant, tenant_id)
    if tenant is None:
        raise not_found("Client")
    invite = await _invite(factory, settings, tenant, body.email, body.role, who)
    await audit.by(
        factory,
        who,
        "user.invited",
        tenant_id=tenant_id,
        target=body.email,
        data={"role": body.role},
    )
    return invite


@router.post("/tenants/{tenant_id}/impersonate", response_model=Ok)
async def impersonate(
    tenant_id: int,
    request: Request,
    response: Response,
    who: Annotated[Principal, require("impersonate")],
    factory: Factory,
    settings: SettingsDep,
) -> Ok:
    """View the client's dashboard as the client sees it. The session now acts on that tenant
    (a banner shows it) until /admin/impersonation/stop."""
    if who.platform_role is None:
        raise ApiError(403, "forbidden", "Only platform users can view as a client.")
    async with factory() as session:
        tenant = await session.get(Tenant, tenant_id)
        user = await session.get(User, who.user_id)
    if tenant is None or user is None:
        raise not_found("Client")
    issued = await auth_service.issue(
        factory,
        settings,
        user,
        family=None,
        acting_tenant_id=tenant_id,
        ip=request.client.host if request.client else "",
    )
    set_session_cookies(response, request, settings, issued)
    await audit.record(
        factory,
        user_id=who.user_id,
        email=who.email,
        action="tenant.impersonation_started",
        tenant_id=tenant_id,
        target=tenant.slug,
        impersonator=who.user_id,
    )
    return Ok()


@router.post("/impersonation/stop", response_model=Ok)
async def stop_impersonation(
    request: Request,
    response: Response,
    who: Annotated[Principal, require("tenant:read")],
    factory: Factory,
    settings: SettingsDep,
) -> Ok:
    if not who.impersonating:
        raise ApiError(400, "not_impersonating", "You are not viewing a client.")
    async with factory() as session:
        user = await session.get(User, who.user_id)
    assert user is not None
    issued = await auth_service.issue(factory, settings, user, family=None)
    set_session_cookies(response, request, settings, issued)
    await audit.by(factory, who, "tenant.impersonation_stopped")
    return Ok()


# ---------- phone numbers ----------


@router.get("/numbers", response_model=PageOut[PhoneNumberOut])
async def list_numbers(
    who: ReadTenants,
    factory: Factory,
    page: Annotated[Page, Depends(paging("number"))],
    status: str = "",
    tenant_id: int | None = None,
) -> PageOut[PhoneNumberOut]:
    stmt = select(PhoneNumber)
    if status:
        stmt = stmt.where(PhoneNumber.status == status)
    if tenant_id is not None:
        stmt = stmt.where(PhoneNumber.tenant_id == tenant_id)
    stmt = sorted_by(
        stmt,
        page.sort,
        {
            "number": PhoneNumber.number,
            "status": PhoneNumber.status,
            "created_at": PhoneNumber.created_at,
        },
    )
    async with factory() as session:
        rows, total = await page_of(session, stmt, page.offset, page.page_size)
    return PageOut(
        items=[PhoneNumberOut.model_validate(n) for n in rows],
        total=total,
        page=page.page,
        page_size=page.page_size,
    )


@router.post("/numbers", response_model=PhoneNumberOut, status_code=201)
async def add_number(
    body: PhoneNumberIn, who: Annotated[Principal, require("numbers:write")], factory: Factory
) -> PhoneNumberOut:
    digits = call_routing.digits(body.number)
    if len(digits) < 8:
        raise ApiError(422, "invalid_number", "Enter the full number with country code.")
    async with factory() as session:
        for n in (await session.scalars(select(PhoneNumber.number))).all():
            if call_routing.number_key(n) == call_routing.number_key(digits):
                raise ApiError(409, "number_exists", "This number is already in the inventory.")
        row = PhoneNumber(
            number="+" + digits,
            provider=body.provider,
            region=body.region,
            label=body.label.strip(),
            monthly_cost=body.monthly_cost,
        )
        session.add(row)
        await session.commit()
        await session.refresh(row)
    await audit.by(factory, who, "number.added", target=row.number)
    return PhoneNumberOut.model_validate(row)


@router.post("/numbers/{number_id}/assign", response_model=PhoneNumberOut)
async def assign_number(
    number_id: int,
    body: AssignIn,
    who: Annotated[Principal, require("numbers:write")],
    factory: Factory,
) -> PhoneNumberOut:
    async with factory() as session:
        row = await session.get(PhoneNumber, number_id)
        if row is None:
            raise not_found("Number")
        if await session.get(Tenant, body.tenant_id) is None:
            raise not_found("Client")
        if row.tenant_id not in (None, body.tenant_id):
            raise ApiError(409, "number_assigned", "Release this number from its client first.")
        row.tenant_id, row.status = body.tenant_id, "assigned"
        await session.commit()
        await session.refresh(row)
    call_routing.forget()
    await audit.by(factory, who, "number.assigned", tenant_id=body.tenant_id, target=row.number)
    return PhoneNumberOut.model_validate(row)


@router.post("/numbers/{number_id}/release", response_model=PhoneNumberOut)
async def release_number(
    number_id: int, who: Annotated[Principal, require("numbers:write")], factory: Factory
) -> PhoneNumberOut:
    async with factory() as session:
        row = await session.get(PhoneNumber, number_id)
        if row is None:
            raise not_found("Number")
        old = row.tenant_id
        row.tenant_id, row.status = None, "available"
        await session.commit()
        await session.refresh(row)
    call_routing.forget()
    await audit.by(factory, who, "number.released", tenant_id=old, target=row.number)
    return PhoneNumberOut.model_validate(row)


# ---------- plans ----------


@router.get("/plans", response_model=list[PlanOut])
async def list_plans(who: ReadTenants, factory: Factory) -> list[PlanOut]:
    async with factory() as session:
        rows = (await session.scalars(select(Plan).order_by(Plan.price_month))).all()
    return [PlanOut.model_validate(p) for p in rows]


# ---------- platform team ----------


@router.get("/team", response_model=list[UserOut])
async def team(
    who: Annotated[Principal, require("platform:read")], factory: Factory
) -> list[UserOut]:
    async with factory() as session:
        rows = (
            await session.scalars(select(User).where(User.scope == "platform").order_by(User.id))
        ).all()
    return [UserOut.model_validate(u) for u in rows]


@router.post("/team", response_model=UserOut, status_code=201)
async def add_teammate(
    body: TeamMemberIn, who: Annotated[Principal, require("team:manage")], factory: Factory
) -> UserOut:
    if problem := password_problem(body.password):
        raise ApiError(
            422, "weak_password", problem, {"fields": [{"field": "password", "message": problem}]}
        )
    row = User(
        email=body.email,
        name=body.name.strip(),
        role=body.role,
        scope="platform",
        password_hash=hash_password(body.password),
    )
    async with factory() as session:
        session.add(row)
        try:
            await session.commit()
        except IntegrityError as exc:
            raise ApiError(409, "email_taken", "This e-mail already has an account.") from exc
        await session.refresh(row)
    await audit.by(
        factory, who, "team.added", tenant_id=None, target=row.email, data={"role": row.role}
    )
    return UserOut.model_validate(row)


@router.patch("/team/{user_id}", response_model=UserOut)
async def update_teammate(
    user_id: int,
    body: TeamMemberPatch,
    who: Annotated[Principal, require("team:manage")],
    factory: Factory,
) -> UserOut:
    if user_id == who.user_id and (body.active is False or body.role not in (None, "super_admin")):
        raise ApiError(422, "self_lockout", "You cannot remove your own access.")
    async with factory() as session:
        row = await session.get(User, user_id)
        if row is None or row.scope != "platform":
            raise not_found("User")
        for key, value in body.model_dump(exclude_none=True).items():
            setattr(row, key, value)
        await session.commit()
        await session.refresh(row)
    if body.active is False:
        await auth_service.revoke_user(factory, user_id)
    await audit.by(
        factory,
        who,
        "team.updated",
        tenant_id=None,
        target=row.email,
        data=body.model_dump(exclude_none=True),
    )
    return UserOut.model_validate(row)


# ---------- audit ----------


@router.get("/audit", response_model=PageOut[AuditOut])
async def audit_log(
    who: Annotated[Principal, require("platform:read")],
    factory: Factory,
    page: Annotated[Page, Depends(paging("-created_at"))],
    tenant_id: int | None = None,
    action: str = "",
) -> PageOut[AuditOut]:
    stmt = select(AuditLog)
    if tenant_id is not None:
        stmt = stmt.where(AuditLog.tenant_id == tenant_id)
    if action:
        stmt = stmt.where(AuditLog.action.like(action.replace("%", "") + "%"))
    stmt = sorted_by(stmt, page.sort, {"created_at": AuditLog.created_at})
    async with factory() as session:
        rows, total = await page_of(session, stmt, page.offset, page.page_size)
    return PageOut(
        items=[AuditOut.model_validate(a) for a in rows],
        total=total,
        page=page.page,
        page_size=page.page_size,
    )
