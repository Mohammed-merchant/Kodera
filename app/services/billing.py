"""Online payments with Razorpay subscriptions: a business buys a plan on the website, and the
first payment creates its client account and its owner's sign-in.

    1. POST /api/v1/public/checkout        -> start_checkout(): a Razorpay subscription
    2. Razorpay Checkout in the browser    (UPI, card, netbanking; the customer pays)
    3. POST /api/v1/public/checkout/verify -> verify_checkout(): the signature proves the
       payment; provision() creates the client, its plan and an owner invitation
    4. POST /api/v1/public/razorpay/webhook -> handle_webhook(): every later event (renewal
       charged, payment failed, halted, cancelled) keeps the client in step

Steps 3 and 4 can arrive in either order and more than once: provision() and the invoice for
a payment happen once. Monthly renewals are charged by Razorpay. When Razorpay gives up on
a renewal (halted, after its own retries) or the subscription is cancelled, the client's agent
is paused (it only takes messages); the next successful charge puts it back on air.
"""

import asyncio
import hashlib
import hmac
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.business import tenants as call_routing
from app.core.config import Settings
from app.core.logging import get_logger
from app.db.models import Invoice, Plan, Subscription, Tenant, User
from app.db.rls import rls_tenant
from app.services import audit, mail
from app.services import auth as auth_service
from app.services import tenants as tenant_service

log = get_logger(__name__)
Factory = async_sessionmaker[AsyncSession]
API = "https://api.razorpay.com/v1"
TIMEOUT = httpx.Timeout(20.0)
transport: httpx.AsyncBaseTransport | None = None  # tests put a fake Razorpay here
PAID_PLANS = ("starter", "growth", "enterprise")
MONTHS = 120  # a subscription renews monthly for up to 10 years (Razorpay needs a count)
# The website's industry values -> the platform's (app/services/tenants.INDUSTRIES).
INDUSTRY = {"auto": "automotive"}
_provision_lock = asyncio.Lock()


class BillingError(Exception):
    def __init__(self, status: int, code: str, message: str) -> None:
        super().__init__(message)
        self.status, self.code, self.message = status, code, message


@dataclass(frozen=True)
class Provisioned:
    tenant_id: int
    invite_url: str | None  # None when the e-mail already had an account


def enabled(settings: Settings) -> bool:
    return bool(settings.razorpay_key_id and settings.razorpay_key_secret.get_secret_value())


async def _api(settings: Settings, method: str, path: str, body: dict[str, Any]) -> dict[str, Any]:
    if not enabled(settings):
        raise BillingError(503, "payments_off", "Online payments are not set up yet.")
    auth = (settings.razorpay_key_id, settings.razorpay_key_secret.get_secret_value())
    try:
        async with httpx.AsyncClient(timeout=TIMEOUT, auth=auth, transport=transport) as client:
            r = await client.request(method, f"{API}{path}", json=body)
    except httpx.HTTPError as exc:
        raise BillingError(
            502, "razorpay_unreachable", "Payments are not reachable. Try again."
        ) from exc
    if r.status_code >= 400:
        log.warning("razorpay_error", status=r.status_code, path=path)
        raise BillingError(502, "razorpay_error", "The payment could not be started. Try again.")
    return dict(r.json())


async def _plan_id(factory: Factory, settings: Settings, key: str) -> str:
    """The Razorpay plan of one of our plans, created the first time it is bought."""
    async with factory() as session:
        plan = await session.get(Plan, key)
    if plan is None or not plan.active or key not in PAID_PLANS or plan.price_month <= 0:
        raise BillingError(422, "unknown_plan", "Choose a plan.")
    if plan.razorpay_plan_id:
        return plan.razorpay_plan_id
    made = await _api(settings, "POST", "/plans", {
        "period": "monthly",
        "interval": 1,
        "item": {"name": f"{plan.name} plan", "amount": plan.price_month, "currency": plan.currency,
                 "description": f"{plan.included_minutes} minutes a month"},
    })  # fmt: skip
    async with factory() as session, session.begin():
        row = await session.get(Plan, key)
        assert row is not None
        row.razorpay_plan_id = str(made["id"])
    return str(made["id"])


async def start_checkout(
    factory: Factory, settings: Settings, *, plan_key: str, business_name: str, email: str,
    phone: str, industry: str,
) -> dict[str, str]:  # fmt: skip
    """A Razorpay subscription for this business. Returns what Checkout needs to open."""
    plan_id = await _plan_id(factory, settings, plan_key)
    sub = await _api(settings, "POST", "/subscriptions", {
        "plan_id": plan_id,
        "total_count": MONTHS,
        "quantity": 1,
        "customer_notify": 1,
        "notes": {"business": business_name[:250], "email": email, "plan": plan_key},
    })  # fmt: skip
    async with factory() as session, session.begin():
        session.add(
            Subscription(
                razorpay_subscription_id=str(sub["id"]),
                plan_key=plan_key,
                status=str(sub.get("status") or "created"),
                business_name=business_name,
                email=email,
                phone=phone,
                industry=INDUSTRY.get(industry, industry)
                if INDUSTRY.get(industry, industry) in tenant_service.INDUSTRIES
                else "other",
            )
        )
    return {"key_id": settings.razorpay_key_id, "subscription_id": str(sub["id"])}


def _sign(secret: str, message: bytes) -> str:
    return hmac.new(secret.encode(), message, hashlib.sha256).hexdigest()


def checkout_signature_ok(
    settings: Settings, payment_id: str, subscription_id: str, sig: str
) -> bool:
    """Razorpay Checkout's proof: HMAC-SHA256(payment_id|subscription_id, key secret)."""
    secret = settings.razorpay_key_secret.get_secret_value()
    expected = _sign(secret, f"{payment_id}|{subscription_id}".encode())
    return bool(secret) and hmac.compare_digest(expected, sig or "")


def webhook_signature_ok(settings: Settings, body: bytes, sig: str) -> bool:
    secret = settings.razorpay_webhook_secret.get_secret_value()
    return bool(secret) and hmac.compare_digest(_sign(secret, body), sig or "")


async def provision(factory: Factory, settings: Settings, subscription_id: str) -> Provisioned:
    """Create the client, on its plan, and invite its owner. Once per subscription."""
    async with _provision_lock:
        token = rls_tenant.set(None)
        try:
            async with factory() as session:
                sub = await session.scalar(
                    select(Subscription).where(
                        Subscription.razorpay_subscription_id == subscription_id
                    )
                )
            if sub is None:
                raise BillingError(404, "unknown_subscription", "Unknown subscription.")
            if sub.tenant_id is not None:
                return Provisioned(sub.tenant_id, None)
            tenant = await tenant_service.create(
                factory,
                {"name": sub.business_name, "industry": sub.industry, "plan_key": sub.plan_key,
                 "contact_email": sub.email},
                created_by=None,
            )  # fmt: skip
            async with factory() as session, session.begin():
                row = await session.get(Subscription, sub.id)
                assert row is not None
                row.tenant_id = tenant.id
                taken = await session.scalar(select(User.id).where(User.email == sub.email))
            invite_url = None
            if taken is None:
                secret, _ = await auth_service.create_one_time(
                    factory, kind="invite", email=sub.email, tenant_id=tenant.id,
                    role="tenant_owner", created_by=None,
                    minutes=auth_service.INVITE_DAYS * 24 * 60,
                )  # fmt: skip
                invite_url = f"{settings.dashboard_base_url.rstrip('/')}/invite?token={secret}"
                await mail.send(
                    sub.email,
                    f"Welcome! Set your password for {tenant.name}",
                    f"Your plan is active. Set your password to open your dashboard:\n{invite_url}",
                    settings,
                )
            await audit.record(
                factory, user_id=None, email=sub.email, action="billing.client_created",
                tenant_id=tenant.id, target=subscription_id, data={"plan": sub.plan_key},
            )  # fmt: skip
            call_routing.forget()
            log.info("billing_client_created", tenant_id=tenant.id, plan=sub.plan_key)
            return Provisioned(tenant.id, invite_url)
        finally:
            rls_tenant.reset(token)


async def verify_checkout(
    factory: Factory, settings: Settings, payment_id: str, subscription_id: str, signature: str
) -> Provisioned:
    if not checkout_signature_ok(settings, payment_id, subscription_id, signature):
        raise BillingError(400, "bad_signature", "The payment could not be confirmed.")
    return await provision(factory, settings, subscription_id)


async def _record_payment(factory: Factory, tenant_id: int, payment: dict[str, Any]) -> None:
    pid = str(payment.get("id") or "")
    if not pid:
        return
    async with factory() as session, session.begin():
        if await session.scalar(select(Invoice.id).where(Invoice.payment_id == pid)):
            return
        session.add(
            Invoice(
                tenant_id=tenant_id,
                period=datetime.now(UTC).strftime("%Y-%m"),
                amount=int(payment.get("amount") or 0),
                currency=str(payment.get("currency") or "INR"),
                status="paid",
                payment_id=pid,
            )
        )


async def handle_webhook(factory: Factory, settings: Settings, event: dict[str, Any]) -> None:
    """Keep the client in step with Razorpay. Unknown events are ignored."""
    kind = str(event.get("event") or "")
    payload = event.get("payload") or {}
    entity = (payload.get("subscription") or {}).get("entity") or {}
    sub_id = str(entity.get("id") or "")
    if not kind.startswith("subscription.") or not sub_id:
        return
    token = rls_tenant.set(None)
    try:
        async with factory() as session:
            sub = await session.scalar(
                select(Subscription).where(Subscription.razorpay_subscription_id == sub_id)
            )
        if sub is None:
            log.warning("razorpay_webhook_unknown_subscription", razorpay_event=kind)
            return
        status = str(entity.get("status") or sub.status)
        end = entity.get("current_end")
        if kind in ("subscription.activated", "subscription.charged") and sub.tenant_id is None:
            await provision(factory, settings, sub_id)
        async with factory() as session, session.begin():
            row = await session.get(Subscription, sub.id)
            assert row is not None
            row.status = status
            if isinstance(end, int):
                row.current_end = datetime.fromtimestamp(end, UTC)
            tenant = await session.get(Tenant, row.tenant_id) if row.tenant_id else None
            if tenant is not None:
                if kind == "subscription.charged":
                    tenant.agent_status = "live"  # paid: on air (again)
                elif status in ("halted", "cancelled"):
                    tenant.agent_status = "paused"  # unpaid: messages only
            tenant_id = row.tenant_id
        call_routing.forget()  # calls see the new agent status at once
        payment = (payload.get("payment") or {}).get("entity") or {}
        if kind == "subscription.charged" and tenant_id and payment.get("status") == "captured":
            await _record_payment(factory, tenant_id, payment)
        log.info("razorpay_webhook", razorpay_event=kind, status=status)
    finally:
        rls_tenant.reset(token)
