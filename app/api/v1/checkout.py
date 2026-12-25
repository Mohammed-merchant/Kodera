"""Buying a plan on the website (app/services/billing.py has the whole flow).

    POST /api/v1/public/checkout           start: a Razorpay subscription for Checkout
    POST /api/v1/public/checkout/verify    the payment is confirmed: the client is created
    POST /api/v1/public/razorpay/webhook   Razorpay's events (signed with the webhook secret)

All public (the buyer has no account yet); the first two are limited per IP, the webhook is
accepted only with Razorpay's signature.
"""

import json
import re
from typing import Literal

from fastapi import APIRouter, Request
from pydantic import BaseModel, Field, field_validator

from app.api.v1.auth import Public
from app.api.v1.deps import Factory, RedisDep, SettingsDep
from app.api.v1.errors import ApiError
from app.core import ratelimit
from app.services import audit, billing

router = APIRouter(prefix="/public", tags=["public"])
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
PER_IP_PER_HOUR = 10


class CheckoutIn(BaseModel):
    plan_key: Literal["starter", "growth", "enterprise"]
    business_name: str = Field(min_length=2, max_length=120)
    email: str = Field(max_length=200)
    phone: str = Field("", max_length=32)
    industry: str = Field("other", max_length=40)

    @field_validator("email")
    @classmethod
    def _email(cls, v: str) -> str:
        v = v.strip().lower()
        if not EMAIL_RE.match(v):
            raise ValueError("enter a valid e-mail address")
        return v


class CheckoutOut(BaseModel):
    key_id: str
    subscription_id: str


class VerifyIn(BaseModel):
    razorpay_payment_id: str = Field(max_length=40)
    razorpay_subscription_id: str = Field(max_length=40)
    razorpay_signature: str = Field(max_length=128)


class VerifyOut(BaseModel):
    ok: bool
    # Where the new owner sets their password (also e-mailed). None if they had an account.
    invite_url: str | None


def _err(exc: billing.BillingError) -> ApiError:
    return ApiError(exc.status, exc.code, exc.message)


async def _limit(redis: object, request: Request, what: str) -> None:
    ip = audit.client_ip(request)
    if not await ratelimit.hit(redis, f"{what}:ip:{ip}", PER_IP_PER_HOUR, 3600):
        raise ApiError(429, "rate_limited", "Too many attempts. Try again in an hour.")


@router.post("/checkout", response_model=CheckoutOut)
async def checkout(
    body: CheckoutIn,
    request: Request,
    factory: Factory,
    redis: RedisDep,
    settings: SettingsDep,
    _: Public,
) -> CheckoutOut:
    await _limit(redis, request, "checkout")
    try:
        out = await billing.start_checkout(
            factory, settings, plan_key=body.plan_key, business_name=body.business_name.strip(),
            email=body.email, phone=body.phone.strip(), industry=body.industry,
        )  # fmt: skip
    except billing.BillingError as exc:
        raise _err(exc) from exc
    return CheckoutOut(**out)


@router.post("/checkout/verify", response_model=VerifyOut)
async def verify(
    body: VerifyIn,
    request: Request,
    factory: Factory,
    redis: RedisDep,
    settings: SettingsDep,
    _: Public,
) -> VerifyOut:
    await _limit(redis, request, "checkout-verify")
    try:
        done = await billing.verify_checkout(
            factory, settings, body.razorpay_payment_id, body.razorpay_subscription_id,
            body.razorpay_signature,
        )  # fmt: skip
    except billing.BillingError as exc:
        raise _err(exc) from exc
    return VerifyOut(ok=True, invite_url=done.invite_url)


@router.post("/razorpay/webhook", include_in_schema=False)
async def razorpay_webhook(
    request: Request, factory: Factory, settings: SettingsDep, _: Public
) -> dict[str, bool]:
    raw = await request.body()
    if not billing.webhook_signature_ok(
        settings, raw, request.headers.get("x-razorpay-signature", "")
    ):
        raise ApiError(400, "bad_signature", "Invalid signature.")
    try:
        event = json.loads(raw)
    except ValueError as exc:
        raise ApiError(400, "bad_body", "Not JSON.") from exc
    await billing.handle_webhook(factory, settings, event)
    return {"ok": True}
