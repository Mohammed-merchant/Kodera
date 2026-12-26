"""Postgres row-level security: the second wall between tenants.

Every tenant-owned table has a policy (migration 0008):

    tenant_id = current_setting('app.tenant_id')      when app.tenant_id is set
    every row                                          when it is not set (system code)

`rls_tenant` is set by the tenant API (app/api/v1/deps.py) and by the voice pipeline for the
length of a call. At the start of every transaction the hook below copies it into the
transaction-local setting, so even a query that forgot its tenant filter cannot read or write
another tenant's rows. SQLite (tests) has no RLS; the hook does nothing there.
"""

from contextvars import ContextVar
from typing import Any

from sqlalchemy import event, text
from sqlalchemy.orm import Session

rls_tenant: ContextVar[int | None] = ContextVar("rls_tenant", default=None)

# Tables with a tenant_id policy. Kept here so the migration and the tests share one list.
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
    "campaigns",  # 0014
    "campaign_contacts",
    "do_not_call",
)


@event.listens_for(Session, "after_begin")
def _set_tenant(session: Session, transaction: Any, connection: Any) -> None:
    if connection.dialect.name != "postgresql":
        return
    tenant = rls_tenant.get()
    # set_config(..., true) lasts until the end of this transaction only, so a pooled
    # connection never carries one request's tenant into the next.
    connection.execute(
        text("SELECT set_config('app.tenant_id', :t, true)"),
        {"t": "" if tenant is None else str(tenant)},
    )
