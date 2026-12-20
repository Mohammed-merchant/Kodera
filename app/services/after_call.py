"""Work done once per saved call, in the worker (PLAN.md Phase 7):

1. cost estimate (placeholder rates per minute, Settings.rate_*)
2. AI summary: one LLM request returning JSON (summary, sentiment, caller details, tags)
3. usage_daily roll-up for the call's day, and the soft-warning e-mail at N% of the plan
4. events: e-mail notifications and webhooks (call.completed, lead.captured, ...)

    await process_call(factory, settings, call_id)

Idempotent: a "call.processed" event marks a done call, so a retried job sends nothing twice.
A failing summary (GPU server off) does not stop the rest; it is tried again by the rescue job
while the call is less than a day old.
"""

import json
import re
from datetime import UTC, date, datetime, timedelta
from typing import Any

import structlog
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import Settings
from app.db.models import (
    AuditLog,
    Call,
    CallEvent,
    NotificationSetting,
    Tenant,
    TranscriptTurn,
    UsageDaily,
    User,
)
from app.db.rls import rls_tenant
from app.services import mail, usage, webhooks

log = structlog.get_logger(__name__)
Factory = async_sessionmaker[AsyncSession]

DONE = "call.processed"
TRANSCRIPT_LIMIT = 8000  # characters of transcript sent to the model
SUMMARY_TIMEOUT = 30.0
NOTIFY_EVENTS = ("call.missed", "appointment.booked", "lead.captured", "message.taken")
EVENT_TITLE = {
    "call.completed": "Call answered",
    "call.missed": "Missed call",
    "appointment.booked": "New booking",
    "lead.captured": "New lead",
    "message.taken": "New message",
}
SUMMARY_PROMPT = """You read a phone call between a business's AI receptionist and a caller.
Answer with JSON only, no other text:
{"summary": "one or two plain sentences: who called, what they wanted, what happened",
 "sentiment": "positive" | "neutral" | "negative",
 "score": number from -1 (very unhappy) to 1 (very happy),
 "caller_name": "name if the caller said it, else empty",
 "intent": "a few words, e.g. book appointment, price question, site visit",
 "tags": ["at most 3 short lowercase tags"]}"""


def estimate_costs(call: Call, settings: Settings) -> None:
    minutes = max(1, ((call.duration_seconds or 0) + 59) // 60) if call.duration_seconds else 0
    call.cost_telephony = settings.rate_telephony_per_min * minutes
    call.cost_stt = settings.rate_stt_per_min * minutes
    call.cost_llm = settings.rate_llm_per_min * minutes
    call.cost_tts = settings.rate_tts_per_min * minutes


def parse_summary(text: str) -> dict[str, Any] | None:
    """The model's JSON, checked. None when it is not usable."""
    match = re.search(r"\{.*\}", text, re.DOTALL)
    if not match:
        return None
    try:
        data = json.loads(match.group(0))
    except ValueError:
        return None
    summary = str(data.get("summary") or "").strip()
    if not summary:
        return None
    label = str(data.get("sentiment") or "neutral").lower()
    label = label if label in ("positive", "neutral", "negative") else "neutral"
    try:
        score = max(-1.0, min(1.0, float(data.get("score", 0))))
    except (TypeError, ValueError):
        score = 0.0
    tags = [str(t).strip().lower()[:24] for t in data.get("tags") or [] if str(t).strip()][:3]
    extracted = {
        k: str(data.get(k) or "").strip()[:120] for k in ("caller_name", "intent") if data.get(k)
    }
    return {
        "summary": summary[:600],
        "sentiment_label": label,
        "sentiment": round(score, 2),
        "tags": tags,
        "extracted": extracted,
    }


async def summarise(settings: Settings, turns: list[TranscriptTurn]) -> dict[str, Any] | None:
    import asyncio

    from app.pipeline.services import _client

    lines = [f"{'Agent' if t.role == 'agent' else 'Caller'}: {t.text}" for t in turns]
    transcript = "\n".join(lines)[-TRANSCRIPT_LIMIT:]
    client = _client(settings.llm_base_url, settings.llm_api_key.get_secret_value() or "none")
    async with asyncio.timeout(SUMMARY_TIMEOUT):
        resp = await client.chat.completions.create(
            model=settings.llm_model,
            messages=[
                {"role": "system", "content": SUMMARY_PROMPT},
                {"role": "user", "content": transcript},
            ],
            temperature=0.0,
            extra_body={"max_tokens": 300},
        )
    return parse_summary(resp.choices[0].message.content or "")


def events_of(call: Call) -> list[str]:
    out = ["call.completed"]
    if call.missed or call.outcome == "silent":
        out.append("call.missed")
    extra = {"booked": "appointment.booked", "lead": "lead.captured", "message": "message.taken"}
    if call.outcome in extra:
        out.append(extra[call.outcome])
    return out


def payload_of(call: Call) -> dict[str, Any]:
    return {
        "call_id": call.id,
        "from": call.from_number,
        "to": call.to_number,
        "started_at": call.started_at.isoformat() if call.started_at else None,
        "duration_seconds": call.duration_seconds,
        "outcome": call.outcome,
        "summary": call.summary,
        "sentiment": call.sentiment_label,
        "details": call.extracted or {},
    }


async def roll_up_day(session: AsyncSession, tenant_id: int, day: date) -> UsageDaily:
    """Recompute one tenant's day from its calls (safe to run again)."""
    start = datetime(day.year, day.month, day.day, tzinfo=UTC)
    row = (
        await session.execute(
            select(
                func.count(Call.id),
                func.coalesce(func.sum(Call.duration_seconds), 0),
                func.coalesce(func.sum(Call.cost_telephony), 0),
                func.coalesce(func.sum(Call.cost_stt + Call.cost_llm + Call.cost_tts), 0),
            ).where(
                Call.tenant_id == tenant_id,
                Call.started_at >= start,
                Call.started_at < start + timedelta(days=1),
            )
        )
    ).one()
    daily = await session.scalar(
        select(UsageDaily).where(UsageDaily.tenant_id == tenant_id, UsageDaily.day == day)
    )
    if daily is None:
        daily = UsageDaily(tenant_id=tenant_id, day=day)
        session.add(daily)
    daily.calls, daily.seconds = int(row[0] or 0), int(row[1] or 0)
    daily.cost_telephony, daily.cost_ai = int(row[2] or 0), int(row[3] or 0)
    return daily


async def _owners(session: AsyncSession, tenant: Tenant) -> list[str]:
    emails = (
        await session.scalars(
            select(User.email).where(
                User.tenant_id == tenant.id, User.role == "tenant_owner", User.active.is_(True)
            )
        )
    ).all()
    return list(dict.fromkeys([*emails, tenant.contact_email] if tenant.contact_email else emails))


async def warn_usage(factory: Factory, settings: Settings, tenant_id: int) -> bool:
    """E-mail the owners once a month when minutes pass the soft-warning share of the plan."""
    month = usage.month_start()
    async with factory() as session:
        tenant = await session.get(Tenant, tenant_id)
        if tenant is None:
            return False
        limits = await usage.limits_for(session, tenant)
        if not limits.included_minutes:
            return False
        used = await usage.minutes_used(session, tenant_id, month)
        if used * 100 < limits.included_minutes * limits.soft_warning_pct:
            return False
        key = f"{month:%Y-%m}"
        already = await session.scalar(
            select(AuditLog.id).where(
                AuditLog.tenant_id == tenant_id,
                AuditLog.action == "usage.soft_warning",
                AuditLog.target == key,
            )
        )
        if already:
            return False
        to = await _owners(session, tenant)
        session.add(
            AuditLog(
                tenant_id=tenant_id,
                action="usage.soft_warning",
                target=key,
                data={"used": used, "included": limits.included_minutes},
            )
        )
        await session.commit()
    share = round(used * 100 / limits.included_minutes)
    body = (
        f"{tenant.name} has used {used} of {limits.included_minutes} included minutes this month "
        f"({share}%).\n\n"
        + (
            "When the minutes run out, your agent only takes messages until next month."
            if limits.hard_block
            else "Minutes beyond your plan are billed at your plan's overage rate."
        )
        + f"\n\nSee usage: {settings.dashboard_base_url}/app/billing"
    )
    for address in to:
        await mail.send(address, f"You have used {share}% of your call minutes", body, settings)
    return True


def _email_body(settings: Settings, tenant: Tenant, call: Call, event: str) -> str:
    lines = [
        f"{EVENT_TITLE.get(event, event)} at {tenant.name}",
        "",
        f"Caller: {call.from_number or 'unknown'}",
        f"When: {call.started_at:%d %b %Y, %H:%M} UTC" if call.started_at else "",
        f"Length: {(call.duration_seconds or 0) // 60} min {(call.duration_seconds or 0) % 60} s",
    ]
    if call.summary:
        lines += ["", call.summary]
    lines += ["", f"Open the call: {settings.dashboard_base_url}/app/calls?call={call.id}"]
    return "\n".join(line for line in lines if line is not None)


async def notify(factory: Factory, settings: Settings, tenant: Tenant, call: Call) -> int:
    """E-mails for the events the client switched on (Integrations page)."""
    events = [e for e in events_of(call) if e != "call.completed"]
    async with factory() as session:
        setting = await session.scalar(
            select(NotificationSetting).where(
                NotificationSetting.tenant_id == tenant.id, NotificationSetting.channel == "email"
            )
        )
    if setting is None or not setting.enabled:
        return 0
    wanted = [e for e in events if e in (setting.events or [])]
    targets = [t.strip() for t in (setting.target or "").split(",") if "@" in t][:5]
    sent = 0
    for event in wanted:
        subject = f"{EVENT_TITLE[event]}: {call.from_number or 'unknown caller'}"
        for to in targets:
            sent += await mail.send(
                to, subject, _email_body(settings, tenant, call, event), settings
            )
    return sent


async def process_call(factory: Factory, settings: Settings, call_id: int) -> str:
    """Returns what happened ("done", "already", "missing", "summary_pending")."""
    token = rls_tenant.set(None)  # system work: the call's tenant is written explicitly
    try:
        return await _process(factory, settings, call_id)
    finally:
        rls_tenant.reset(token)


async def _process(factory: Factory, settings: Settings, call_id: int) -> str:
    async with factory() as session:
        call = await session.get(Call, call_id)
        if call is None:
            return "missing"
        done = await session.scalar(
            select(CallEvent.id).where(CallEvent.call_id == call_id, CallEvent.type == DONE)
        )
        if done:
            return "already"
        turns = list(
            (
                await session.scalars(
                    select(TranscriptTurn)
                    .where(TranscriptTurn.call_id == call_id)
                    .order_by(TranscriptTurn.id)
                )
            ).all()
        )
        estimate_costs(call, settings)
        summary_ok = True
        if call.summary is None and any(t.role == "caller" for t in turns):
            try:
                found = await summarise(settings, turns)
            except Exception as exc:
                log.info("summary_unavailable", call_id=call_id, error=type(exc).__name__)
                found, summary_ok = None, False
            if found:
                call.summary = found["summary"]
                call.sentiment = found["sentiment"]
                call.sentiment_label = found["sentiment_label"]
                call.tags = list(dict.fromkeys([*(call.tags or []), *found["tags"]]))
                call.extracted = {**(call.extracted or {}), **found["extracted"]}
        if call.started_at:
            await roll_up_day(session, call.tenant_id, call.started_at.astimezone(UTC).date())
        too_old = call.started_at and datetime.now(UTC) - _aware(call.started_at) > timedelta(
            days=1
        )
        if not summary_ok and not too_old:
            await session.commit()  # costs and usage kept; summary and events on the next try
            return "summary_pending"
        for event in events_of(call):
            await webhooks.enqueue(session, call.tenant_id, event, payload_of(call))
        session.add(CallEvent(tenant_id=call.tenant_id, call_id=call.id, type=DONE, data={}))
        await session.commit()
        tenant = await session.get(Tenant, call.tenant_id)
    if tenant is not None:
        try:
            await notify(factory, settings, tenant, call)
            await warn_usage(factory, settings, tenant.id)
        except Exception:
            log.exception("notify_failed", call_id=call_id)
    return "done"


def _aware(dt: datetime) -> datetime:
    return dt if dt.tzinfo else dt.replace(tzinfo=UTC)


async def unprocessed(factory: Factory, hours: int = 24, limit: int = 50) -> list[int]:
    """Saved calls of the last day that were not processed yet (a lost event, a retry due)."""
    since = datetime.now(UTC) - timedelta(hours=hours)
    settle = datetime.now(UTC) - timedelta(minutes=2)
    token = rls_tenant.set(None)
    try:
        async with factory() as session:
            done = select(CallEvent.call_id).where(CallEvent.type == DONE)
            saved = select(CallEvent.call_id).where(CallEvent.type == "call.summary")
            rows = await session.scalars(
                select(Call.id)
                .where(
                    Call.started_at >= since,
                    Call.started_at <= settle,
                    Call.id.in_(saved),
                    Call.id.not_in(done),
                )
                .order_by(Call.id)
                .limit(limit)
            )
            return list(rows.all())
    finally:
        rls_tenant.reset(token)
