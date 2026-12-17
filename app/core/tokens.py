"""Access tokens (JWT, short-lived) and refresh tokens (opaque, rotated).

Access token claims: sub (user id), role, tid (tenant the token acts on, or absent), imp (the
acting platform role while impersonating), typ "access", iat, exp.
Refresh tokens are random strings; only their SHA-256 is stored (table refresh_tokens).
"""

import hashlib
import secrets
import time
from dataclasses import dataclass
from functools import lru_cache
from typing import Any

import jwt

from app.core.config import Settings
from app.core.logging import get_logger

log = get_logger(__name__)
ALGORITHM = "HS256"


class AuthConfigError(RuntimeError):
    pass


@lru_cache
def _random_secret() -> str:
    log.warning("auth_secret_random", hint="set AUTH_SECRET; sessions end at every restart")
    return secrets.token_urlsafe(48)


def signing_key(settings: Settings) -> str:
    key = settings.auth_secret.get_secret_value()
    if len(key) >= 32:
        return key
    if settings.app_env == "production":
        raise AuthConfigError("AUTH_SECRET must be set (32+ characters) in production")
    return _random_secret()


@dataclass(frozen=True)
class AccessClaims:
    user_id: int
    role: str
    tenant_id: int | None
    impersonator_role: str | None


def make_access_token(
    settings: Settings,
    *,
    user_id: int,
    role: str,
    tenant_id: int | None,
    impersonator_role: str | None = None,
    now: float | None = None,
) -> str:
    issued = int(now or time.time())
    claims: dict[str, Any] = {
        "sub": str(user_id),
        "role": role,
        "typ": "access",
        "iat": issued,
        "exp": issued + settings.access_token_minutes * 60,
    }
    if tenant_id is not None:
        claims["tid"] = tenant_id
    if impersonator_role:
        claims["imp"] = impersonator_role
    return jwt.encode(claims, signing_key(settings), algorithm=ALGORITHM)


def read_access_token(settings: Settings, token: str) -> AccessClaims | None:
    try:
        data = jwt.decode(
            token,
            signing_key(settings),
            algorithms=[ALGORITHM],
            options={"require": ["exp", "sub", "typ"]},
        )
    except jwt.PyJWTError:
        return None
    if data.get("typ") != "access" or not str(data.get("sub", "")).isdigit():
        return None
    tid = data.get("tid")
    return AccessClaims(
        user_id=int(data["sub"]),
        role=str(data.get("role", "")),
        tenant_id=int(tid) if isinstance(tid, int) else None,
        impersonator_role=data.get("imp"),
    )


def new_opaque_token() -> str:
    return secrets.token_urlsafe(32)


def token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()
