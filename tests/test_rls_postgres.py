"""Row-level security on a real Postgres (the second wall between tenants).

Runs only with TEST_POSTGRES_URL pointing at an EMPTY database, as its owner (a superuser is fine:
the test creates its own restricted role, like production must):

    TEST_POSTGRES_URL=postgresql+asyncpg://postgres:@127.0.0.1:5432/rlstest \
        uv run pytest tests/test_rls_postgres.py
"""

import asyncio
import os
import subprocess
import sys
from collections.abc import AsyncIterator
from datetime import UTC, datetime

import pytest
import pytest_asyncio
from sqlalchemy import select, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine

from app.db.models import Call, Contact, Tenant
from app.db.rls import TENANT_TABLES, rls_tenant
from app.db.roles import create_runtime_role, rls_enforced
from app.db.session import create_session_factory

URL = os.environ.get("TEST_POSTGRES_URL", "")
pytestmark = pytest.mark.skipif(not URL, reason="set TEST_POSTGRES_URL to run the Postgres tests")
ROLE, PASSWORD = "app_rw_test", "Rls-test-pass'1:x"  # quote and colon on purpose


@pytest_asyncio.fixture
async def engines() -> AsyncIterator[tuple[AsyncEngine, AsyncEngine]]:
    owner = create_async_engine(URL)
    async with owner.begin() as conn:
        tables = (
            await conn.execute(text("SELECT count(*) FROM pg_tables WHERE schemaname='public'"))
        ).scalar()
    if not tables:
        env = {**os.environ, "DATABASE_URL": URL, "MIGRATIONS_DATABASE_URL": URL}
        await asyncio.to_thread(
            subprocess.run,
            [sys.executable, "-m", "alembic", "-c", "app/db/alembic.ini", "upgrade", "head"],
            check=True,
            env=env,
        )
    await create_runtime_role(owner, ROLE, PASSWORD)
    async with owner.begin() as conn:
        for table in ("contacts", "calls"):
            await conn.execute(text(f"DELETE FROM {table}"))
        await conn.execute(text("DELETE FROM tenants WHERE id > 1"))
        await conn.execute(
            text(
                "INSERT INTO tenants (id, slug, name) VALUES (2, 'other', 'Other') "
                "ON CONFLICT DO NOTHING"
            )
        )
    url = make_url(URL).set(username=ROLE, password=PASSWORD)
    app_engine = create_async_engine(url)
    yield owner, app_engine
    await app_engine.dispose()
    await owner.dispose()


async def test_app_role_is_subject_to_rls(engines: tuple[AsyncEngine, AsyncEngine]) -> None:
    owner, app_engine = engines
    assert await rls_enforced(app_engine) is True


async def test_every_tenant_table_has_a_policy(engines: tuple[AsyncEngine, AsyncEngine]) -> None:
    owner, _ = engines
    async with owner.connect() as conn:
        rows = (
            (
                await conn.execute(
                    text("SELECT tablename FROM pg_policies WHERE policyname = 'tenant_isolation'")
                )
            )
            .scalars()
            .all()
        )
    assert set(rows) == set(TENANT_TABLES)


async def test_a_query_without_a_tenant_filter_still_sees_one_tenant(
    engines: tuple[AsyncEngine, AsyncEngine],
) -> None:
    _, app_engine = engines
    factory = create_session_factory(app_engine)
    now = datetime.now(UTC)
    async with factory() as s, s.begin():  # system code (no scope): may write any tenant
        s.add_all(
            [
                Call(tenant_id=1, provider_call_id="rls-1", started_at=now, from_number="111"),
                Call(tenant_id=2, provider_call_id="rls-2", started_at=now, from_number="222"),
                Contact(tenant_id=1, phone="111"),
                Contact(tenant_id=2, phone="222"),
            ]
        )

    token = rls_tenant.set(2)
    try:
        async with factory() as s:
            # Deliberately NO tenant filter: only RLS stands between the tenants here.
            calls = (await s.scalars(select(Call.from_number))).all()
            contacts = (await s.scalars(select(Contact.phone))).all()
            assert calls == ["222"] and contacts == ["222"]
            # Tenants are not tenant-owned: readable, but that table holds no client data.
            assert len((await s.scalars(select(Tenant.id))).all()) >= 2
        # Writing a row for another tenant is refused by the policy's WITH CHECK.
        with pytest.raises(DBAPIError):
            async with factory() as s, s.begin():
                s.add(Call(tenant_id=1, provider_call_id="rls-x", started_at=now))
        # Changing another tenant's rows silently matches nothing.
        async with factory() as s, s.begin():
            result = await s.execute(text("UPDATE calls SET status = 'hacked'"))
            assert result.rowcount == 1  # only tenant 2's own call
    finally:
        rls_tenant.reset(token)

    async with factory() as s:  # outside the scope again: system code sees everything
        statuses = dict((await s.execute(select(Call.tenant_id, Call.status))).all())
    assert statuses[1] != "hacked" and statuses[2] == "hacked"
