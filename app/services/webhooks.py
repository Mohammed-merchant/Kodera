"""Client webhooks: signed POSTs of call events to a URL the client chose, with retries.

    secret = await create(factory, settings, tenant_id, url, events)   # shown to the client once
    await enqueue(session, tenant_id, "lead.captured", payload)        # inside the call job
    await deliver_due(factory, settings)                               # worker, every minute

Every request carries
    X-Kodera-Event: lead.captured
    X-Kodera-Delivery: 123
    X-Kodera-Signature: t=1700000000,v1=<hex HMAC-SHA256 of "<t>.<body>" with the secret>

The secret is not stored: it is derived from AUTH_SECRET and a random nonce kept in the row, so a
database leak alone does not reveal it. (Changing AUTH_SECRET changes every webhook secret.)
URLs must be https and may not point at private, loopback or link-local addresses (checked
again at every delivery, against DNS tricks); http and local addresses are allowed in local
development only.
"""

import asyncio
import hashlib
import hmac
import ipaddress
import json
import secrets
import socket
import time
from datetime import UTC, datetime, timedelta
from typing import Any
from urllib.parse import urlparse

import httpx
import structlog
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import Settings
from app.core.tokens import signing_key
from app.db.models import Webhook, WebhookDelivery
from app.db.rls import rls_tenant

log = structlog.get_logger(__name__)
Factory = async_sessionmaker[AsyncSession]

EVENTS = (
    "call.completed",
    "call.missed",
    "appointment.booked",
    "lead.captured",
    "message.taken",
)
RETRY_AFTER = (60, 300, 1800, 7200, 21600)  # seconds after attempt 1, 2, ... then give up
TIMEOUT_SECONDS = 10.0
MAX_WEBHOOKS = 5
BATCH = 50


class WebhookError(ValueError):
    pass


def _local(settings: Settings) -> bool:
    return settings.app_env in ("local", "test")


def check_url(settings: Settings, url: str) -> str:
    """The URL, cleaned; raises WebhookError when it is not allowed."""
    url = url.strip()
    parsed = urlparse(url)
    if parsed.scheme not in ("https", "http") or not parsed.hostname:
        raise WebhookError("Use a full URL that starts with https://")
    if parsed.scheme == "http" and not _local(settings):
        raise WebhookError("Webhook URLs must use https://")
    if parsed.username or parsed.password:
        raise WebhookError("Do not put a user name or password in the URL.")
    host = parsed.hostname.lower()
    if not _local(settings) and (host == "localhost" or host.endswith(".local") or _private(host)):
        raise WebhookError("Webhook URLs must point at a public address.")
    return url


def _private(host: str) -> bool:
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        return False
    return not ip.is_global


async def _resolves_public(host: str) -> bool:
    try:
        infos = await asyncio.to_thread(socket.getaddrinfo, host, None)
    except OSError:
        return False
    return bool(infos) and all(ipaddress.ip_address(i[4][0]).is_global for i in infos)


def secret_for(settings: Settings, nonce: str) -> str:
    raw = hmac.new(signing_key(settings).encode(), f"webhook|{nonce}".encode(), hashlib.sha256)
    return "whsec_" + raw.hexdigest()[:40]


def _nonce(hook: Webhook) -> str:
    return hook.secret_encrypted.removeprefix("derived:v1:")


def sign(secret: str, body: bytes, at: int) -> str:
    mac = hmac.new(secret.encode(), f"{at}.".encode() + body, hashlib.sha256).hexdigest()
    return f"t={at},v1={mac}"


async def create(
    factory: Factory, settings: Settings, tenant_id: int, url: str, events: list[str]
) -> tuple[Webhook, str]:
    url = check_url(settings, url)
    chosen = [e for e in dict.fromkeys(events) if e in EVENTS]
    if not chosen:
        raise WebhookError("Choose at least one event.")
    async with factory() as session, session.begin():
        count = len(
            (await session.scalars(select(Webhook.id).where(Webhook.tenant_id == tenant_id))).all()
        )
        if count >= MAX_WEBHOOKS:
            raise WebhookError(f"At most {MAX_WEBHOOKS} webhooks. Remove one first.")
        nonce = secrets.token_urlsafe(18)
        hook = Webhook(
            tenant_id=tenant_id, url=url, events=chosen, secret_encrypted=f"derived:v1:{nonce}"
        )
        session.add(hook)
    return hook, secret_for(settings, nonce)


async def enqueue(
    session: AsyncSession, tenant_id: int, event: str, payload: dict[str, Any]
) -> int:
    """Add a pending delivery for each active webhook of the tenant that wants this event."""
    hooks = (
        await session.scalars(
            select(Webhook).where(Webhook.tenant_id == tenant_id, Webhook.active.is_(True))
        )
    ).all()
    n = 0
    for hook in hooks:
        if event in (hook.events or []):
            session.add(
                WebhookDelivery(
                    tenant_id=tenant_id,
                    webhook_id=hook.id,
                    event=event,
                    payload=payload,
                    next_retry_at=datetime.now(UTC),
                )
            )
            n += 1
    return n


def body_of(delivery: WebhookDelivery) -> bytes:
    envelope = {
        "id": delivery.id,
        "event": delivery.event,
        "created_at": delivery.created_at.isoformat() if delivery.created_at else None,
        "data": delivery.payload,
    }
    return json.dumps(envelope, separators=(",", ":"), default=str).encode()


async def attempt(
    settings: Settings, hook: Webhook, delivery: WebhookDelivery, client: httpx.AsyncClient
) -> int | None:
    """POST once. Returns the HTTP status, or None when the request did not complete."""
    host = urlparse(hook.url).hostname or ""
    if not _local(settings) and not await _resolves_public(host):
        log.warning("webhook_blocked_address", webhook_id=hook.id)
        return None
    body = body_of(delivery)
    headers = {
        "Content-Type": "application/json",
        "User-Agent": "Kodera-Webhooks/1",
        "X-Kodera-Event": delivery.event,
        "X-Kodera-Delivery": str(delivery.id),
        "X-Kodera-Signature": sign(secret_for(settings, _nonce(hook)), body, int(time.time())),
    }
    try:
        response = await client.post(hook.url, content=body, headers=headers)
    except httpx.HTTPError as exc:
        log.info("webhook_unreachable", webhook_id=hook.id, error=type(exc).__name__)
        return None
    return response.status_code


def _settle(delivery: WebhookDelivery, status: int | None, now: datetime) -> None:
    delivery.attempts += 1
    delivery.response_code = status
    if status is not None and 200 <= status < 300:
        delivery.status, delivery.next_retry_at = "ok", None
    elif delivery.attempts > len(RETRY_AFTER) or (status is not None and status in (400, 410)):
        delivery.status, delivery.next_retry_at = "failed", None  # 410 Gone: they removed it
    else:
        delivery.status = "pending"
        delivery.next_retry_at = now + timedelta(seconds=RETRY_AFTER[delivery.attempts - 1])


async def deliver_due(
    factory: Factory, settings: Settings, client: httpx.AsyncClient | None = None
) -> int:
    """Send every pending delivery whose time has come. System work (all tenants)."""
    token = rls_tenant.set(None)
    own = client is None
    http = client or httpx.AsyncClient(timeout=TIMEOUT_SECONDS, follow_redirects=False)
    sent = 0
    try:
        now = datetime.now(UTC)
        async with factory() as session:
            due = (
                await session.scalars(
                    select(WebhookDelivery)
                    .where(
                        WebhookDelivery.status == "pending",
                        WebhookDelivery.next_retry_at <= now,
                    )
                    .order_by(WebhookDelivery.id)
                    .limit(BATCH)
                )
            ).all()
            for delivery in due:
                hook = await session.get(Webhook, delivery.webhook_id)
                if hook is None or not hook.active:
                    delivery.status, delivery.next_retry_at = "failed", None
                    continue
                status = await attempt(settings, hook, delivery, http)
                _settle(delivery, status, datetime.now(UTC))
                sent += 1
            await session.commit()
    finally:
        rls_tenant.reset(token)
        if own:
            await http.aclose()
    return sent


async def send_test(
    factory: Factory, settings: Settings, tenant_id: int, webhook_id: int
) -> WebhookDelivery:
    """A sample event delivered right now (not retried), so the client can check their end."""
    async with factory() as session:
        hook = await session.scalar(
            select(Webhook).where(Webhook.id == webhook_id, Webhook.tenant_id == tenant_id)
        )
        if hook is None:
            raise LookupError("webhook")
        delivery = WebhookDelivery(
            tenant_id=tenant_id,
            webhook_id=hook.id,
            event="test",
            payload={"message": "Test event from Kodera. Your endpoint works."},
            status="pending",
        )
        session.add(delivery)
        await session.flush()
        async with httpx.AsyncClient(timeout=TIMEOUT_SECONDS, follow_redirects=False) as http:
            status = await attempt(settings, hook, delivery, http)
        delivery.attempts = 1
        delivery.response_code = status
        delivery.status = "ok" if status is not None and 200 <= status < 300 else "failed"
        await session.commit()
        await session.refresh(delivery)
    return delivery
