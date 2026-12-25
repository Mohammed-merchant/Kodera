"""Two-step sign-in codes (TOTP, RFC 6238): the 6-digit codes of Google Authenticator,
Microsoft Authenticator, Authy and the like. Standard settings: SHA-1, 6 digits, 30 seconds.

    secret = new_secret()                    # stored on the user (users.totp_secret)
    uri(secret, "me@clinic.in")              # otpauth:// link, shown as a QR code
    verify(secret, "123456")                 # the time step it matched, or None

A code is accepted one step early or late (phone clocks drift). The caller keeps the last step
used so the same code cannot be used twice.
"""

import base64
import hashlib
import hmac
import secrets
import struct
import time
from urllib.parse import quote, urlencode

STEP_SECONDS = 30
DIGITS = 6
ISSUER = "Kodera"
PENDING = "pending:"  # users.totp_secret while set-up waits for the first code


def new_secret() -> str:
    return base64.b32encode(secrets.token_bytes(20)).decode().rstrip("=")


def _code(secret: str, step: int) -> str:
    key = base64.b32decode(secret + "=" * (-len(secret) % 8), casefold=True)
    digest = hmac.new(key, struct.pack(">Q", step), hashlib.sha1).digest()
    offset = digest[-1] & 0x0F
    value = struct.unpack(">I", digest[offset : offset + 4])[0] & 0x7FFFFFFF
    return str(value % 10**DIGITS).zfill(DIGITS)


def code_at(secret: str, when: float | None = None) -> str:
    return _code(secret, int((time.time() if when is None else when) // STEP_SECONDS))


def verify(secret: str, code: str, when: float | None = None, after_step: int = -1) -> int | None:
    """The matching time step, or None. Steps up to `after_step` (already used) never match."""
    code = "".join(c for c in (code or "") if c.isdigit())
    if len(code) != DIGITS or not secret:
        return None
    now = int((time.time() if when is None else when) // STEP_SECONDS)
    for step in (now - 1, now, now + 1):
        if step > after_step and hmac.compare_digest(_code(secret, step), code):
            return step
    return None


def uri(secret: str, account: str) -> str:
    label = quote(f"{ISSUER}:{account}")
    query = urlencode(
        {"secret": secret, "issuer": ISSUER, "digits": DIGITS, "period": STEP_SECONDS}
    )
    return f"otpauth://totp/{label}?{query}"
