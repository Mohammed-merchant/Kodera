"""Platform foundation (PLAN.md Phase 2): plans and limits, number inventory, JWT refresh tokens,
invitations, templates, versioned agents, contacts, notifications, webhooks, usage, invoices,
flags, tool log, call insight columns, and Postgres row-level security.

Existing data moves forward:
  roles      owner/developer -> super_admin, support -> support,
             admin -> tenant_owner, manager -> tenant_manager, viewer -> tenant_viewer
  tenants    plan -> plan_key; monthly_minutes -> tenant_limits override; trial -> active;
             industry healthcare -> clinic; agent_config -> agent version 1 (live)
  numbers    tenant_numbers -> phone_numbers (assigned)
  leads      -> contacts (qualified -> contacted)
  sessions   user_sessions dropped: everyone signs in again

Downgrade is not supported (restore the backup taken before upgrading).

Revision ID: 0008
Revises: 0007
"""

import json
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0008"
down_revision: str | None = "0007"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

NOW = sa.func.now()
JSON = sa.JSON().with_variant(postgresql.JSONB(), "postgresql")
BIG = sa.BigInteger().with_variant(sa.Integer(), "sqlite")
EMPTY_LIST = sa.text("'[]'")
EMPTY_OBJ = sa.text("'{}'")

PLANS = (
    ("trial", "Trial", 0, 100, 1, 0),
    ("starter", "Starter", 499900, 1000, 2, 600),
    ("growth", "Growth", 1499900, 4000, 5, 500),
    ("enterprise", "Enterprise", 4999900, 15000, 20, 400),
)
TEMPLATES = (
    ("clinic", "Clinic / hospital", "Appointments with doctors, fees, timings; no medical advice."),
    ("real_estate", "Real estate", "Property enquiries, site-visit booking, lead capture."),
    ("restaurant", "Restaurant", "Table reservations, timings, menu questions, messages."),
    ("other", "Other business", "General receptionist: answers questions, takes messages."),
)
ROLE_MAP = {
    "owner": "super_admin",
    "developer": "super_admin",
    "support": "support",
    "admin": "tenant_owner",
    "manager": "tenant_manager",
    "viewer": "tenant_viewer",
}
TENANT_TABLES = (
    "calls",
    "call_events",
    "transcript_turns",
    "appointments",
    "contacts",
    "agent_versions",
    "knowledge_files",
    "notification_settings",
    "webhooks",
    "webhook_deliveries",
    "usage_daily",
    "invoices",
    "tool_invocations",
)


def _tenant_col(nullable: bool = False, default: bool = False) -> sa.Column:  # type: ignore[type-arg]
    return sa.Column(
        "tenant_id",
        sa.Integer(),
        sa.ForeignKey("tenants.id", ondelete="CASCADE"),
        nullable=nullable,
        index=True,
        server_default="1" if default else None,
    )


def _ts(name: str = "created_at") -> sa.Column:  # type: ignore[type-arg]
    return sa.Column(name, sa.DateTime(timezone=True), nullable=False, server_default=NOW)


def upgrade() -> None:
    bind = op.get_bind()
    pg = bind.dialect.name == "postgresql"

    # ---- plans and limits ----
    op.create_table(
        "plans",
        sa.Column("key", sa.String(32), primary_key=True),
        sa.Column("name", sa.String(60), nullable=False),
        sa.Column("price_month", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("currency", sa.String(3), nullable=False, server_default="INR"),
        sa.Column("included_minutes", sa.Integer(), nullable=False, server_default="500"),
        sa.Column("max_concurrent_calls", sa.Integer(), nullable=False, server_default="2"),
        sa.Column("overage_rate", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("features", JSON, nullable=False, server_default=EMPTY_OBJ),
        sa.Column("active", sa.Boolean(), nullable=False, server_default=sa.true()),
        _ts(),
    )
    plans = sa.table(
        "plans",
        sa.column("key"),
        sa.column("name"),
        sa.column("price_month"),
        sa.column("included_minutes"),
        sa.column("max_concurrent_calls"),
        sa.column("overage_rate"),
    )
    op.bulk_insert(
        plans,
        [
            dict(
                zip(
                    (
                        "key",
                        "name",
                        "price_month",
                        "included_minutes",
                        "max_concurrent_calls",
                        "overage_rate",
                    ),
                    p,
                    strict=True,
                )
            )
            for p in PLANS
        ],
    )
    included = {p[0]: p[3] for p in PLANS}

    op.create_table(
        "tenant_limits",
        sa.Column(
            "tenant_id",
            sa.Integer(),
            sa.ForeignKey("tenants.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("included_minutes", sa.Integer()),
        sa.Column("max_concurrent_calls", sa.Integer()),
        sa.Column("soft_warning_pct", sa.Integer(), nullable=False, server_default="80"),
        sa.Column("hard_block", sa.Boolean(), nullable=False, server_default=sa.true()),
        _ts("updated_at"),
    )

    # ---- tenants ----
    rows = (
        bind.execute(
            sa.text("SELECT id, plan, monthly_minutes, status, industry, agent_config FROM tenants")
        )
        .mappings()
        .all()
    )
    with op.batch_alter_table("tenants") as batch:
        batch.add_column(
            sa.Column("agent_status", sa.String(10), nullable=False, server_default="live")
        )
        batch.add_column(
            sa.Column("timezone", sa.String(60), nullable=False, server_default="Asia/Kolkata")
        )
        batch.add_column(
            sa.Column("plan_key", sa.String(32), nullable=False, server_default="starter")
        )
        batch.add_column(sa.Column("live_agent_version_id", sa.Integer()))
        batch.create_foreign_key(
            "fk_tenants_plan", "plans", ["plan_key"], ["key"], ondelete="RESTRICT"
        )
    for r in rows:
        plan = r["plan"] if r["plan"] in included else "starter"
        status = {"trial": "active"}.get(r["status"], r["status"])
        industry = {"healthcare": "clinic"}.get(r["industry"], r["industry"])
        bind.execute(
            sa.text("UPDATE tenants SET plan_key=:p, status=:s, industry=:i WHERE id=:id"),
            {"p": plan, "s": status, "i": industry, "id": r["id"]},
        )
        if r["monthly_minutes"] != included[plan]:
            bind.execute(
                sa.text("INSERT INTO tenant_limits (tenant_id, included_minutes) VALUES (:t, :m)"),
                {"t": r["id"], "m": r["monthly_minutes"]},
            )
    with op.batch_alter_table("tenants") as batch:
        batch.drop_column("plan")
        batch.drop_column("monthly_minutes")

    # ---- numbers ----
    op.create_table(
        "phone_numbers",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("number", sa.String(32), nullable=False, unique=True),
        sa.Column("provider", sa.String(20), nullable=False, server_default="exotel"),
        sa.Column("region", sa.String(2), nullable=False, server_default="IN"),
        sa.Column("status", sa.String(20), nullable=False, server_default="available"),
        sa.Column(
            "tenant_id", sa.Integer(), sa.ForeignKey("tenants.id", ondelete="SET NULL"), index=True
        ),
        sa.Column("label", sa.String(60), nullable=False, server_default=""),
        sa.Column("capabilities", JSON, nullable=False, server_default=EMPTY_LIST),
        sa.Column("monthly_cost", sa.Integer(), nullable=False, server_default="0"),
        _ts(),
    )
    for n in bind.execute(
        sa.text("SELECT tenant_id, number, label FROM tenant_numbers")
    ).mappings():
        region = "IN" if str(n["number"]).startswith("+91") else "US"
        bind.execute(
            sa.text(
                "INSERT INTO phone_numbers (tenant_id, number, label, status, region) "
                "VALUES (:t, :n, :l, 'assigned', :r)"
            ),
            {"t": n["tenant_id"], "n": n["number"], "l": n["label"], "r": region},
        )
    op.drop_table("tenant_numbers")

    # ---- users and sessions ----
    with op.batch_alter_table("users") as batch:
        batch.add_column(sa.Column("totp_secret", sa.String(200)))
        batch.add_column(
            sa.Column("failed_logins", sa.Integer(), nullable=False, server_default="0")
        )
        batch.add_column(sa.Column("locked_until", sa.DateTime(timezone=True)))
    for old, new in ROLE_MAP.items():
        bind.execute(
            sa.text("UPDATE users SET role=:new WHERE role=:old"), {"new": new, "old": old}
        )
    op.drop_table("user_sessions")
    op.create_table(
        "refresh_tokens",
        sa.Column("token_hash", sa.String(64), primary_key=True),
        sa.Column(
            "user_id",
            sa.Integer(),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
            index=True,
        ),
        sa.Column("family_id", sa.String(32), nullable=False, index=True),
        sa.Column("acting_tenant_id", sa.Integer()),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("revoked_at", sa.DateTime(timezone=True)),
        sa.Column("replaced_by", sa.String(64)),
        sa.Column("ip", sa.String(64), nullable=False, server_default=""),
        sa.Column("user_agent", sa.String(200), nullable=False, server_default=""),
        _ts(),
    )
    op.create_table(
        "one_time_tokens",
        sa.Column("token_hash", sa.String(64), primary_key=True),
        sa.Column("kind", sa.String(20), nullable=False),
        sa.Column("email", sa.String(200), nullable=False),
        _tenant_col(nullable=True),
        sa.Column("role", sa.String(20), nullable=False, server_default=""),
        sa.Column("created_by", sa.Integer()),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("used_at", sa.DateTime(timezone=True)),
        _ts(),
    )

    # ---- prompts and agents ----
    op.create_table(
        "base_prompt_versions",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("version", sa.Integer(), nullable=False, unique=True),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("status", sa.String(12), nullable=False, server_default="draft"),
        sa.Column("note", sa.String(300), nullable=False, server_default=""),
        sa.Column("created_by", sa.Integer()),
        _ts(),
    )
    op.create_table(
        "industry_templates",
        sa.Column("key", sa.String(40), primary_key=True),
        sa.Column("name", sa.String(80), nullable=False),
        sa.Column("description", sa.String(300), nullable=False, server_default=""),
        sa.Column("active", sa.Boolean(), nullable=False, server_default=sa.true()),
        _ts(),
    )
    op.bulk_insert(
        sa.table(
            "industry_templates", sa.column("key"), sa.column("name"), sa.column("description")
        ),
        [{"key": k, "name": n, "description": d} for k, n, d in TEMPLATES],
    )
    op.create_table(
        "industry_template_versions",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column(
            "template_key",
            sa.String(40),
            sa.ForeignKey("industry_templates.key", ondelete="CASCADE"),
            nullable=False,
            index=True,
        ),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("role_prompt", sa.Text(), nullable=False, server_default=""),
        sa.Column("default_greeting", sa.String(400), nullable=False, server_default=""),
        sa.Column("default_actions", JSON, nullable=False, server_default=EMPTY_LIST),
        sa.Column("guard_rules", JSON, nullable=False, server_default=EMPTY_LIST),
        sa.Column("stt_hints", sa.Text(), nullable=False, server_default=""),
        sa.Column("sample_instructions", sa.Text(), nullable=False, server_default=""),
        sa.Column("status", sa.String(12), nullable=False, server_default="draft"),
        sa.Column("note", sa.String(300), nullable=False, server_default=""),
        sa.Column("created_by", sa.Integer()),
        _ts(),
        sa.UniqueConstraint("template_key", "version", name="uq_template_version"),
    )
    op.create_table(
        "agent_versions",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        _tenant_col(),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("config", JSON, nullable=False, server_default=EMPTY_OBJ),
        sa.Column("template_version_id", sa.Integer()),
        sa.Column("base_version_id", sa.Integer()),
        sa.Column("status", sa.String(12), nullable=False, server_default="draft"),
        sa.Column("note", sa.String(300), nullable=False, server_default=""),
        sa.Column("compiled_prompt_hash", sa.String(64), nullable=False, server_default=""),
        sa.Column("created_by", sa.Integer()),
        _ts(),
        sa.UniqueConstraint("tenant_id", "version", name="uq_agent_version"),
    )
    for r in rows:
        config = r["agent_config"]
        if isinstance(config, str):
            config = json.loads(config or "{}")
        bind.execute(
            sa.text(
                "INSERT INTO agent_versions (tenant_id, version, config, status, note) "
                "VALUES (:t, 1, :c, 'live', 'Moved from the single agent config')"
            ).bindparams(sa.bindparam("c", type_=JSON)),
            {"t": r["id"], "c": config or {}},
        )
        vid = bind.execute(
            sa.text("SELECT id FROM agent_versions WHERE tenant_id=:t AND version=1"),
            {"t": r["id"]},
        ).scalar()
        bind.execute(
            sa.text("UPDATE tenants SET live_agent_version_id=:v WHERE id=:t"),
            {"v": vid, "t": r["id"]},
        )
    op.create_table(
        "knowledge_files",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        _tenant_col(),
        sa.Column("filename", sa.String(200), nullable=False),
        sa.Column("storage_key", sa.String(300), nullable=False),
        sa.Column("bytes", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("extracted_text", sa.Text(), nullable=False, server_default=""),
        sa.Column("status", sa.String(12), nullable=False, server_default="processing"),
        _ts(),
    )

    # ---- leads -> contacts ----
    op.create_table(
        "contacts",
        sa.Column("id", BIG, primary_key=True, autoincrement=True),
        sa.Column(
            "tenant_id",
            sa.Integer(),
            sa.ForeignKey("tenants.id", ondelete="RESTRICT"),
            nullable=False,
            index=True,
            server_default="1",
        ),
        sa.Column("name", sa.String(100), nullable=False, server_default=""),
        sa.Column("phone", sa.String(32), nullable=False),
        sa.Column("email", sa.String(200), nullable=False, server_default=""),
        sa.Column("status", sa.String(20), nullable=False, server_default="new"),
        sa.Column("source", sa.String(20), nullable=False, server_default="call"),
        sa.Column("notes", sa.Text(), nullable=False, server_default=""),
        sa.Column("tags", JSON, nullable=False, server_default=EMPTY_LIST),
        sa.Column("call_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("last_call_id", sa.BigInteger()),
        sa.Column("last_contact_at", sa.DateTime(timezone=True)),
        _ts(),
        _ts("updated_at"),
        sa.UniqueConstraint("tenant_id", "phone", name="uq_contacts_tenant_phone"),
    )
    bind.execute(
        sa.text(
            "INSERT INTO contacts (id, tenant_id, name, phone, email, status, source, notes, "
            "call_count, last_call_id, last_contact_at, created_at, updated_at) "
            "SELECT id, tenant_id, name, phone, email, "
            "CASE WHEN status = 'qualified' THEN 'contacted' ELSE status END, source, notes, "
            "call_count, last_call_id, last_contact_at, created_at, updated_at FROM leads"
        )
    )
    if pg:
        op.execute(
            "SELECT setval(pg_get_serial_sequence('contacts', 'id'), "
            "COALESCE((SELECT MAX(id) FROM contacts), 1))"
        )
    op.drop_table("leads")

    # ---- notifications, webhooks, usage, billing, flags ----
    op.create_table(
        "notification_settings",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        _tenant_col(),
        sa.Column("channel", sa.String(12), nullable=False),
        sa.Column("enabled", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("target", sa.String(300), nullable=False, server_default=""),
        sa.Column("events", JSON, nullable=False, server_default=EMPTY_LIST),
        _ts("updated_at"),
        sa.UniqueConstraint("tenant_id", "channel", name="uq_notification_channel"),
    )
    op.create_table(
        "webhooks",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        _tenant_col(),
        sa.Column("url", sa.String(500), nullable=False),
        sa.Column("secret_encrypted", sa.Text(), nullable=False, server_default=""),
        sa.Column("events", JSON, nullable=False, server_default=EMPTY_LIST),
        sa.Column("active", sa.Boolean(), nullable=False, server_default=sa.true()),
        _ts(),
    )
    op.create_table(
        "webhook_deliveries",
        sa.Column("id", BIG, primary_key=True, autoincrement=True),
        _tenant_col(),
        sa.Column(
            "webhook_id",
            sa.Integer(),
            sa.ForeignKey("webhooks.id", ondelete="CASCADE"),
            nullable=False,
            index=True,
        ),
        sa.Column("event", sa.String(60), nullable=False),
        sa.Column("payload", JSON, nullable=False, server_default=EMPTY_OBJ),
        sa.Column("status", sa.String(12), nullable=False, server_default="pending"),
        sa.Column("attempts", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("response_code", sa.Integer()),
        sa.Column("next_retry_at", sa.DateTime(timezone=True)),
        _ts(),
    )
    op.create_table(
        "usage_daily",
        sa.Column("id", BIG, primary_key=True, autoincrement=True),
        _tenant_col(),
        sa.Column("day", sa.Date(), nullable=False),
        sa.Column("calls", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("seconds", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("cost_telephony", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("cost_ai", sa.Integer(), nullable=False, server_default="0"),
        _ts("updated_at"),
        sa.UniqueConstraint("tenant_id", "day", name="uq_usage_tenant_day"),
    )
    op.create_table(
        "invoices",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        _tenant_col(),
        sa.Column("period", sa.String(7), nullable=False),
        sa.Column("amount", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("currency", sa.String(3), nullable=False, server_default="INR"),
        sa.Column("status", sa.String(12), nullable=False, server_default="draft"),
        sa.Column("pdf_key", sa.String(300), nullable=False, server_default=""),
        _ts(),
    )
    op.create_table(
        "feature_flags",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("key", sa.String(60), nullable=False),
        sa.Column("enabled", sa.Boolean(), nullable=False, server_default=sa.false()),
        _tenant_col(nullable=True),
        _ts("updated_at"),
        sa.UniqueConstraint("key", "tenant_id", name="uq_flag_key_tenant"),
    )
    op.create_table(
        "global_settings",
        sa.Column("key", sa.String(64), primary_key=True),
        sa.Column("value", JSON, nullable=False, server_default=EMPTY_OBJ),
        _ts("updated_at"),
    )
    op.create_table(
        "tool_invocations",
        sa.Column("id", BIG, primary_key=True, autoincrement=True),
        sa.Column(
            "tenant_id",
            sa.Integer(),
            sa.ForeignKey("tenants.id", ondelete="RESTRICT"),
            nullable=False,
            index=True,
            server_default="1",
        ),
        sa.Column("call_id", BIG, sa.ForeignKey("calls.id", ondelete="CASCADE"), index=True),
        sa.Column("tool", sa.String(60), nullable=False),
        sa.Column("arguments", JSON, nullable=False, server_default=EMPTY_OBJ),
        sa.Column("result", sa.Text(), nullable=False, server_default=""),
        sa.Column("ok", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("duration_ms", sa.Integer()),
        _ts(),
    )

    # ---- audit, calls, transcript, appointments ----
    with op.batch_alter_table("audit_log") as batch:
        batch.add_column(sa.Column("impersonating_user_id", sa.Integer()))
        batch.add_column(sa.Column("ip", sa.String(64), nullable=False, server_default=""))
    with op.batch_alter_table("calls") as batch:
        batch.add_column(
            sa.Column("missed", sa.Boolean(), nullable=False, server_default=sa.false())
        )
        batch.add_column(sa.Column("end_reason", sa.String(40)))
        batch.add_column(sa.Column("agent_version_id", sa.Integer()))
        batch.add_column(sa.Column("recording_key", sa.String(300)))
        batch.add_column(sa.Column("recording_duration_ms", sa.Integer()))
        batch.add_column(sa.Column("summary", sa.Text()))
        batch.add_column(sa.Column("extracted", JSON, nullable=False, server_default=EMPTY_OBJ))
        batch.add_column(sa.Column("sentiment", sa.Float()))
        batch.add_column(sa.Column("sentiment_label", sa.String(10)))
        batch.add_column(sa.Column("tags", JSON, nullable=False, server_default=EMPTY_LIST))
        batch.add_column(sa.Column("reviewed_at", sa.DateTime(timezone=True)))
        batch.add_column(sa.Column("reviewed_by", sa.Integer()))
        for c in ("cost_telephony", "cost_stt", "cost_llm", "cost_tts"):
            batch.add_column(sa.Column(c, sa.Integer(), nullable=False, server_default="0"))
    for table in ("call_events", "transcript_turns"):
        with op.batch_alter_table(table) as batch:
            batch.add_column(
                sa.Column("tenant_id", sa.Integer(), nullable=False, server_default="1")
            )
            batch.create_foreign_key(
                f"fk_{table}_tenant", "tenants", ["tenant_id"], ["id"], ondelete="RESTRICT"
            )
        op.create_index(f"ix_{table}_tenant_id", table, ["tenant_id"])
        bind.execute(
            sa.text(
                f"UPDATE {table} SET tenant_id = "
                f"(SELECT tenant_id FROM calls WHERE calls.id = {table}.call_id)"
            )
        )
    with op.batch_alter_table("transcript_turns") as batch:
        batch.add_column(sa.Column("start_ms", sa.Integer()))
        batch.add_column(sa.Column("end_ms", sa.Integer()))
    with op.batch_alter_table("appointments") as batch:
        batch.add_column(sa.Column("rescheduled_from_id", sa.BigInteger()))
        batch.add_column(sa.Column("call_id", sa.BigInteger()))

    # ---- row-level security (Postgres) ----
    if pg:
        for table in TENANT_TABLES:
            op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
            # FORCE: the app connects as the tables' owner, which RLS would otherwise skip.
            op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
            # NULLIF, not "= '' OR ...::int": Postgres does not promise to short-circuit OR,
            # and ''::int would fail every unscoped query (call saving, the worker).
            rule = (
                "(NULLIF(current_setting('app.tenant_id', true), '') IS NULL "
                "OR tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::int)"
            )
            op.execute(f"CREATE POLICY tenant_isolation ON {table} USING {rule} WITH CHECK {rule}")


def downgrade() -> None:
    raise NotImplementedError(
        "0008 moves data between tables; restore the database backup taken before upgrading."
    )
