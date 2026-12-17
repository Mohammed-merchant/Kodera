"""Small admin commands.

uv run python -m app.cli create-owner you@company.com "Your Name"
    Creates a super admin (owner) for /console. Asks for the password (not echoed).
uv run python -m app.cli reset-password someone@company.com
    Sets a new password for any account and signs it out everywhere.
"""

import asyncio
import getpass
import sys

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.core.auth import end_all_sessions, hash_password, password_problem
from app.db.models import User
from app.db.session import create_session_factory


async def create_platform_user(
    factory: async_sessionmaker[AsyncSession],
    email: str,
    password: str,
    *,
    name: str = "",
    role: str = "owner",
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

    if len(argv) < 2 or argv[0] not in ("create-owner", "reset-password"):
        sys.exit(__doc__)
    engine = create_async_engine(get_settings().database_url)
    factory = create_session_factory(engine)
    try:
        if argv[0] == "create-owner":
            name = argv[2] if len(argv) > 2 else ""
            await create_platform_user(factory, argv[1], _ask_password(), name=name)
            print(f"Owner {argv[1]} created. Sign in at /login.")
        else:
            async with factory() as session, session.begin():
                user = await session.scalar(select(User).where(User.email == argv[1].lower()))
                if user is None:
                    sys.exit("No such account.")
                user.password_hash = hash_password(_ask_password())
                user_id = user.id
            await end_all_sessions(factory, user_id)
            print("Password changed; the account was signed out everywhere.")
    finally:
        await engine.dispose()


if __name__ == "__main__":
    asyncio.run(_main(sys.argv[1:]))
