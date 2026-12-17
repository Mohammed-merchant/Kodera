"""Multi-client platform: tenants, their phone numbers, users and sessions, leads, audit log.

The existing install becomes tenant 1 (named after CLINIC_NAME). Every existing call and
appointment is moved to it, and new rows default to it, so a single-clinic server keeps working
exactly as before. One booking per slot is now per tenant (two clients may both book 5 PM).

Revision ID: 0007
Revises: 0006
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0007"
down_revision: str | None = "0006"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

BOOKED = sa.text("status = 'booked'")
NOW = sa.func.now()
JSON = sa.JSON().with_variant(postgresql.JSONB(), "postgresql")


def _default_name() -> str:
    try:
        from app.core.config import get_settings

        return get_settings().clinic_name[:120] or "Default workspace"
    except Exception:
        return "Default workspace"


def upgrade() -> None:
    op.create_table(
        "tenants",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("slug", sa.String(48), nullable=False, unique=True),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("industry", sa.String(40), nullable=False, server_default="healthcare"),
        sa.Column("status", sa.String(20), nullable=False, server_default="active"),
        sa.Column("plan", sa.String(20), nullable=False, server_default="starter"),
        sa.Column("monthly_minutes", sa.Integer(), nullable=False, server_default="1000"),
        sa.Column("contact_email", sa.String(200), nullable=False, server_default=""),
        sa.Column("agent_config", JSON, nullable=False, server_default=sa.text("'{}'")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=NOW),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=NOW),
    )
    tenants = sa.table(
        "tenants", sa.column("id", sa.Integer()), sa.column("slug", sa.String()),
        sa.column("name", sa.String()),
    )  # fmt: skip
    op.bulk_insert(tenants, [{"id": 1, "slug": "default", "name": _default_name()}])
    if op.get_bind().dialect.name == "postgresql":  # the explicit id=1 did not move the sequence
        op.execute("SELECT setval(pg_get_serial_sequence('tenants', 'id'), 1)")

    op.create_table(
        "tenant_numbers",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("tenant_id", sa.Integer(), sa.ForeignKey("tenants.id", ondelete="CASCADE"),
                  nullable=False, index=True),
        sa.Column("number", sa.String(32), nullable=False, unique=True),
        sa.Column("label", sa.String(60), nullable=False, server_default=""),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=NOW),
    )  # fmt: skip
    op.create_table(
        "users",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("email", sa.String(200), nullable=False, unique=True),
        sa.Column("name", sa.String(100), nullable=False, server_default=""),
        sa.Column("password_hash", sa.String(300), nullable=False),
        sa.Column("scope", sa.String(10), nullable=False),
        sa.Column("role", sa.String(20), nullable=False),
        sa.Column("tenant_id", sa.Integer(), sa.ForeignKey("tenants.id", ondelete="CASCADE"),
                  index=True),
        sa.Column("active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("last_login_at", sa.DateTime(timezone=True)),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=NOW),
    )  # fmt: skip
    op.create_table(
        "user_sessions",
        sa.Column("token_hash", sa.String(64), primary_key=True),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"),
                  nullable=False, index=True),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("ip", sa.String(64), nullable=False, server_default=""),
        sa.Column("user_agent", sa.String(200), nullable=False, server_default=""),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=NOW),
    )  # fmt: skip
    op.create_table(
        "leads",
        sa.Column("id", sa.BigInteger().with_variant(sa.Integer(), "sqlite"), primary_key=True,
                  autoincrement=True),
        sa.Column("tenant_id", sa.Integer(), sa.ForeignKey("tenants.id", ondelete="RESTRICT"),
                  nullable=False, index=True, server_default="1"),
        sa.Column("name", sa.String(100), nullable=False, server_default=""),
        sa.Column("phone", sa.String(32), nullable=False),
        sa.Column("email", sa.String(200), nullable=False, server_default=""),
        sa.Column("status", sa.String(20), nullable=False, server_default="new"),
        sa.Column("source", sa.String(20), nullable=False, server_default="call"),
        sa.Column("notes", sa.Text(), nullable=False, server_default=""),
        sa.Column("call_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("last_call_id", sa.BigInteger()),
        sa.Column("last_contact_at", sa.DateTime(timezone=True)),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=NOW),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=NOW),
        sa.UniqueConstraint("tenant_id", "phone", name="uq_leads_tenant_phone"),
    )  # fmt: skip
    op.create_table(
        "audit_log",
        sa.Column("id", sa.BigInteger().with_variant(sa.Integer(), "sqlite"), primary_key=True,
                  autoincrement=True),
        sa.Column("tenant_id", sa.Integer(), index=True),
        sa.Column("user_id", sa.Integer()),
        sa.Column("user_email", sa.String(200), nullable=False, server_default=""),
        sa.Column("action", sa.String(60), nullable=False),
        sa.Column("target", sa.String(120), nullable=False, server_default=""),
        sa.Column("data", JSON, nullable=False, server_default=sa.text("'{}'")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=NOW,
                  index=True),
    )  # fmt: skip

    # Existing calls and appointments belong to tenant 1; new rows too unless told otherwise.
    for table in ("calls", "appointments"):
        with op.batch_alter_table(table) as batch:
            batch.add_column(
                sa.Column("tenant_id", sa.Integer(), nullable=False, server_default="1")
            )
            batch.create_foreign_key(
                f"fk_{table}_tenant", "tenants", ["tenant_id"], ["id"], ondelete="RESTRICT"
            )
        op.create_index(f"ix_{table}_tenant_id", table, ["tenant_id"])

    op.drop_index("uq_appointments_booked_doctor_slot", table_name="appointments")
    op.create_index(
        "uq_appointments_booked_tenant_doctor_slot", "appointments",
        ["tenant_id", "doctor", "slot_start"],
        unique=True, postgresql_where=BOOKED, sqlite_where=BOOKED,
    )  # fmt: skip


def downgrade() -> None:
    op.drop_index("uq_appointments_booked_tenant_doctor_slot", table_name="appointments")
    op.create_index(
        "uq_appointments_booked_doctor_slot", "appointments", ["doctor", "slot_start"],
        unique=True, postgresql_where=BOOKED, sqlite_where=BOOKED,
    )  # fmt: skip
    for table in ("appointments", "calls"):
        op.drop_index(f"ix_{table}_tenant_id", table_name=table)
        with op.batch_alter_table(table) as batch:
            batch.drop_constraint(f"fk_{table}_tenant", type_="foreignkey")
            batch.drop_column("tenant_id")
    for table in ("audit_log", "leads", "user_sessions", "users", "tenant_numbers", "tenants"):
        op.drop_table(table)
