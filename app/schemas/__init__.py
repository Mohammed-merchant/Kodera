"""Pydantic v2 request and response models of /api/v1. They are the API contract: the frontend's
TypeScript types are generated from the OpenAPI document they produce."""

import re
from datetime import datetime
from typing import Generic, Literal, TypeVar

from pydantic import BaseModel, ConfigDict, Field, field_validator

T = TypeVar("T")
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def clean_email(value: str) -> str:
    value = value.strip().lower()
    if not EMAIL_RE.match(value) or len(value) > 200:
        raise ValueError("Enter a valid e-mail address")
    return value


class Model(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class PageOut(Model, Generic[T]):  # noqa: UP046 (pydantic + OpenAPI names)
    items: list[T]
    total: int
    page: int
    page_size: int


class Ok(Model):
    ok: bool = True


# ---------- auth ----------

TenantRole = Literal["tenant_owner", "tenant_manager", "tenant_viewer"]
PlatformRole = Literal["super_admin", "support"]


class LoginIn(BaseModel):
    email: str = Field(max_length=200)
    password: str = Field(max_length=200)
    # The authenticator app's 6-digit code, for accounts with two-step sign-in on.
    code: str = Field("", max_length=12)


class TenantBrief(Model):
    id: int
    slug: str
    name: str
    industry: str
    status: str
    timezone: str
    agent_status: str


class MeOut(Model):
    id: int
    email: str
    name: str
    role: str
    platform_role: str | None
    tenant: TenantBrief | None
    impersonating: bool
    permissions: list[str]
    home: Literal["/admin", "/app"]
    two_factor: bool = False  # two-step sign-in is on for this account
    idle_minutes: int = 0  # the dashboard signs out after this long without activity (0 = never)


class PasswordChangeIn(BaseModel):
    current: str = Field(max_length=200)
    new: str = Field(max_length=200)


class InviteAcceptIn(BaseModel):
    name: str = Field("", max_length=100)
    password: str = Field(max_length=200)


class ResetRequestIn(BaseModel):
    email: str = Field(max_length=200)


class ResetConfirmIn(BaseModel):
    token: str = Field(max_length=200)
    password: str = Field(max_length=200)


# ---------- people ----------


class UserOut(Model):
    id: int
    email: str
    name: str
    role: str
    active: bool
    last_login_at: datetime | None
    created_at: datetime
    two_factor: bool = False  # two-step sign-in is on


class InviteIn(BaseModel):
    email: str
    name: str = Field("", max_length=100)
    role: TenantRole = "tenant_viewer"

    @field_validator("email")
    @classmethod
    def _email(cls, v: str) -> str:
        return clean_email(v)


class InviteOut(Model):
    email: str
    role: str
    expires_at: datetime
    # Only outside production, so local setups work without an e-mail provider.
    invite_url: str | None = None


class MemberPatch(BaseModel):
    name: str | None = Field(None, max_length=100)
    role: TenantRole | None = None
    active: bool | None = None


class TeamMemberIn(BaseModel):
    email: str
    name: str = Field("", max_length=100)
    role: PlatformRole = "support"
    password: str = Field(max_length=200)

    @field_validator("email")
    @classmethod
    def _email(cls, v: str) -> str:
        return clean_email(v)


class TeamMemberPatch(BaseModel):
    name: str | None = Field(None, max_length=100)
    role: PlatformRole | None = None
    active: bool | None = None


# ---------- tenants, numbers, plans ----------

TenantStatus = Literal["onboarding", "active", "paused", "suspended"]


class TenantOut(Model):
    id: int
    slug: str
    name: str
    industry: str
    status: str
    agent_status: str
    timezone: str
    plan_key: str
    contact_email: str
    created_at: datetime


class TenantListItem(TenantOut):
    users: int
    numbers: int
    calls_30d: int
    minutes_this_month: int
    included_minutes: int


class TenantCreateIn(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    slug: str = Field("", max_length=48, pattern=r"^$|^[a-z0-9][a-z0-9-]{1,46}$")
    industry: str = Field("clinic", max_length=40)
    timezone: str = Field("Asia/Kolkata", max_length=60)
    plan_key: str = "starter"
    contact_email: str = Field("", max_length=200)
    owner_email: str = ""
    owner_name: str = Field("", max_length=100)

    @field_validator("owner_email")
    @classmethod
    def _owner(cls, v: str) -> str:
        return clean_email(v) if v.strip() else ""


class TenantPatch(BaseModel):
    name: str | None = Field(None, min_length=2, max_length=120)
    industry: str | None = Field(None, max_length=40)
    status: TenantStatus | None = None
    timezone: str | None = Field(None, max_length=60)
    plan_key: str | None = None
    contact_email: str | None = Field(None, max_length=200)


class TenantCreated(Model):
    tenant: TenantOut
    owner_invite: InviteOut | None


class PhoneNumberOut(Model):
    id: int
    number: str
    provider: str
    region: str
    status: str
    tenant_id: int | None
    label: str
    monthly_cost: int


class PhoneNumberIn(BaseModel):
    number: str = Field(min_length=6, max_length=32)
    provider: Literal["exotel", "twilio", "sip"] = "exotel"
    region: Literal["IN", "US"] = "IN"
    label: str = Field("", max_length=60)
    monthly_cost: int = Field(0, ge=0)


class AssignIn(BaseModel):
    tenant_id: int


class PlanOut(Model):
    key: str
    name: str
    price_month: int
    currency: str
    included_minutes: int
    max_concurrent_calls: int
    overage_rate: int
    features: dict[str, object]
    active: bool


class AuditOut(Model):
    id: int
    created_at: datetime
    tenant_id: int | None
    user_email: str
    impersonating_user_id: int | None
    action: str
    target: str
    data: dict[str, object]
    ip: str = ""


# ---------- calls, appointments, contacts ----------


class CallOut(Model):
    id: int
    from_number: str | None
    to_number: str | None
    direction: str | None
    status: str
    outcome: str | None
    started_at: datetime
    duration_seconds: int | None
    turn_count: int | None
    avg_response_ms: int | None
    sentiment_label: str | None
    summary: str | None
    tags: list[str]
    reviewed_at: datetime | None


class TurnOut(Model):
    role: str
    text: str
    start_ms: int | None
    end_ms: int | None
    response_ms: int | None
    stt_ms: int | None
    llm_ms: int | None
    tts_ms: int | None
    created_at: datetime


class AppointmentOut(Model):
    id: int
    patient_name: str
    phone: str
    reason: str | None
    doctor: str
    slot_start: datetime
    status: str
    source: str
    booked_via_call: str | None
    call_id: int | None
    reminder_status: str | None = None
    created_at: datetime


class ContactOut(Model):
    id: int
    name: str
    phone: str
    email: str
    status: str
    source: str
    notes: str
    tags: list[str]
    call_count: int
    last_contact_at: datetime | None
    created_at: datetime


class CallDetailOut(Model):
    call: CallOut
    extracted: dict[str, object]
    sentiment: float | None
    cost: dict[str, int]
    turns: list[TurnOut]
    appointments: list[AppointmentOut]
    contact: ContactOut | None


class CallPatch(BaseModel):
    reviewed: bool | None = None
    tags: list[str] | None = Field(None, max_length=20)


ContactStatus = Literal["new", "contacted", "converted", "lost"]


class ContactIn(BaseModel):
    name: str = Field("", max_length=100)
    phone: str = Field(min_length=5, max_length=32)
    email: str = Field("", max_length=200)
    status: ContactStatus = "new"
    notes: str = Field("", max_length=5000)
    tags: list[str] = Field(default_factory=list, max_length=20)


class ContactPatch(BaseModel):
    name: str | None = Field(None, max_length=100)
    email: str | None = Field(None, max_length=200)
    status: ContactStatus | None = None
    notes: str | None = Field(None, max_length=5000)
    tags: list[str] | None = Field(None, max_length=20)


class AppointmentIn(BaseModel):
    patient_name: str = Field(min_length=1, max_length=100)
    phone: str = Field(min_length=5, max_length=32)
    slot_start: datetime  # without an offset: the tenant's own clock
    reason: str = Field("", max_length=300)
    doctor: str = Field("", max_length=100)


class AppointmentPatch(BaseModel):
    status: Literal["booked", "cancelled", "completed", "no_show"] | None = None
    slot_start: datetime | None = None
    reason: str | None = Field(None, max_length=300)


class OverviewOut(Model):
    days: int
    calls: int
    answered: int
    missed: int
    booked: int
    contacts_new: int
    avg_duration_seconds: int
    avg_response_ms: int | None
    minutes_this_month: int
    included_minutes: int
    agent_status: str
    series: list[dict[str, object]]
    outcomes: dict[str, int]
    sentiment: dict[str, int]
