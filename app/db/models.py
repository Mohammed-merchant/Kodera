"""Database models: calls, call events and transcript turns.

Multi-client platform: every call, appointment and lead belongs to a Tenant (one client
business). Tenant 1 is the original single-clinic install; rows written by code that does not
name a tenant land there (server default), so the old behaviour is unchanged.
"""

from datetime import UTC, date, datetime
from typing import Any

from sqlalchemy import (
    JSON,
    BigInteger,
    Boolean,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

# BIGINT identity on Postgres, plain INTEGER on SQLite (used in tests only).
BigIntPK = BigInteger().with_variant(Integer(), "sqlite")
JsonType = JSON().with_variant(JSONB(), "postgresql")


def utcnow() -> datetime:
    return datetime.now(UTC)


class Base(DeclarativeBase):
    pass


DEFAULT_TENANT_ID = 1

# Roles. Platform side has no tenant; tenant side always has one.
PLATFORM_ROLES = ("super_admin", "support")
TENANT_ROLES = ("tenant_owner", "tenant_manager", "tenant_viewer")
TENANT_STATUSES = ("onboarding", "active", "paused", "suspended")
CONTACT_STATUSES = ("new", "contacted", "converted", "lost")
APPOINTMENT_STATUSES = ("booked", "cancelled", "rescheduled", "completed", "no_show")


def _tenant_fk(default: bool = True) -> Mapped[int]:
    """tenant_id of a tenant-owned row. Row-level security in Postgres filters on it."""
    if not default:
        return mapped_column(Integer, ForeignKey("tenants.id", ondelete="CASCADE"), index=True)
    return mapped_column(
        Integer,
        ForeignKey("tenants.id", ondelete="RESTRICT"),
        index=True,
        default=DEFAULT_TENANT_ID,
        server_default=str(DEFAULT_TENANT_ID),
    )


def _created() -> Mapped[datetime]:
    return mapped_column(DateTime(timezone=True), default=utcnow)


def _updated() -> Mapped[datetime]:
    return mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


class Plan(Base):
    """What a tenant pays for and may use."""

    __tablename__ = "plans"

    key: Mapped[str] = mapped_column(String(32), primary_key=True)  # trial, starter, growth...
    name: Mapped[str] = mapped_column(String(60))
    price_month: Mapped[int] = mapped_column(Integer, default=0)  # minor units (paise / cents)
    currency: Mapped[str] = mapped_column(String(3), default="INR")
    included_minutes: Mapped[int] = mapped_column(Integer, default=500)
    max_concurrent_calls: Mapped[int] = mapped_column(Integer, default=2)
    overage_rate: Mapped[int] = mapped_column(Integer, default=0)  # minor units per minute
    features: Mapped[dict[str, Any]] = mapped_column(JsonType, default=dict)
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    # The same plan in Razorpay (app/services/billing.py creates it on first checkout).
    razorpay_plan_id: Mapped[str | None] = mapped_column(String(40))
    created_at: Mapped[datetime] = _created()


class Tenant(Base):
    """One client business (a clinic, a salon, a real-estate office...)."""

    __tablename__ = "tenants"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    slug: Mapped[str] = mapped_column(String(48), unique=True)
    name: Mapped[str] = mapped_column(String(120))
    industry: Mapped[str] = mapped_column(String(40), default="clinic")
    status: Mapped[str] = mapped_column(String(20), default="active")  # TENANT_STATUSES
    agent_status: Mapped[str] = mapped_column(String(10), default="live")  # live | paused
    timezone: Mapped[str] = mapped_column(String(60), default="Asia/Kolkata")
    plan_key: Mapped[str] = mapped_column(
        String(32), ForeignKey("plans.key", ondelete="RESTRICT"), default="starter"
    )
    contact_email: Mapped[str] = mapped_column(String(200), default="")
    # Runtime config read by calls until the versioned agent goes live (Phase 6).
    agent_config: Mapped[dict[str, Any]] = mapped_column(JsonType, default=dict)
    live_agent_version_id: Mapped[int | None] = mapped_column(Integer)
    # Data retention (app/services/retention.py), in days. None = keep until deleted by hand.
    recording_retention_days: Mapped[int | None] = mapped_column(Integer)
    transcript_retention_days: Mapped[int | None] = mapped_column(Integer)
    created_at: Mapped[datetime] = _created()
    updated_at: Mapped[datetime] = _updated()


class TenantLimits(Base):
    """Per-tenant overrides of its plan (None = the plan's value)."""

    __tablename__ = "tenant_limits"

    tenant_id: Mapped[int] = mapped_column(
        ForeignKey("tenants.id", ondelete="CASCADE"), primary_key=True
    )
    included_minutes: Mapped[int | None] = mapped_column(Integer)
    max_concurrent_calls: Mapped[int | None] = mapped_column(Integer)
    soft_warning_pct: Mapped[int] = mapped_column(Integer, default=80)
    hard_block: Mapped[bool] = mapped_column(Boolean, default=True)
    updated_at: Mapped[datetime] = _updated()


class PhoneNumber(Base):
    """Number inventory. Assigned numbers route calls to their tenant (matched on the last 10
    digits of the dialled number)."""

    __tablename__ = "phone_numbers"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    number: Mapped[str] = mapped_column(String(32), unique=True)  # E.164, e.g. +918012345678
    provider: Mapped[str] = mapped_column(String(20), default="exotel")  # exotel|twilio|sip
    region: Mapped[str] = mapped_column(String(2), default="IN")
    status: Mapped[str] = mapped_column(
        String(20), default="available"
    )  # available|assigned|released
    tenant_id: Mapped[int | None] = mapped_column(
        ForeignKey("tenants.id", ondelete="SET NULL"), index=True
    )
    label: Mapped[str] = mapped_column(String(60), default="")
    capabilities: Mapped[list[str]] = mapped_column(JsonType, default=list)
    monthly_cost: Mapped[int] = mapped_column(Integer, default=0)  # minor units
    created_at: Mapped[datetime] = _created()


class User(Base):
    """Someone who signs in. scope "platform" (super_admin, support): no tenant.
    scope "tenant" (tenant_owner, tenant_manager, tenant_viewer): exactly one tenant."""

    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    email: Mapped[str] = mapped_column(String(200), unique=True)  # stored lower-case
    name: Mapped[str] = mapped_column(String(100), default="")
    password_hash: Mapped[str] = mapped_column(String(300))
    scope: Mapped[str] = mapped_column(String(10))  # platform | tenant
    role: Mapped[str] = mapped_column(String(20))
    tenant_id: Mapped[int | None] = mapped_column(
        ForeignKey("tenants.id", ondelete="CASCADE"), index=True
    )
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    # Two-step sign-in (app/core/totp.py): "pending:<secret>" during set-up, then the secret.
    totp_secret: Mapped[str | None] = mapped_column(String(200))
    totp_last_step: Mapped[int | None] = mapped_column(BigInteger)  # a code works only once
    failed_logins: Mapped[int] = mapped_column(Integer, default=0)
    locked_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = _created()

    @property
    def two_factor(self) -> bool:
        """Two-step sign-in is set up and confirmed (not just started)."""
        secret = self.totp_secret or ""
        return bool(secret) and not secret.startswith("pending:")


class RefreshToken(Base):
    """A refresh token (only its SHA-256 is stored). Rotated on every use; reusing an old token
    revokes the whole family (a stolen token is detected)."""

    __tablename__ = "refresh_tokens"

    token_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    family_id: Mapped[str] = mapped_column(String(32), index=True)
    # Set while a super admin acts as a tenant (impersonation): the tenant being viewed.
    acting_tenant_id: Mapped[int | None] = mapped_column(Integer)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    replaced_by: Mapped[str | None] = mapped_column(String(64))
    ip: Mapped[str] = mapped_column(String(64), default="")
    user_agent: Mapped[str] = mapped_column(String(200), default="")
    created_at: Mapped[datetime] = _created()


class OneTimeToken(Base):
    """Invitation and password-reset links (only the hash is stored)."""

    __tablename__ = "one_time_tokens"

    token_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    kind: Mapped[str] = mapped_column(String(20))  # invite | password_reset
    email: Mapped[str] = mapped_column(String(200))
    tenant_id: Mapped[int | None] = mapped_column(
        ForeignKey("tenants.id", ondelete="CASCADE"), index=True
    )
    role: Mapped[str] = mapped_column(String(20), default="")
    created_by: Mapped[int | None] = mapped_column(Integer)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = _created()


class BasePromptVersion(Base):
    """Platform rules every agent gets first (safety, etiquette, never invent facts)."""

    __tablename__ = "base_prompt_versions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    version: Mapped[int] = mapped_column(Integer, unique=True)
    body: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(12), default="draft")  # draft|published|archived
    note: Mapped[str] = mapped_column(String(300), default="")
    created_by: Mapped[int | None] = mapped_column(Integer)
    created_at: Mapped[datetime] = _created()


class IndustryTemplate(Base):
    __tablename__ = "industry_templates"

    key: Mapped[str] = mapped_column(String(40), primary_key=True)  # clinic, real_estate...
    name: Mapped[str] = mapped_column(String(80))
    description: Mapped[str] = mapped_column(String(300), default="")
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = _created()


class IndustryTemplateVersion(Base):
    __tablename__ = "industry_template_versions"
    __table_args__ = (UniqueConstraint("template_key", "version", name="uq_template_version"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    template_key: Mapped[str] = mapped_column(
        ForeignKey("industry_templates.key", ondelete="CASCADE"), index=True
    )
    version: Mapped[int] = mapped_column(Integer)
    role_prompt: Mapped[str] = mapped_column(Text, default="")
    default_greeting: Mapped[str] = mapped_column(String(400), default="")
    default_actions: Mapped[list[str]] = mapped_column(JsonType, default=list)
    guard_rules: Mapped[list[str]] = mapped_column(JsonType, default=list)
    stt_hints: Mapped[str] = mapped_column(Text, default="")
    sample_instructions: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String(12), default="draft")
    note: Mapped[str] = mapped_column(String(300), default="")
    created_by: Mapped[int | None] = mapped_column(Integer)
    created_at: Mapped[datetime] = _created()


class AgentVersion(Base):
    """One saved version of a tenant's agent. One is live: tenants.live_agent_version_id."""

    __tablename__ = "agent_versions"
    __table_args__ = (UniqueConstraint("tenant_id", "version", name="uq_agent_version"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    tenant_id: Mapped[int] = _tenant_fk(default=False)
    version: Mapped[int] = mapped_column(Integer)
    config: Mapped[dict[str, Any]] = mapped_column(JsonType, default=dict)
    template_version_id: Mapped[int | None] = mapped_column(Integer)
    base_version_id: Mapped[int | None] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(12), default="draft")  # draft|live|archived
    note: Mapped[str] = mapped_column(String(300), default="")
    compiled_prompt_hash: Mapped[str] = mapped_column(String(64), default="")
    created_by: Mapped[int | None] = mapped_column(Integer)
    created_at: Mapped[datetime] = _created()


class KnowledgeFile(Base):
    __tablename__ = "knowledge_files"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    tenant_id: Mapped[int] = _tenant_fk(default=False)
    filename: Mapped[str] = mapped_column(String(200))
    storage_key: Mapped[str] = mapped_column(String(300))
    bytes: Mapped[int] = mapped_column(Integer, default=0)
    extracted_text: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String(12), default="processing")  # processing|ready|failed
    created_at: Mapped[datetime] = _created()


class Contact(Base):
    """A person who called (or was added by staff). One row per phone number per tenant."""

    __tablename__ = "contacts"
    __table_args__ = (UniqueConstraint("tenant_id", "phone", name="uq_contacts_tenant_phone"),)

    id: Mapped[int] = mapped_column(BigIntPK, primary_key=True, autoincrement=True)
    tenant_id: Mapped[int] = _tenant_fk()
    name: Mapped[str] = mapped_column(String(100), default="")
    phone: Mapped[str] = mapped_column(String(32))
    email: Mapped[str] = mapped_column(String(200), default="")
    status: Mapped[str] = mapped_column(String(20), default="new")  # CONTACT_STATUSES
    source: Mapped[str] = mapped_column(String(20), default="call")  # call | manual | import
    notes: Mapped[str] = mapped_column(Text, default="")
    tags: Mapped[list[str]] = mapped_column(JsonType, default=list)
    call_count: Mapped[int] = mapped_column(Integer, default=0)
    last_call_id: Mapped[int | None] = mapped_column(BigIntPK)
    last_contact_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = _created()
    updated_at: Mapped[datetime] = _updated()


class NotificationSetting(Base):
    __tablename__ = "notification_settings"
    __table_args__ = (UniqueConstraint("tenant_id", "channel", name="uq_notification_channel"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    tenant_id: Mapped[int] = _tenant_fk(default=False)
    channel: Mapped[str] = mapped_column(String(12))  # email | sms | whatsapp
    enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    target: Mapped[str] = mapped_column(String(300), default="")
    events: Mapped[list[str]] = mapped_column(JsonType, default=list)
    updated_at: Mapped[datetime] = _updated()


class Webhook(Base):
    __tablename__ = "webhooks"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    tenant_id: Mapped[int] = _tenant_fk(default=False)
    url: Mapped[str] = mapped_column(String(500))
    secret_encrypted: Mapped[str] = mapped_column(Text, default="")
    events: Mapped[list[str]] = mapped_column(JsonType, default=list)
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = _created()


class WebhookDelivery(Base):
    __tablename__ = "webhook_deliveries"

    id: Mapped[int] = mapped_column(BigIntPK, primary_key=True, autoincrement=True)
    tenant_id: Mapped[int] = _tenant_fk(default=False)
    webhook_id: Mapped[int] = mapped_column(
        ForeignKey("webhooks.id", ondelete="CASCADE"), index=True
    )
    event: Mapped[str] = mapped_column(String(60))
    payload: Mapped[dict[str, Any]] = mapped_column(JsonType, default=dict)
    status: Mapped[str] = mapped_column(String(12), default="pending")  # pending|ok|failed
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    response_code: Mapped[int | None] = mapped_column(Integer)
    next_retry_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = _created()


class UsageDaily(Base):
    __tablename__ = "usage_daily"
    __table_args__ = (UniqueConstraint("tenant_id", "day", name="uq_usage_tenant_day"),)

    id: Mapped[int] = mapped_column(BigIntPK, primary_key=True, autoincrement=True)
    tenant_id: Mapped[int] = _tenant_fk(default=False)
    day: Mapped[date] = mapped_column(Date)
    calls: Mapped[int] = mapped_column(Integer, default=0)
    seconds: Mapped[int] = mapped_column(Integer, default=0)
    cost_telephony: Mapped[int] = mapped_column(Integer, default=0)  # minor units
    cost_ai: Mapped[int] = mapped_column(Integer, default=0)
    updated_at: Mapped[datetime] = _updated()


class Invoice(Base):
    __tablename__ = "invoices"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    tenant_id: Mapped[int] = _tenant_fk(default=False)
    period: Mapped[str] = mapped_column(String(7))  # 2026-12
    amount: Mapped[int] = mapped_column(Integer, default=0)
    currency: Mapped[str] = mapped_column(String(3), default="INR")
    status: Mapped[str] = mapped_column(String(12), default="draft")  # draft|open|paid|void
    pdf_key: Mapped[str] = mapped_column(String(300), default="")
    payment_id: Mapped[str | None] = mapped_column(String(40), unique=True)  # Razorpay pay_...
    created_at: Mapped[datetime] = _created()


class FeatureFlag(Base):
    __tablename__ = "feature_flags"
    __table_args__ = (UniqueConstraint("key", "tenant_id", name="uq_flag_key_tenant"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    key: Mapped[str] = mapped_column(String(60))
    enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    tenant_id: Mapped[int | None] = mapped_column(
        ForeignKey("tenants.id", ondelete="CASCADE"), index=True
    )  # None = platform-wide
    updated_at: Mapped[datetime] = _updated()


class GlobalSetting(Base):
    __tablename__ = "global_settings"

    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    value: Mapped[Any] = mapped_column(JsonType, default=dict)
    updated_at: Mapped[datetime] = _updated()


class AuditLog(Base):
    """Who changed what. Never edited, only added to."""

    __tablename__ = "audit_log"

    id: Mapped[int] = mapped_column(BigIntPK, primary_key=True, autoincrement=True)
    tenant_id: Mapped[int | None] = mapped_column(Integer, index=True)
    user_id: Mapped[int | None] = mapped_column(Integer)
    user_email: Mapped[str] = mapped_column(String(200), default="")
    impersonating_user_id: Mapped[int | None] = mapped_column(Integer)
    action: Mapped[str] = mapped_column(String(60))
    target: Mapped[str] = mapped_column(String(120), default="")
    data: Mapped[dict[str, Any]] = mapped_column(JsonType, default=dict)
    ip: Mapped[str] = mapped_column(String(64), default="")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, index=True
    )


class ToolInvocation(Base):
    """Every action the agent ran during a call (arguments with personal data masked)."""

    __tablename__ = "tool_invocations"

    id: Mapped[int] = mapped_column(BigIntPK, primary_key=True, autoincrement=True)
    tenant_id: Mapped[int] = _tenant_fk()
    call_id: Mapped[int | None] = mapped_column(
        ForeignKey("calls.id", ondelete="CASCADE"), index=True
    )
    tool: Mapped[str] = mapped_column(String(60))
    arguments: Mapped[dict[str, Any]] = mapped_column(JsonType, default=dict)
    result: Mapped[str] = mapped_column(Text, default="")
    ok: Mapped[bool] = mapped_column(Boolean, default=True)
    duration_ms: Mapped[int | None] = mapped_column(Integer)
    created_at: Mapped[datetime] = _created()


class Call(Base):
    __tablename__ = "calls"

    id: Mapped[int] = mapped_column(BigIntPK, primary_key=True, autoincrement=True)
    tenant_id: Mapped[int] = _tenant_fk()
    provider: Mapped[str] = mapped_column(String(20), default="twilio")
    # Carrier call id (Twilio CallSid). Unique, so a call is stored once.
    provider_call_id: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    direction: Mapped[str | None] = mapped_column(String(20))
    from_number: Mapped[str | None] = mapped_column(String(32))
    to_number: Mapped[str | None] = mapped_column(String(32))
    status: Mapped[str] = mapped_column(String(20), default="ringing")
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    duration_seconds: Mapped[int | None] = mapped_column(Integer)
    # Filled when the call ends (see app/business/call_flush.py).
    outcome: Mapped[str | None] = mapped_column(String(20))  # booked | cancelled | info | silent
    turn_count: Mapped[int | None] = mapped_column(Integer)
    avg_response_ms: Mapped[int | None] = mapped_column(Integer)
    # --- platform: filled after the call by the worker (summary job, recording upload) ---
    missed: Mapped[bool] = mapped_column(Boolean, default=False)
    end_reason: Mapped[str | None] = mapped_column(String(40))
    agent_version_id: Mapped[int | None] = mapped_column(Integer)
    recording_key: Mapped[str | None] = mapped_column(String(300))
    recording_duration_ms: Mapped[int | None] = mapped_column(Integer)
    summary: Mapped[str | None] = mapped_column(Text)
    extracted: Mapped[dict[str, Any]] = mapped_column(JsonType, default=dict)
    sentiment: Mapped[float | None] = mapped_column(Float)  # -1 (negative) .. 1 (positive)
    sentiment_label: Mapped[str | None] = mapped_column(String(10))  # negative|neutral|positive
    tags: Mapped[list[str]] = mapped_column(JsonType, default=list)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    reviewed_by: Mapped[int | None] = mapped_column(Integer)
    # Cost in minor units (paise / cents).
    cost_telephony: Mapped[int] = mapped_column(Integer, default=0)
    cost_stt: Mapped[int] = mapped_column(Integer, default=0)
    cost_llm: Mapped[int] = mapped_column(Integer, default=0)
    cost_tts: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow
    )

    events: Mapped[list["CallEvent"]] = relationship(back_populates="call")
    turns: Mapped[list["TranscriptTurn"]] = relationship(back_populates="call")


class CallEvent(Base):
    __tablename__ = "call_events"

    id: Mapped[int] = mapped_column(BigIntPK, primary_key=True, autoincrement=True)
    tenant_id: Mapped[int] = _tenant_fk()
    call_id: Mapped[int] = mapped_column(ForeignKey("calls.id", ondelete="CASCADE"), index=True)
    type: Mapped[str] = mapped_column(String(64))
    data: Mapped[dict[str, Any]] = mapped_column(JsonType, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    call: Mapped[Call] = relationship(back_populates="events")


class TranscriptTurn(Base):
    __tablename__ = "transcript_turns"

    id: Mapped[int] = mapped_column(BigIntPK, primary_key=True, autoincrement=True)
    tenant_id: Mapped[int] = _tenant_fk()
    call_id: Mapped[int] = mapped_column(ForeignKey("calls.id", ondelete="CASCADE"), index=True)
    role: Mapped[str] = mapped_column(String(20))  # the speaker: "caller" or "agent"
    text: Mapped[str] = mapped_column(Text)
    # Offset from the start of the call, to sync the transcript with the recording.
    start_ms: Mapped[int | None] = mapped_column(Integer)
    end_ms: Mapped[int | None] = mapped_column(Integer)
    # Agent turns only: how long the caller waited, and where the time went (milliseconds).
    response_ms: Mapped[int | None] = mapped_column(Integer)
    stt_ms: Mapped[int | None] = mapped_column(Integer)
    llm_ms: Mapped[int | None] = mapped_column(Integer)
    tts_ms: Mapped[int | None] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    call: Mapped[Call] = relationship(back_populates="turns")


class Appointment(Base):
    """One booked consultation slot. The doctor sees one patient per slot."""

    __tablename__ = "appointments"
    __table_args__ = (
        # Two patients can never hold the same slot of the same doctor of the same client
        # (cancelled rows do not count). One-doctor clinics leave doctor empty: one booking per
        # slot.
        Index(
            "uq_appointments_booked_tenant_doctor_slot",
            "tenant_id",
            "doctor",
            "slot_start",
            unique=True,
            postgresql_where=text("status = 'booked'"),
            sqlite_where=text("status = 'booked'"),
        ),
    )

    id: Mapped[int] = mapped_column(BigIntPK, primary_key=True, autoincrement=True)
    tenant_id: Mapped[int] = _tenant_fk()
    patient_name: Mapped[str] = mapped_column(String(100))
    phone: Mapped[str] = mapped_column(String(32), index=True)
    reason: Mapped[str | None] = mapped_column(String(300))
    # The doctor's name for multi-doctor backends (Smart Hospital); empty for one-doctor clinics.
    doctor: Mapped[str] = mapped_column(String(100), default="", server_default="")
    slot_start: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    # APPOINTMENT_STATUSES. "booked" is shown as "Confirmed" in the dashboards.
    status: Mapped[str] = mapped_column(String(20), default="booked")
    rescheduled_from_id: Mapped[int | None] = mapped_column(BigIntPK)
    call_id: Mapped[int | None] = mapped_column(BigIntPK)
    booked_via_call: Mapped[str | None] = mapped_column(String(64))
    # "local" = our own booking, "calcom" = the booking lives in Cal.diy (external_id = its uid).
    source: Mapped[str] = mapped_column(String(20), default="local")
    external_id: Mapped[str | None] = mapped_column(String(64), unique=True)
    # The reminder call before the slot (app/services/reminders.py): None = not yet,
    # "called" / "failed" / "skipped".
    reminder_status: Mapped[str | None] = mapped_column(String(20))
    reminder_call_sid: Mapped[str | None] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow
    )


class IntegrationSetting(Base):
    """Settings changed from the dashboard (Google Sheet, Google Calendar). A row here wins over
    the same setting in .env, so staff can connect, change or turn off an integration without a
    restart. Secrets (tokens) are stored here but never sent back to the browser."""

    __tablename__ = "integration_settings"

    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    value: Mapped[str] = mapped_column(Text, default="")
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class DemoRequest(Base):
    """Someone asked for a demo on the marketing site (POST /api/v1/public/demo-requests).
    Platform data, not a client's: listed on Admin > Demo requests."""

    __tablename__ = "demo_requests"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(100))
    email: Mapped[str] = mapped_column(String(200))
    phone: Mapped[str] = mapped_column(String(32), default="")
    company: Mapped[str] = mapped_column(String(120), default="")
    industry: Mapped[str] = mapped_column(String(40), default="")
    calls_per_month: Mapped[str] = mapped_column(String(20), default="")
    message: Mapped[str] = mapped_column(String(1000), default="")
    source: Mapped[str] = mapped_column(String(200), default="")  # page and campaign (utm_*)
    status: Mapped[str] = mapped_column(String(20), default="new")  # new|contacted|won|lost
    ip: Mapped[str] = mapped_column(String(64), default="")
    created_at: Mapped[datetime] = _created()


class Subscription(Base):
    """A paid plan bought on the website (Razorpay). The client and its owner's account are
    created when the first payment is confirmed (app/services/billing.py)."""

    __tablename__ = "subscriptions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    razorpay_subscription_id: Mapped[str] = mapped_column(String(40), unique=True)
    plan_key: Mapped[str] = mapped_column(String(32))
    # created | authenticated | active | pending | halted | cancelled | completed
    status: Mapped[str] = mapped_column(String(20), default="created")
    tenant_id: Mapped[int | None] = mapped_column(
        ForeignKey("tenants.id", ondelete="SET NULL"), unique=True
    )
    business_name: Mapped[str] = mapped_column(String(120))
    email: Mapped[str] = mapped_column(String(200))
    phone: Mapped[str] = mapped_column(String(32), default="")
    industry: Mapped[str] = mapped_column(String(40), default="other")
    current_end: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = _created()
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow
    )


class Campaign(Base):
    """An outbound calling campaign: the agent calls a list of numbers (app/services/campaigns.py).
    Calls go out from a queue, a few at a time, only inside the calling window."""

    __tablename__ = "campaigns"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    tenant_id: Mapped[int] = _tenant_fk(default=False)
    name: Mapped[str] = mapped_column(String(120))
    # What the agent says first ({name} = the contact's name) and what it should do.
    opening: Mapped[str] = mapped_column(String(400))
    instructions: Mapped[str] = mapped_column(String(4000), default="")
    # draft | scheduled | running | paused | completed | cancelled
    status: Mapped[str] = mapped_column(String(20), default="scheduled")
    start_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    # The calling window, in the client's time zone: days 0 = Monday ... 6 = Sunday.
    call_days: Mapped[list[int]] = mapped_column(JsonType, default=lambda: [0, 1, 2, 3, 4, 5])
    window_start: Mapped[str] = mapped_column(String(5), default="10:00")
    window_end: Mapped[str] = mapped_column(String(5), default="19:00")
    max_concurrent: Mapped[int] = mapped_column(Integer, default=1)
    max_attempts: Mapped[int] = mapped_column(Integer, default=2)
    retry_minutes: Mapped[int] = mapped_column(Integer, default=60)
    created_by: Mapped[int | None] = mapped_column(Integer)
    created_at: Mapped[datetime] = _created()
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class CampaignContact(Base):
    """One number of a campaign, and where it is in the queue."""

    __tablename__ = "campaign_contacts"
    __table_args__ = (UniqueConstraint("campaign_id", "phone", name="uq_campaign_contact_phone"),)

    id: Mapped[int] = mapped_column(BigIntPK, primary_key=True, autoincrement=True)
    tenant_id: Mapped[int] = _tenant_fk(default=False)
    campaign_id: Mapped[int] = mapped_column(
        ForeignKey("campaigns.id", ondelete="CASCADE"), index=True
    )
    phone: Mapped[str] = mapped_column(String(32))  # E.164
    name: Mapped[str] = mapped_column(String(100), default="")
    # pending | calling | completed | no_answer | busy | failed | skipped (do not call)
    status: Mapped[str] = mapped_column(String(20), default="pending", index=True)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    next_attempt_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), index=True)
    last_call_sid: Mapped[str | None] = mapped_column(String(64), index=True)
    last_called_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    duration_seconds: Mapped[int | None] = mapped_column(Integer)
    note: Mapped[str] = mapped_column(String(200), default="")


class DoNotCall(Base):
    """A number a client's campaigns never call (asked not to be called, or blocked)."""

    __tablename__ = "do_not_call"
    __table_args__ = (UniqueConstraint("tenant_id", "phone", name="uq_do_not_call_phone"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    tenant_id: Mapped[int] = _tenant_fk(default=False)
    phone: Mapped[str] = mapped_column(String(32))  # E.164
    reason: Mapped[str] = mapped_column(String(120), default="")
    created_at: Mapped[datetime] = _created()
