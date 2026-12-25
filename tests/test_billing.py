"""Buying a plan online (Razorpay): checkout makes a subscription, a correctly signed payment
creates the client and invites its owner once, webhooks record renewals once and pause the
agent when Razorpay gives up, and nothing is accepted without Razorpay's signature."""

import hashlib
import hmac
import json
from collections.abc import Iterator

import httpx
import pytest
from pydantic import SecretStr
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import Settings, get_settings
from app.db.models import Invoice, Plan, Subscription, Tenant, User
from app.main import app
from app.services import billing
from tests.api_fixtures import settings as base_settings

Factory = async_sessionmaker[AsyncSession]
SECRET = "rzp-secret-123"
HOOK = "hook-secret-456"


def _settings() -> Settings:
    return base_settings().model_copy(update={
        "razorpay_key_id": "rzp_test_abc",
        "razorpay_key_secret": SecretStr(SECRET),
        "razorpay_webhook_secret": SecretStr(HOOK),
        "dashboard_base_url": "https://app.example",
    })  # fmt: skip


class FakeRazorpay:
    def __init__(self) -> None:
        self.plans: list[dict[str, object]] = []
        self.subs: list[dict[str, object]] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        assert (
            request.headers["authorization"] == httpx.BasicAuth("rzp_test_abc", SECRET)._auth_header
        )  # type: ignore[attr-defined]
        body = json.loads(request.content)
        if request.url.path == "/v1/plans":
            self.plans.append(body)
            return httpx.Response(200, json={"id": f"plan_{len(self.plans)}"})
        if request.url.path == "/v1/subscriptions":
            self.subs.append(body)
            return httpx.Response(200, json={"id": f"sub_{len(self.subs)}", "status": "created"})
        return httpx.Response(404)


@pytest.fixture
def rzp(web: httpx.AsyncClient) -> Iterator[FakeRazorpay]:
    fake = FakeRazorpay()
    billing.transport = httpx.MockTransport(fake)
    app.dependency_overrides[get_settings] = _settings
    yield fake
    billing.transport = None


def _sig(secret: str, msg: str | bytes) -> str:
    return hmac.new(
        secret.encode(), msg if isinstance(msg, bytes) else msg.encode(), hashlib.sha256
    ).hexdigest()


BUY = {"plan_key": "growth", "business_name": "Glow Salon", "email": "Owner@Glow.example",
       "phone": "+91 98765 43210", "industry": "salon"}  # fmt: skip


async def test_off_without_keys(web: httpx.AsyncClient) -> None:
    r = await web.post("/api/v1/public/checkout", json=BUY)
    assert r.status_code == 503 and r.json()["error"]["code"] == "payments_off"


async def test_buy_a_plan_creates_the_client_once(
    web: httpx.AsyncClient, rzp: FakeRazorpay, data: Factory
) -> None:
    r = await web.post("/api/v1/public/checkout", json=BUY)
    assert r.status_code == 200, r.text
    assert r.json() == {"key_id": "rzp_test_abc", "subscription_id": "sub_1"}
    assert rzp.plans[0]["item"]["amount"] == 14_999_00  # type: ignore[index]
    assert rzp.subs[0]["plan_id"] == "plan_1" and rzp.subs[0]["total_count"] == 120
    # The Razorpay plan is made once and kept.
    await web.post("/api/v1/public/checkout", json={**BUY, "email": "b@glow.example"})
    assert len(rzp.plans) == 1
    async with data() as s:
        assert (await s.get(Plan, "growth")).razorpay_plan_id == "plan_1"  # type: ignore[union-attr]

    pay = {"razorpay_payment_id": "pay_1", "razorpay_subscription_id": "sub_1"}
    forged = await web.post(
        "/api/v1/public/checkout/verify", json={**pay, "razorpay_signature": "x" * 64}
    )
    assert forged.status_code == 400
    good = {**pay, "razorpay_signature": _sig(SECRET, "pay_1|sub_1")}
    r = await web.post("/api/v1/public/checkout/verify", json=good)
    assert r.status_code == 200 and r.json()["invite_url"].startswith(
        "https://app.example/invite?token="
    )
    again = await web.post("/api/v1/public/checkout/verify", json=good)  # a refresh, a retry
    assert again.status_code == 200 and again.json()["invite_url"] is None
    async with data() as s:
        tenants = (await s.scalars(select(Tenant).where(Tenant.name == "Glow Salon"))).all()
        sub = await s.scalar(
            select(Subscription).where(Subscription.razorpay_subscription_id == "sub_1")
        )
    assert len(tenants) == 1 and tenants[0].plan_key == "growth" and tenants[0].industry == "salon"
    assert sub is not None and sub.tenant_id == tenants[0].id and sub.email == "owner@glow.example"
    # The owner signs in through the invitation: their own client, nobody else's.
    token = r.json()["invite_url"].split("token=")[1]
    web.cookies.clear()
    r = await web.post(
        f"/api/v1/auth/invitations/{token}/accept", json={"password": "Glow-pass-2026"}
    )
    assert r.status_code == 200 and r.json()["tenant"]["name"] == "Glow Salon"
    assert r.json()["home"] == "/app" and r.json()["role"] == "tenant_owner"


async def _hook(
    web: httpx.AsyncClient, event: dict[str, object], secret: str = HOOK
) -> httpx.Response:
    raw = json.dumps(event).encode()
    headers = {"x-razorpay-signature": _sig(secret, raw), "content-type": "application/json"}
    return await web.post("/api/v1/public/razorpay/webhook", content=raw, headers=headers)


def _event(kind: str, status: str, payment: str | None = None) -> dict[str, object]:
    payload: dict[str, object] = {
        "subscription": {"entity": {"id": "sub_1", "status": status, "current_end": 1_800_000_000}}
    }
    if payment:
        payload["payment"] = {
            "entity": {"id": payment, "amount": 14_999_00, "currency": "INR", "status": "captured"}
        }
    return {"event": kind, "payload": payload}


async def test_webhooks_keep_the_client_in_step(
    web: httpx.AsyncClient, rzp: FakeRazorpay, data: Factory
) -> None:
    await web.post("/api/v1/public/checkout", json=BUY)
    assert (
        await _hook(web, _event("subscription.charged", "active", "pay_1"), secret="wrong")
    ).status_code == 400
    # The webhook can arrive before the browser's confirmation: it creates the client too.
    assert (await _hook(web, _event("subscription.charged", "active", "pay_1"))).status_code == 200
    assert (
        await _hook(web, _event("subscription.charged", "active", "pay_1"))
    ).status_code == 200  # resent
    async with data() as s:
        sub = await s.scalar(select(Subscription))
        assert sub is not None and sub.tenant_id and sub.status == "active" and sub.current_end
        invoices = (
            await s.scalars(select(Invoice).where(Invoice.tenant_id == sub.tenant_id))
        ).all()
        owner_invited = await s.scalar(select(User.id).where(User.email == "owner@glow.example"))
    assert [(i.amount, i.status, i.payment_id) for i in invoices] == [(14_999_00, "paid", "pay_1")]
    assert owner_invited is None  # invited, not yet an account (they set the password)

    await _hook(web, _event("subscription.halted", "halted"))
    async with data() as s:
        assert (await s.get(Tenant, sub.tenant_id)).agent_status == "paused"  # type: ignore[union-attr]
    await _hook(web, _event("subscription.charged", "active", "pay_2"))
    async with data() as s:
        assert (await s.get(Tenant, sub.tenant_id)).agent_status == "live"  # type: ignore[union-attr]
        assert (
            len((await s.scalars(select(Invoice).where(Invoice.tenant_id == sub.tenant_id))).all())
            == 2
        )
    # Unknown subscriptions and other events are ignored.
    assert (await _hook(web, {"event": "payment.captured", "payload": {}})).status_code == 200
