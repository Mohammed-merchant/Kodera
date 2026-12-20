"""/api/v1/tenant/integrations (Phase 7): e-mail notifications and webhooks of one client.

SMS, WhatsApp, calendar and CRM connections are listed as coming soon; nothing here pretends
they work.
"""

import re
from typing import Annotated, Any

from fastapi import APIRouter
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select

from app.api.v1.deps import Factory, Principal, Scope, SettingsDep, require
from app.api.v1.errors import ApiError, not_found
from app.db.models import NotificationSetting, Webhook, WebhookDelivery
from app.services import after_call, audit, webhooks

router = APIRouter(prefix="/tenant", tags=["tenant"])
CanRead = Annotated[Principal, require("integrations:read")]
CanWrite = Annotated[Principal, require("integrations:write")]
EMAIL = re.compile(r"^[^@\s,]{1,64}@[^@\s,]{1,190}\.[A-Za-z]{2,}$")
COMING_SOON = [
    {"key": "sms", "name": "SMS", "description": "A text to the caller after booking."},
    {"key": "whatsapp", "name": "WhatsApp", "description": "Confirmations and reminders."},
    {"key": "calendar", "name": "Google Calendar", "description": "Bookings in your calendar."},
    {"key": "crm", "name": "CRM", "description": "Leads straight into your CRM."},
]


def _hook(h: Webhook) -> dict[str, Any]:
    return {
        "id": h.id,
        "url": h.url,
        "events": h.events,
        "active": h.active,
        "created_at": h.created_at,
    }


def _delivery(d: WebhookDelivery) -> dict[str, Any]:
    return {
        "id": d.id,
        "event": d.event,
        "status": d.status,
        "attempts": d.attempts,
        "response_code": d.response_code,
        "next_retry_at": d.next_retry_at,
        "created_at": d.created_at,
    }


@router.get("/integrations")
async def integrations(
    scope: Scope, factory: Factory, settings: SettingsDep, who: CanRead
) -> dict[str, Any]:
    async with factory() as session:
        email = await session.scalar(
            select(NotificationSetting).where(
                NotificationSetting.tenant_id == scope.tenant_id,
                NotificationSetting.channel == "email",
            )
        )
        hooks = (
            await session.scalars(
                select(Webhook).where(Webhook.tenant_id == scope.tenant_id).order_by(Webhook.id)
            )
        ).all()
    return {
        "email": {
            "enabled": bool(email and email.enabled),
            "targets": [t for t in (email.target.split(",") if email else []) if t],
            "events": list(email.events) if email else list(after_call.NOTIFY_EVENTS),
        },
        "email_events": [
            {"key": e, "label": after_call.EVENT_TITLE[e]} for e in after_call.NOTIFY_EVENTS
        ],
        "email_ready": bool(settings.smtp_host),
        "webhook_events": [{"key": e, "label": after_call.EVENT_TITLE[e]} for e in webhooks.EVENTS],
        "webhooks": [_hook(h) for h in hooks],
        "coming_soon": COMING_SOON,
    }


class EmailIn(BaseModel):
    enabled: bool
    targets: list[str] = Field(default_factory=list, max_length=5)
    events: list[str] = Field(default_factory=list, max_length=10)

    @field_validator("targets")
    @classmethod
    def _emails(cls, v: list[str]) -> list[str]:
        clean = [t.strip().lower() for t in v if t.strip()]
        for t in clean:
            if not EMAIL.match(t):
                raise ValueError(f"'{t}' is not an e-mail address")
        return list(dict.fromkeys(clean))


@router.put("/integrations/email")
async def save_email(
    body: EmailIn, scope: Scope, factory: Factory, who: CanWrite
) -> dict[str, Any]:
    events = [e for e in body.events if e in after_call.NOTIFY_EVENTS]
    if body.enabled and not body.targets:
        raise ApiError(
            422,
            "validation_error",
            "Add at least one e-mail address.",
            {"fields": [{"field": "targets", "message": "Add at least one e-mail address."}]},
        )
    async with factory() as session:
        row = await session.scalar(
            select(NotificationSetting).where(
                NotificationSetting.tenant_id == scope.tenant_id,
                NotificationSetting.channel == "email",
            )
        )
        if row is None:
            row = NotificationSetting(tenant_id=scope.tenant_id, channel="email")
            session.add(row)
        row.enabled, row.target, row.events = body.enabled, ",".join(body.targets), events
        await session.commit()
    await audit.by(factory, who, "notifications.email_saved", data={"enabled": body.enabled})
    return {"enabled": body.enabled, "targets": body.targets, "events": events}


class WebhookIn(BaseModel):
    url: str = Field(min_length=8, max_length=500)
    events: list[str] = Field(min_length=1, max_length=10)


@router.post("/webhooks", status_code=201)
async def add_webhook(
    body: WebhookIn, scope: Scope, factory: Factory, settings: SettingsDep, who: CanWrite
) -> dict[str, Any]:
    try:
        hook, secret = await webhooks.create(
            factory, settings, scope.tenant_id, body.url, body.events
        )
    except webhooks.WebhookError as exc:
        raise ApiError(
            422, "invalid_webhook", str(exc), {"fields": [{"field": "url", "message": str(exc)}]}
        ) from exc
    await audit.by(factory, who, "webhook.added", target=hook.url[:120])
    # The secret is shown once: it is not stored and cannot be read back.
    return {**_hook(hook), "secret": secret}


class WebhookPatch(BaseModel):
    active: bool | None = None
    events: list[str] | None = Field(None, min_length=1, max_length=10)


async def _own(factory: Factory, scope: Scope, webhook_id: int) -> None:
    async with factory() as session:
        found = await session.scalar(
            select(Webhook.id).where(Webhook.id == webhook_id, Webhook.tenant_id == scope.tenant_id)
        )
    if not found:
        raise not_found("Webhook")


@router.patch("/webhooks/{webhook_id}")
async def update_webhook(
    webhook_id: int, body: WebhookPatch, scope: Scope, factory: Factory, who: CanWrite
) -> dict[str, Any]:
    await _own(factory, scope, webhook_id)
    async with factory() as session:
        hook = await session.get(Webhook, webhook_id)
        assert hook is not None
        if body.active is not None:
            hook.active = body.active
        if body.events is not None:
            events = [e for e in dict.fromkeys(body.events) if e in webhooks.EVENTS]
            if not events:
                raise ApiError(422, "invalid_webhook", "Choose at least one event.")
            hook.events = events
        await session.commit()
        await session.refresh(hook)
    await audit.by(factory, who, "webhook.updated", target=hook.url[:120])
    return _hook(hook)


@router.delete("/webhooks/{webhook_id}", status_code=204)
async def delete_webhook(webhook_id: int, scope: Scope, factory: Factory, who: CanWrite) -> None:
    await _own(factory, scope, webhook_id)
    async with factory() as session:
        hook = await session.get(Webhook, webhook_id)
        assert hook is not None
        url = hook.url
        await session.delete(hook)
        await session.commit()
    await audit.by(factory, who, "webhook.deleted", target=url[:120])


@router.post("/webhooks/{webhook_id}/test")
async def test_webhook(
    webhook_id: int, scope: Scope, factory: Factory, settings: SettingsDep, who: CanWrite
) -> dict[str, Any]:
    await _own(factory, scope, webhook_id)
    delivery = await webhooks.send_test(factory, settings, scope.tenant_id, webhook_id)
    return _delivery(delivery)


@router.get("/webhooks/{webhook_id}/deliveries")
async def deliveries(
    webhook_id: int, scope: Scope, factory: Factory, who: CanRead
) -> list[dict[str, Any]]:
    await _own(factory, scope, webhook_id)
    async with factory() as session:
        rows = (
            await session.scalars(
                select(WebhookDelivery)
                .where(
                    WebhookDelivery.webhook_id == webhook_id,
                    WebhookDelivery.tenant_id == scope.tenant_id,
                )
                .order_by(WebhookDelivery.id.desc())
                .limit(20)
            )
        ).all()
    return [_delivery(d) for d in rows]
