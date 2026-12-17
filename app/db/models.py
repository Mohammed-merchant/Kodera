"""Database models: calls, call events and transcript turns.

Multi-client platform: every call, appointment and lead belongs to a Tenant (one client
business). Tenant 1 is the original single-clinic install; rows written by code that does not
name a tenant land there (server default), so the old behaviour is unchanged.
"""

from datetime import UTC, datetime
from typing import Any

from sqlalchemy import (
    JSON,
    BigInteger,
    Boolean,
    DateTime,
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


def _tenant_fk() -> Mapped[int]:
    return mapped_column(
        Integer,
        ForeignKey("tenants.id", ondelete="RESTRICT"),
        index=True,
        default=DEFAULT_TENANT_ID,
        server_default=str(DEFAULT_TENANT_ID),
    )


class Tenant(Base):
    """One client business (a clinic, a salon, a real-estate office...)."""

    __tablename__ = "tenants"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    slug: Mapped[str] = mapped_column(String(48), unique=True)
    name: Mapped[str] = mapped_column(String(120))
    industry: Mapped[str] = mapped_column(String(40), default="healthcare")
    status: Mapped[str] = mapped_column(String(20), default="active")  # active|trial|suspended
    plan: Mapped[str] = mapped_column(String(20), default="starter")
    monthly_minutes: Mapped[int] = mapped_column(Integer, default=1000)  # plan allowance
    contact_email: Mapped[str] = mapped_column(String(200), default="")
    # How the voice agent behaves for this client. See app/business/agent_config.py.
    agent_config: Mapped[dict[str, Any]] = mapped_column(JsonType, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow
    )


class TenantNumber(Base):
    """A phone number that rings this client's agent. The called number picks the tenant."""

    __tablename__ = "tenant_numbers"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    tenant_id: Mapped[int] = mapped_column(
        ForeignKey("tenants.id", ondelete="CASCADE"), index=True
    )
    number: Mapped[str] = mapped_column(String(32), unique=True)  # digits only, with country code
    label: Mapped[str] = mapped_column(String(60), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class User(Base):
    """Someone who signs in. scope "platform": our developers (super admin console), no tenant.
    scope "tenant": a client's staff, who see only their own tenant."""

    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    email: Mapped[str] = mapped_column(String(200), unique=True)  # stored lower-case
    name: Mapped[str] = mapped_column(String(100), default="")
    password_hash: Mapped[str] = mapped_column(String(300))
    scope: Mapped[str] = mapped_column(String(10))  # platform | tenant
    # platform: owner | developer | support      tenant: admin | manager | viewer
    role: Mapped[str] = mapped_column(String(20))
    tenant_id: Mapped[int | None] = mapped_column(
        ForeignKey("tenants.id", ondelete="CASCADE"), index=True
    )
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class UserSession(Base):
    """A signed-in browser. Only the SHA-256 of the cookie value is stored, so a database leak
    gives no usable session. Deleting the row signs that browser out."""

    __tablename__ = "user_sessions"

    token_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    ip: Mapped[str] = mapped_column(String(64), default="")
    user_agent: Mapped[str] = mapped_column(String(200), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class Lead(Base):
    """A person who called (or was added by staff). One row per phone number per tenant."""

    __tablename__ = "leads"
    __table_args__ = (UniqueConstraint("tenant_id", "phone", name="uq_leads_tenant_phone"),)

    id: Mapped[int] = mapped_column(BigIntPK, primary_key=True, autoincrement=True)
    tenant_id: Mapped[int] = _tenant_fk()
    name: Mapped[str] = mapped_column(String(100), default="")
    phone: Mapped[str] = mapped_column(String(32))
    email: Mapped[str] = mapped_column(String(200), default="")
    status: Mapped[str] = mapped_column(String(20), default="new")  # see LEAD_STATUSES
    source: Mapped[str] = mapped_column(String(20), default="call")  # call | manual
    notes: Mapped[str] = mapped_column(Text, default="")
    call_count: Mapped[int] = mapped_column(Integer, default=0)
    last_call_id: Mapped[int | None] = mapped_column(BigIntPK)
    last_contact_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow
    )


LEAD_STATUSES = ("new", "contacted", "qualified", "converted", "lost")


class AuditLog(Base):
    """Who changed what, from either dashboard. Never edited, only added to."""

    __tablename__ = "audit_log"

    id: Mapped[int] = mapped_column(BigIntPK, primary_key=True, autoincrement=True)
    tenant_id: Mapped[int | None] = mapped_column(Integer, index=True)
    user_id: Mapped[int | None] = mapped_column(Integer)
    user_email: Mapped[str] = mapped_column(String(200), default="")
    action: Mapped[str] = mapped_column(String(60))
    target: Mapped[str] = mapped_column(String(120), default="")
    data: Mapped[dict[str, Any]] = mapped_column(JsonType, default=dict)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, index=True
    )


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
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow
    )

    events: Mapped[list["CallEvent"]] = relationship(back_populates="call")
    turns: Mapped[list["TranscriptTurn"]] = relationship(back_populates="call")


class CallEvent(Base):
    __tablename__ = "call_events"

    id: Mapped[int] = mapped_column(BigIntPK, primary_key=True, autoincrement=True)
    call_id: Mapped[int] = mapped_column(ForeignKey("calls.id", ondelete="CASCADE"), index=True)
    type: Mapped[str] = mapped_column(String(64))
    data: Mapped[dict[str, Any]] = mapped_column(JsonType, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    call: Mapped[Call] = relationship(back_populates="events")


class TranscriptTurn(Base):
    __tablename__ = "transcript_turns"

    id: Mapped[int] = mapped_column(BigIntPK, primary_key=True, autoincrement=True)
    call_id: Mapped[int] = mapped_column(ForeignKey("calls.id", ondelete="CASCADE"), index=True)
    role: Mapped[str] = mapped_column(String(20))  # "caller" or "agent"
    text: Mapped[str] = mapped_column(Text)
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
    status: Mapped[str] = mapped_column(String(20), default="booked")  # booked | cancelled
    booked_via_call: Mapped[str | None] = mapped_column(String(64))
    # "local" = our own booking, "calcom" = the booking lives in Cal.diy (external_id = its uid).
    source: Mapped[str] = mapped_column(String(20), default="local")
    external_id: Mapped[str | None] = mapped_column(String(64), unique=True)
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
