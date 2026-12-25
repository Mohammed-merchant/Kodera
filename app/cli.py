"""Small admin commands.

uv run python -m app.cli create-owner you@company.com "Your Name"
    Creates a super admin for the admin dashboard. Asks for the password (not echoed).
uv run python -m app.cli reset-password someone@company.com
    Sets a new password for any account and signs it out everywhere.
uv run python -m app.cli reset-two-factor someone@company.com
    Switches two-step sign-in off for an account whose phone is lost (it sets it up again).
uv run python -m app.cli encrypt-existing
    After DATA_ENCRYPTION_KEY is set: encrypts recordings, knowledge files and stored secrets
    saved before (new ones are encrypted as they are saved). Safe to run again.
uv run python -m app.cli create-app-role app_rw
    Creates (or updates) the database role the app runs as, so row-level security applies.
    Runs as MIGRATIONS_DATABASE_URL (the owner). Asks for the role's password.
"""

import asyncio
import getpass
import sys

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.core.passwords import hash_password, password_problem
from app.db.models import User
from app.db.session import create_session_factory
from app.services.auth import revoke_user


async def create_platform_user(
    factory: async_sessionmaker[AsyncSession],
    email: str,
    password: str,
    *,
    name: str = "",
    role: str = "super_admin",
    only_if_none: bool = False,
) -> bool:
    """Returns False when nothing was created (only_if_none and a developer already exists)."""
    if problem := password_problem(password):
        raise ValueError(problem)
    async with factory() as session, session.begin():
        if only_if_none and await session.scalar(
            select(User.id).where(User.scope == "platform").limit(1)
        ):
            return False
        session.add(
            User(
                email=email.strip().lower(),
                name=name,
                role=role,
                scope="platform",
                password_hash=hash_password(password),
            )  # fmt: skip
        )
    return True


def _ask_password() -> str:
    first = getpass.getpass("Password: ")
    if first != getpass.getpass("Again: "):
        sys.exit("The passwords differ.")
    if problem := password_problem(first):
        sys.exit(problem)
    return first


async def _main(argv: list[str]) -> None:
    from app.core.config import get_settings

    if argv[:1] == ["encrypt-existing"]:
        await _encrypt_existing()
        return
    if len(argv) < 2 or argv[0] not in (
        "create-owner",
        "reset-password",
        "reset-two-factor",
        "create-app-role",
    ):
        sys.exit(__doc__)
    if argv[0] == "create-app-role":
        from app.db.roles import create_runtime_role

        settings = get_settings()
        owner = create_async_engine(settings.migrations_database_url or settings.database_url)
        try:
            await create_runtime_role(owner, argv[1], getpass.getpass("Password for the role: "))
        finally:
            await owner.dispose()
        print(
            f"Role {argv[1]} ready. Set DATABASE_URL to use it; keep MIGRATIONS_DATABASE_URL "
            "on the owner."
        )
        return
    engine = create_async_engine(get_settings().database_url)
    factory = create_session_factory(engine)
    try:
        if argv[0] == "create-owner":
            name = argv[2] if len(argv) > 2 else ""
            await create_platform_user(factory, argv[1], _ask_password(), name=name)
            print(f"Owner {argv[1]} created. Sign in at the dashboard.")
        elif argv[0] == "reset-two-factor":
            # The only super admin lost their phone (nobody else can reset it in the dashboard).
            async with factory() as session, session.begin():
                user = await session.scalar(select(User).where(User.email == argv[1].lower()))
                if user is None:
                    sys.exit("No such account.")
                user.totp_secret, user.totp_last_step = None, None
            print("Two-step sign-in is off for this account; set it up again after signing in.")
        else:
            async with factory() as session, session.begin():
                user = await session.scalar(select(User).where(User.email == argv[1].lower()))
                if user is None:
                    sys.exit("No such account.")
                user.password_hash = hash_password(_ask_password())
                user_id = user.id
            await revoke_user(factory, user_id)
            print("Password changed; the account was signed out everywhere.")
    finally:
        await engine.dispose()


async def _encrypt_existing() -> None:
    from app.business import integrations
    from app.core import crypto
    from app.core.config import get_settings
    from app.services import storage
    from app.services.auth import store_totp

    settings = get_settings()
    if not crypto.enabled(settings):
        sys.exit("Set DATA_ENCRYPTION_KEY first (see app/core/crypto.py).")
    files = await asyncio.to_thread(storage.encrypt_existing, settings)
    engine = create_async_engine(settings.migrations_database_url or settings.database_url)
    factory = create_session_factory(engine)
    try:
        secrets = await integrations.encrypt_existing(factory)
        users = 0
        async with factory() as session, session.begin():
            for user in (await session.scalars(select(User))).all():
                raw = (user.totp_secret or "").removeprefix("pending:")
                if raw and not crypto.is_encrypted_text(raw):
                    pending = (user.totp_secret or "").startswith("pending:")
                    user.totp_secret = store_totp(settings, raw, pending=pending)
                    users += 1
    finally:
        await engine.dispose()
    print(f"Encrypted {files} files, {secrets} stored secrets, {users} two-step secrets.")


if __name__ == "__main__":
    asyncio.run(_main(sys.argv[1:]))
