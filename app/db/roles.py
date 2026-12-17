"""The database role the app runs as.

Postgres row-level security does not apply to superusers or to roles with BYPASSRLS, and the
official Postgres image makes POSTGRES_USER a superuser. So:

    owner role (POSTGRES_USER, e.g. "app")    runs migrations: MIGRATIONS_DATABASE_URL
    runtime role ("app_rw", made here)        the app and worker: DATABASE_URL

`app_rw` can read and write rows but cannot change tables, and RLS applies to it.
Create it once: uv run python -m app.cli create-app-role app_rw
"""

import re

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

ROLE_RE = re.compile(r"^[a-z_][a-z0-9_]{1,40}$")


def grant_statements(role: str, database: str) -> list[str]:
    if not ROLE_RE.match(role) or not ROLE_RE.match(database):
        raise ValueError("role and database: lower-case letters, digits, underscores")
    return [
        f"GRANT CONNECT ON DATABASE {database} TO {role}",
        f"GRANT USAGE ON SCHEMA public TO {role}",
        f"GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO {role}",
        f"GRANT USAGE, SELECT, UPDATE ON ALL SEQUENCES IN SCHEMA public TO {role}",
        # Tables made by later migrations (run by the owner) are granted automatically.
        f"ALTER DEFAULT PRIVILEGES IN SCHEMA public "
        f"GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO {role}",
        f"ALTER DEFAULT PRIVILEGES IN SCHEMA public "
        f"GRANT USAGE, SELECT, UPDATE ON SEQUENCES TO {role}",
    ]


async def create_runtime_role(owner_engine: AsyncEngine, role: str, password: str) -> None:
    if not ROLE_RE.match(role):
        raise ValueError("role: lower-case letters, digits, underscores")
    async with owner_engine.begin() as conn:
        database = (await conn.execute(text("SELECT current_database()"))).scalar_one()
        exists = (
            await conn.execute(text("SELECT 1 FROM pg_roles WHERE rolname = :r"), {"r": role})
        ).scalar()
        verb = "ALTER" if exists else "CREATE"
        # CREATE/ALTER ROLE takes no bind parameters: the role name was checked against
        # ROLE_RE, the password is a quoted literal (quotes doubled; standard strings).
        literal = "'" + password.replace("'", "''") + "'"
        # exec_driver_sql: no ":name" parsing, so any character in the password is safe.
        await conn.exec_driver_sql(
            f"{verb} ROLE {role} LOGIN NOSUPERUSER NOBYPASSRLS NOCREATEDB NOCREATEROLE "
            f"PASSWORD {literal}"
        )
        for stmt in grant_statements(role, database):
            await conn.execute(text(stmt))


async def rls_enforced(engine: AsyncEngine) -> bool | None:
    """False when the app's own role skips row-level security (None: not Postgres)."""
    if engine.dialect.name != "postgresql":
        return None
    async with engine.connect() as conn:
        row = (
            await conn.execute(
                text("SELECT rolsuper, rolbypassrls FROM pg_roles WHERE rolname = current_user")
            )
        ).one()
    return not (row[0] or row[1])
