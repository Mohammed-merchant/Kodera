"""Phase 7: what happens after a call is saved (summary, costs, usage, warnings, e-mails,
webhooks) and the client's Integrations API."""

import hashlib
import hmac
import json
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
import pytest
from pydantic import SecretStr
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.business.call_flush import flush_call
from app.core.config import Settings, get_settings
from app.db.models import (
    AuditLog,
    Call,
    CallEvent,
    NotificationSetting,
    Plan,
    Tenant,
    TranscriptTurn,
    UsageDaily,
    User,
    Webhook,
    WebhookDelivery,
)
from app.main import app
from app.pipeline.call_recorder import CallRecorder
from app.services import after_call, mail, webhooks
from tests.api_fixtures import login, send
from tests.fakes import RecorderRedis

Factory = async_sessionmaker[AsyncSession]


def _settings(**kw: Any) -> Settings:
    return Settings(_env_file=None, auth_secret=SecretStr("s" * 48), **kw)


LOCAL = _settings(app_env="local")
PROD = _settings(app_env="production")
SUMMARY = {
    "summary": "Ravi asked about a 2 BHK in Powai and left his budget.",
    "sentiment_label": "positive",
    "sentiment": 0.6,
    "tags": ["2bhk"],
    "extracted": {"caller_name": "Ravi"},
}


async def _tenant_with_call(
    factory: Factory, outcome: str = "lead", minutes: int = 3, started: datetime | None = None
) -> int:
    started = started or datetime.now(UTC) - timedelta(minutes=10)
    async with factory() as s, s.begin():
        s.add(Plan(key="starter", name="Starter", included_minutes=10, max_concurrent_calls=2))
        s.add(Tenant(id=7, slug="sky", name="Skyline Realty", industry="real_estate",
                     contact_email="accounts@sky.example"))  # fmt: skip
        s.add(User(email="owner@sky.example", role="tenant_owner", scope="tenant", tenant_id=7,
                   password_hash="x"))  # fmt: skip
        call = Call(tenant_id=7, provider_call_id="CA_AFTER_1", from_number="+919811112222",
                    started_at=started, duration_seconds=minutes * 60, outcome=outcome)  # fmt: skip
        s.add(call)
        await s.flush()
        s.add(TranscriptTurn(tenant_id=7, call_id=call.id, role="caller", text="2 BHK in Powai?"))
        s.add(CallEvent(tenant_id=7, call_id=call.id, type="call.summary", data={}))
        return call.id


async def _turn_on_everything(factory: Factory) -> None:
    async with factory() as s, s.begin():
        s.add(NotificationSetting(tenant_id=7, channel="email", enabled=True,
                                  target="desk@sky.example", events=["lead.captured"]))  # fmt: skip
        s.add(Webhook(tenant_id=7, url="https://hooks.example/k", events=["lead.captured"],
                      secret_encrypted="derived:v1:abc"))  # fmt: skip


# ---------- summary ----------


def test_the_summary_json_is_checked() -> None:
    good = after_call.parse_summary(
        'Sure: {"summary": "Asked for prices.", "sentiment": "angry", "score": 7, '
        '"caller_name": "Asha", "intent": "price", "tags": ["Price", "x", "y", "z"]}'
    )
    assert good is not None
    assert good["sentiment_label"] == "neutral" and good["sentiment"] == 1.0
    assert good["tags"] == ["price", "x", "y"] and good["extracted"]["caller_name"] == "Asha"
    assert after_call.parse_summary("no json here") is None
    assert after_call.parse_summary('{"summary": ""}') is None


# ---------- the after-call job ----------


async def test_a_lead_call_is_summarised_costed_counted_and_sent(
    session_factory: Factory, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def fake_summary(_s: Settings, turns: list[TranscriptTurn]) -> dict[str, Any]:
        assert turns and turns[0].text == "2 BHK in Powai?"
        return SUMMARY

    monkeypatch.setattr(after_call, "summarise", fake_summary)
    mail._outbox.clear()
    call_id = await _tenant_with_call(session_factory, minutes=9)
    await _turn_on_everything(session_factory)

    assert await after_call.process_call(session_factory, LOCAL, call_id) == "done"
    async with session_factory() as s:
        call = await s.get(Call, call_id)
        assert call is not None and call.summary == SUMMARY["summary"]
        assert call.sentiment_label == "positive" and call.extracted["caller_name"] == "Ravi"
        assert (call.cost_telephony, call.cost_llm) == (9 * 60, 9 * 14)
        daily = (await s.scalars(select(UsageDaily))).one()
        assert (daily.calls, daily.seconds, daily.cost_telephony) == (1, 540, 540)
        assert daily.cost_ai == 9 * (8 + 14 + 10)
        deliveries = (await s.scalars(select(WebhookDelivery))).all()
        assert [d.event for d in deliveries] == ["lead.captured"]
        assert deliveries[0].payload["summary"] == SUMMARY["summary"]
        warned = (await s.scalars(select(AuditLog).where(AuditLog.tenant_id == 7))).all()
        assert [a.action for a in warned] == ["usage.soft_warning"]  # 9 of 10 minutes = 90%
    subjects = [(m["to"], m["subject"]) for m in mail.outbox()]
    assert ("desk@sky.example", "New lead: +919811112222") in subjects
    assert any(to == "owner@sky.example" and "90%" in sub for to, sub in subjects)

    # A retried job sends nothing again.
    sent = len(mail.outbox())
    assert await after_call.process_call(session_factory, LOCAL, call_id) == "already"
    assert len(mail.outbox()) == sent
    assert await after_call.unprocessed(session_factory) == []


async def test_model_down_keeps_events_until_the_summary_is_done(
    session_factory: Factory, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def down(_s: Settings, _t: list[TranscriptTurn]) -> dict[str, Any]:
        raise httpx.ConnectError("refused")

    monkeypatch.setattr(after_call, "summarise", down)
    call_id = await _tenant_with_call(session_factory, minutes=1)
    await _turn_on_everything(session_factory)
    assert await after_call.process_call(session_factory, LOCAL, call_id) == "summary_pending"
    assert await after_call.unprocessed(session_factory) == [call_id]
    async with session_factory() as s:
        assert (await s.scalars(select(WebhookDelivery))).all() == []
        call = await s.get(Call, call_id)
        assert call is not None and call.cost_telephony == 60  # costs are kept already

    async def up(_s: Settings, _t: list[TranscriptTurn]) -> dict[str, Any]:
        return SUMMARY

    monkeypatch.setattr(after_call, "summarise", up)
    assert await after_call.process_call(session_factory, LOCAL, call_id) == "done"


async def test_an_old_call_is_finished_without_a_summary(
    session_factory: Factory, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def down(_s: Settings, _t: list[TranscriptTurn]) -> dict[str, Any]:
        raise TimeoutError

    monkeypatch.setattr(after_call, "summarise", down)
    old = datetime.now(UTC) - timedelta(days=2)
    call_id = await _tenant_with_call(session_factory, started=old)
    assert await after_call.process_call(session_factory, LOCAL, call_id) == "done"


async def test_the_usage_warning_goes_once_a_month(session_factory: Factory) -> None:
    await _tenant_with_call(session_factory, minutes=9)
    mail._outbox.clear()
    assert await after_call.warn_usage(session_factory, LOCAL, 7)
    assert not await after_call.warn_usage(session_factory, LOCAL, 7)
    assert {m["to"] for m in mail.outbox()} == {"owner@sky.example", "accounts@sky.example"}


async def test_saving_a_call_asks_the_worker_to_process_it(session_factory: Factory) -> None:
    redis = RecorderRedis()
    rec = CallRecorder(redis, "CA_SAVED_01", provider="exotel", caller="+919800000001")  # type: ignore[arg-type]
    await rec.start()
    await rec.add_turn("caller", "hello")
    await rec.finish("caller hung up")
    await rec.drain()
    assert await flush_call(redis, session_factory, "CA_SAVED_01")  # type: ignore[arg-type]
    assert [e["type"] for e in redis.stream] == ["call.saved"]
    assert json.loads(redis.stream[0]["payload"])["call_id"] > 0


# ---------- webhooks ----------


def test_webhook_urls_must_be_public_https_in_production() -> None:
    assert webhooks.check_url(PROD, " https://hooks.example/x ") == "https://hooks.example/x"
    for bad in (
        "http://hooks.example/x",
        "https://localhost/x",
        "https://127.0.0.1/x",
        "https://10.0.0.5/x",
        "https://169.254.169.254/latest",
        "https://user:pw@hooks.example/x",
        "ftp://hooks.example/x",
    ):
        with pytest.raises(webhooks.WebhookError):
            webhooks.check_url(PROD, bad)
    assert webhooks.check_url(LOCAL, "http://localhost:9000/x")  # local testing only


def test_the_signature_can_be_checked_by_the_client() -> None:
    secret = webhooks.secret_for(LOCAL, "nonce")
    assert secret.startswith("whsec_") and secret == webhooks.secret_for(LOCAL, "nonce")
    assert secret != webhooks.secret_for(LOCAL, "other")
    header = webhooks.sign(secret, b'{"a":1}', 1700000000)
    expected = hmac.new(secret.encode(), b'1700000000.{"a":1}', hashlib.sha256).hexdigest()
    assert header == f"t=1700000000,v1={expected}"


async def test_deliveries_retry_then_give_up(session_factory: Factory) -> None:
    async with session_factory() as s, s.begin():
        s.add(Tenant(id=7, slug="sky", name="Sky", plan_key=None))  # type: ignore[arg-type]
        hook = Webhook(tenant_id=7, url="https://hooks.example/k", events=["lead.captured"],
                       secret_encrypted="derived:v1:n1")  # fmt: skip
        s.add(hook)
        await s.flush()
        await webhooks.enqueue(s, 7, "lead.captured", {"call_id": 1})
        await webhooks.enqueue(s, 7, "call.completed", {"call_id": 1})  # not subscribed

    seen: list[httpx.Request] = []
    codes = iter([500, 200])

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(next(codes))

    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    assert await webhooks.deliver_due(session_factory, LOCAL, client) == 1
    async with session_factory() as s:
        d = (await s.scalars(select(WebhookDelivery))).one()
        assert (d.status, d.attempts, d.response_code) == ("pending", 1, 500)
        assert d.next_retry_at is not None
        d.next_retry_at = datetime.now(UTC) - timedelta(seconds=1)
        await s.commit()
    assert await webhooks.deliver_due(session_factory, LOCAL, client) == 1
    async with session_factory() as s:
        d = (await s.scalars(select(WebhookDelivery))).one()
        assert (d.status, d.attempts) == ("ok", 2)
    req = seen[0]
    body = req.content
    t, v1 = req.headers["X-Kodera-Signature"].removeprefix("t=").split(",v1=")
    secret = webhooks.secret_for(LOCAL, "n1")
    assert v1 == hmac.new(secret.encode(), f"{t}.".encode() + body, hashlib.sha256).hexdigest()
    assert req.headers["X-Kodera-Event"] == "lead.captured"
    assert json.loads(body)["data"] == {"call_id": 1}

    # After the last retry it is marked failed.
    async with session_factory() as s:
        d = (await s.scalars(select(WebhookDelivery))).one()
        d.status, d.attempts = "pending", len(webhooks.RETRY_AFTER)
        d.next_retry_at = datetime.now(UTC)
        await s.commit()
    fail = httpx.AsyncClient(transport=httpx.MockTransport(lambda r: httpx.Response(503)))
    await webhooks.deliver_due(session_factory, LOCAL, fail)
    async with session_factory() as s:
        assert (await s.scalars(select(WebhookDelivery))).one().status == "failed"


# ---------- the Integrations API ----------


async def test_email_notification_settings(web: httpx.AsyncClient) -> None:
    await login(web, "owner@a.dev")
    got = (await web.get("/api/v1/tenant/integrations")).json()
    assert got["email"]["enabled"] is False and got["webhooks"] == []
    assert {c["key"] for c in got["coming_soon"]} == {"sms", "whatsapp", "calendar", "crm"}
    bad = await send(web, "PUT", "/api/v1/tenant/integrations/email",
                     json={"enabled": True, "targets": ["not-an-email"], "events": []})  # fmt: skip
    assert bad.status_code == 422
    empty = await send(web, "PUT", "/api/v1/tenant/integrations/email",
                       json={"enabled": True, "targets": [], "events": []})  # fmt: skip
    assert empty.status_code == 422
    body = {"enabled": True, "targets": ["Desk@A.dev"], "events": ["lead.captured", "x"]}
    ok = await send(web, "PUT", "/api/v1/tenant/integrations/email", json=body)
    assert ok.json() == {"enabled": True, "targets": ["desk@a.dev"], "events": ["lead.captured"]}
    await login(web, "manager@a.dev")
    assert (await web.get("/api/v1/tenant/integrations")).status_code == 200
    assert (
        await send(web, "PUT", "/api/v1/tenant/integrations/email", json={"enabled": False})
    ).status_code == 403


async def test_webhooks_api_is_per_tenant_and_shows_the_secret_once(
    web: httpx.AsyncClient,
) -> None:
    s = _settings(app_env="local")
    app.dependency_overrides[get_settings] = lambda: s
    await login(web, "owner@a.dev")
    new = {"url": "http://127.0.0.1:9/hook", "events": ["lead.captured"]}
    r = await send(web, "POST", "/api/v1/tenant/webhooks", json=new)
    assert r.status_code == 201 and r.json()["secret"].startswith("whsec_")
    hook_id = r.json()["id"]
    listed = (await web.get("/api/v1/tenant/integrations")).json()["webhooks"]
    assert listed[0]["id"] == hook_id and "secret" not in listed[0]
    test = (await send(web, "POST", f"/api/v1/tenant/webhooks/{hook_id}/test")).json()
    assert test["status"] == "failed" and test["response_code"] is None  # nothing listens
    assert len((await web.get(f"/api/v1/tenant/webhooks/{hook_id}/deliveries")).json()) == 1
    off = await send(web, "PATCH", f"/api/v1/tenant/webhooks/{hook_id}", json={"active": False})
    assert off.json()["active"] is False

    await login(web, "owner@b.dev")
    assert (await send(web, "DELETE", f"/api/v1/tenant/webhooks/{hook_id}")).status_code == 404
    assert (await web.get(f"/api/v1/tenant/webhooks/{hook_id}/deliveries")).status_code == 404
    await login(web, "manager@b.dev")
    hook = {"url": "https://hooks.example/x", "events": ["call.completed"]}
    denied = await send(web, "POST", "/api/v1/tenant/webhooks", json=hook)
    assert denied.status_code == 403

    app.dependency_overrides[get_settings] = lambda: s
    await login(web, "owner@a.dev")
    assert (await send(web, "DELETE", f"/api/v1/tenant/webhooks/{hook_id}")).status_code == 204
