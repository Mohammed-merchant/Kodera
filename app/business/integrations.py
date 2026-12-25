"""Google Sheet, Google Calendar and Twilio account settings managed from the dashboards.

A value saved in the dashboard (table integration_settings) wins over .env; a key that was never
saved falls back to .env. Each call reads the current values when it starts, so a change works on
the next call without restarting anything.

    eff = await effective_settings(settings, factory)   # Settings with the dashboard values
    await public_status(settings, factory)              # what the dashboard shows (no secrets)
"""

import time
from datetime import UTC, datetime
from typing import Any

import httpx
from pydantic import SecretStr
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core import crypto
from app.core.config import Settings, get_settings
from app.core.logging import get_logger
from app.db.models import IntegrationSetting

log = get_logger(__name__)
Factory = async_sessionmaker[AsyncSession]

# Dashboard key -> Settings field. "enabled" flags are dashboard-only.
FIELDS = {
    "google_sheet_url": "google_sheet_url",
    "google_sheet_secret": "google_sheet_secret",
    "google_client_id": "google_client_id",
    "google_client_secret": "google_client_secret",
    "google_refresh_token": "google_refresh_token",
    "google_calendar_id": "google_calendar_id",
    # The platform's Twilio account (admin dashboard, app/services/twilio_account.py).
    "twilio_account_sid": "twilio_account_sid",
    "twilio_auth_token": "twilio_auth_token",
}
SECRET_KEYS = {
    "google_sheet_secret",
    "google_client_secret",
    "google_refresh_token",
    "twilio_auth_token",
}
TWILIO_KEYS = ("twilio_account_sid", "twilio_auth_token")
EXTRA_KEYS = {"sheet_enabled", "calendar_enabled", "google_account"}
ALL_KEYS = set(FIELDS) | EXTRA_KEYS
CACHE_SECONDS = 15.0

_cache: tuple[float, dict[str, str]] | None = None
# The last result of each integration ("ok" or an error), shown in the dashboard.
_health: dict[str, dict[str, str]] = {}


def record(name: str, ok: bool, detail: str = "") -> None:
    """Called by the Sheet / Calendar copies after each try."""
    _health[name] = {
        "ok": "true" if ok else "false",
        "detail": detail[:200],
        "at": datetime.now(UTC).isoformat(timespec="seconds"),
    }


async def load(factory: Factory, fresh: bool = False) -> dict[str, str]:
    global _cache
    if not fresh and _cache and time.monotonic() - _cache[0] < CACHE_SECONDS:
        return _cache[1]
    async with factory() as session:
        rows = (await session.execute(select(IntegrationSetting))).scalars().all()
    # Secrets are stored encrypted (app/core/crypto.py); callers get them readable.
    settings = get_settings()
    values = {
        r.key: crypto.decrypt_text(settings, r.value) if r.key in SECRET_KEYS else r.value
        for r in rows
    }
    _cache = (time.monotonic(), values)
    return values


async def save(factory: Factory, changes: dict[str, str | None]) -> None:
    """Upsert the given keys; None deletes a key (it falls back to .env again)."""
    global _cache
    unknown = set(changes) - ALL_KEYS
    if unknown:
        raise ValueError(f"unknown settings: {sorted(unknown)}")
    settings = get_settings()
    async with factory() as session, session.begin():
        for key, value in changes.items():
            row = await session.get(IntegrationSetting, key)
            if value is not None and key in SECRET_KEYS:
                value = crypto.encrypt_text(settings, value)
            if value is None:
                if row is not None:
                    await session.delete(row)
            elif row is None:
                session.add(IntegrationSetting(key=key, value=value))
            else:
                row.value, row.updated_at = value, datetime.now(UTC)
    _cache = None
    log.info("integration_settings_saved", keys=sorted(changes))


async def encrypt_existing(factory: Factory) -> int:
    """Encrypt secrets saved before the key was set. Returns how many were encrypted."""
    global _cache
    settings = get_settings()
    if not crypto.enabled(settings):
        return 0
    done = 0
    async with factory() as session, session.begin():
        for row in (await session.execute(select(IntegrationSetting))).scalars().all():
            if row.key in SECRET_KEYS and row.value and not crypto.is_encrypted_text(row.value):
                row.value = crypto.encrypt_text(settings, row.value)
                done += 1
    _cache = None
    return done


def apply(settings: Settings, values: dict[str, str]) -> Settings:
    """Settings with the dashboard values on top. A turned-off integration gets an empty URL /
    token, which is how the rest of the app already knows it is off."""
    update: dict[str, Any] = {}
    for key, field in FIELDS.items():
        if key in values:
            update[field] = SecretStr(values[key]) if key in SECRET_KEYS else values[key]
    if values.get("sheet_enabled") == "false":
        update["google_sheet_url"] = ""
    if values.get("calendar_enabled") == "false":
        update["google_refresh_token"] = SecretStr("")
    return settings.model_copy(update=update) if update else settings


async def effective_settings(settings: Settings, factory: Factory) -> Settings:
    try:
        return apply(settings, await load(factory))
    except Exception:  # the database is down: keep calls working with .env
        log.warning("integration_settings_unavailable")
        return settings


def _hint(secret: str) -> str:
    """Shows that a secret is set without showing it: "••••3f9a"."""
    return f"••••{secret[-4:]}" if len(secret) > 8 else ("set" if secret else "")


def redirect_uri(settings: Settings) -> str:
    return settings.public_base_url.rstrip("/") + "/dashboard/api/google/callback"


async def public_status(settings: Settings, factory: Factory) -> dict[str, Any]:
    """Everything the settings page shows. Secrets only as hints."""
    values = await load(factory, fresh=True)
    eff = apply(settings, values)
    sheet_secret = eff.google_sheet_secret.get_secret_value()
    client_secret = eff.google_client_secret.get_secret_value()
    token = apply(settings, {k: v for k, v in values.items() if k != "calendar_enabled"})
    has_token = bool(token.google_refresh_token.get_secret_value())
    return {
        "sheet": {
            "on": values.get("sheet_enabled", "true") != "false",
            "enabled": values.get("sheet_enabled", "true") != "false"
            and bool(eff.google_sheet_url or values.get("google_sheet_url")),  # fmt: skip
            "url": values.get("google_sheet_url", settings.google_sheet_url),
            "secret_hint": _hint(sheet_secret),
            "from_dashboard": "google_sheet_url" in values,
            "health": _health.get("sheet"),
        },
        "calendar": {
            "on": values.get("calendar_enabled", "true") != "false",
            "enabled": values.get("calendar_enabled", "true") != "false" and has_token,
            "connected": has_token,
            "account": values.get("google_account", ""),
            "calendar_id": eff.google_calendar_id or "primary",
            "client_id": eff.google_client_id,
            "client_secret_hint": _hint(client_secret),
            "can_connect": bool(eff.google_client_id and client_secret),
            "redirect_uri": redirect_uri(settings),
            "health": _health.get("calendar"),
        },
    }


async def test_sheet(eff: Settings) -> tuple[bool, str]:
    """Ask the Apps Script if the URL and secret are right, without writing a booking."""
    url, secret = eff.google_sheet_url, eff.google_sheet_secret.get_secret_value()
    if not url:
        return False, "No Google Sheet URL is set."
    try:
        async with httpx.AsyncClient(timeout=30.0, follow_redirects=True) as client:
            resp = await client.post(url, json={"secret": secret, "action": "ping"})
        body = resp.json() if resp.status_code == 200 else {}
    except (httpx.HTTPError, ValueError) as exc:
        return False, f"The sheet did not answer ({type(exc).__name__})."
    error = str(body.get("error", "")) if isinstance(body, dict) else ""
    if error == "bad secret":
        return False, "The sheet refused the secret. Copy SECRET from the Apps Script again."
    if resp.status_code == 200 and isinstance(body, dict):
        # An older script does not know "ping" and says so: it still proves URL and secret work.
        return True, "Connected to the Google Sheet."
    return False, f"The sheet answered HTTP {resp.status_code}."
