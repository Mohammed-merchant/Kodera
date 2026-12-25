"""/api/v1/admin, platform pages: live calls, prompt templates, plans, usage and costs, system
health, feature flags and global settings."""

import csv
import io
import time
from datetime import UTC, datetime, timedelta
from typing import Annotated, Any

import httpx
from fastapi import APIRouter, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import func, select, text

from app.api.v1.deps import Factory, Principal, RedisDep, SettingsDep, require
from app.api.v1.errors import ApiError, not_found
from app.core import crypto
from app.db.models import (
    BasePromptVersion,
    Call,
    FeatureFlag,
    GlobalSetting,
    IndustryTemplate,
    IndustryTemplateVersion,
    Plan,
    Tenant,
    TranscriptTurn,
)
from app.services import audit, prompt_builder
from app.services.usage import month_start

router = APIRouter(prefix="/admin", tags=["admin"])
Read = Annotated[Principal, require("platform:read")]
WriteTemplates = Annotated[Principal, require("templates:write")]
WritePlans = Annotated[Principal, require("plans:write")]
WriteSettings = Annotated[Principal, require("settings:write")]


def _text(v: Any) -> str:
    return v.decode() if isinstance(v, bytes) else str(v)


# ---------- live calls ----------


@router.get("/live/calls")
async def live_calls(who: Read, factory: Factory, redis: RedisDep) -> dict[str, Any]:
    """Calls in progress: the recorder keeps each live call in Redis until it is saved."""
    async with factory() as session:
        names = dict((await session.execute(select(Tenant.id, Tenant.name))).all())
    items: list[dict[str, Any]] = []
    try:
        async for key in redis.scan_iter(match="callrec:*:meta", count=200):
            meta = {_text(k): _text(v) for k, v in (await redis.hgetall(key)).items()}
            if meta.get("state") != "live":
                continue
            raw = meta.get("tenant_id", "")
            tid = int(raw) if raw.isdigit() else 1
            caller = meta.get("caller", "")
            items.append(
                {
                    "call_sid": _text(key).split(":")[1],
                    "tenant_id": tid,
                    "tenant": names.get(tid, f"#{tid}"),
                    "caller": f"••••{caller[-4:]}" if len(caller) >= 4 else "",
                    "started_at": meta.get("started_at"),
                }
            )
    except Exception:
        return {"items": [], "redis_ok": False}
    items.sort(key=lambda x: x.get("started_at") or "")
    return {"items": items, "redis_ok": True}


# ---------- base prompt and industry templates ----------


class BasePromptIn(BaseModel):
    body: str = Field(min_length=20, max_length=30000)
    note: str = Field("", max_length=300)


class TemplateVersionIn(BaseModel):
    role_prompt: str = Field(min_length=20, max_length=20000)
    default_greeting: str = Field("", max_length=400)
    default_actions: list[str] = Field(default_factory=list, max_length=10)
    guard_rules: list[str] = Field(default_factory=list, max_length=20)
    stt_hints: str = Field("", max_length=2000)
    sample_instructions: str = Field("", max_length=4000)
    note: str = Field("", max_length=300)


def _row(obj: Any, *fields: str) -> dict[str, Any]:
    return {f: getattr(obj, f) for f in fields}


@router.get("/prompts")
async def prompts(who: Read, factory: Factory) -> dict[str, Any]:
    async with factory() as session:
        base = (
            await session.scalars(
                select(BasePromptVersion).order_by(BasePromptVersion.version.desc())
            )
        ).all()
        templates = (
            await session.scalars(select(IndustryTemplate).order_by(IndustryTemplate.key))
        ).all()
        versions = (
            await session.scalars(
                select(IndustryTemplateVersion).order_by(IndustryTemplateVersion.version.desc())
            )
        ).all()
    vfields = (
        "id",
        "version",
        "role_prompt",
        "default_greeting",
        "default_actions",
        "guard_rules",
        "stt_hints",
        "sample_instructions",
        "status",
        "note",
        "created_at",
    )
    return {
        "base": [_row(b, "id", "version", "body", "status", "note", "created_at") for b in base],
        # Rules every template except the original clinic prompt gets (fixed in code; the base
        # prompt above is added on top of them).
        "builtin_rules": prompt_builder.BASE_RULES.strip(),
        "templates": [
            {
                **_row(t, "key", "name", "description", "active"),
                "builtin": {
                    k: v
                    for k, v in prompt_builder.BUILTIN_TEMPLATES.get(t.key, {}).items()
                    if k != "name"
                },
                "versions": [_row(v, *vfields) for v in versions if v.template_key == t.key],
            }
            for t in templates
        ],
    }


@router.post("/prompts/base", status_code=201)
async def new_base(body: BasePromptIn, who: WriteTemplates, factory: Factory) -> dict[str, Any]:
    async with factory() as session, session.begin():
        last = await session.scalar(select(func.max(BasePromptVersion.version)))
        row = BasePromptVersion(
            version=(last or 0) + 1, body=body.body, note=body.note, created_by=who.user_id
        )
        session.add(row)
    await audit.by(factory, who, "prompt.base_draft", tenant_id=None, target=f"v{row.version}")
    return {"version": row.version}


@router.post("/prompts/base/{version}/publish")
async def publish_base(version: int, who: WriteTemplates, factory: Factory) -> dict[str, bool]:
    async with factory() as session, session.begin():
        rows = (await session.scalars(select(BasePromptVersion))).all()
        if not any(r.version == version for r in rows):
            raise not_found("Version")
        for r in rows:
            r.status = (
                "published"
                if r.version == version
                else ("archived" if r.status == "published" else r.status)
            )
    await audit.by(factory, who, "prompt.base_published", tenant_id=None, target=f"v{version}")
    return {"ok": True}


@router.post("/prompts/templates/{key}/versions", status_code=201)
async def new_template_version(
    key: str, body: TemplateVersionIn, who: WriteTemplates, factory: Factory
) -> dict[str, Any]:
    async with factory() as session, session.begin():
        if await session.get(IndustryTemplate, key) is None:
            raise not_found("Template")
        last = await session.scalar(
            select(func.max(IndustryTemplateVersion.version)).where(
                IndustryTemplateVersion.template_key == key
            )
        )
        row = IndustryTemplateVersion(
            template_key=key, version=(last or 0) + 1, created_by=who.user_id, **body.model_dump()
        )
        session.add(row)
    await audit.by(
        factory, who, "prompt.template_draft", tenant_id=None, target=f"{key} v{row.version}"
    )
    return {"version": row.version}


@router.post("/prompts/templates/{key}/versions/{version}/publish")
async def publish_template(
    key: str, version: int, who: WriteTemplates, factory: Factory
) -> dict[str, bool]:
    async with factory() as session, session.begin():
        rows = (
            await session.scalars(
                select(IndustryTemplateVersion).where(IndustryTemplateVersion.template_key == key)
            )
        ).all()
        if not any(r.version == version for r in rows):
            raise not_found("Version")
        for r in rows:
            r.status = (
                "published"
                if r.version == version
                else ("archived" if r.status == "published" else r.status)
            )
    await audit.by(
        factory, who, "prompt.template_published", tenant_id=None, target=f"{key} v{version}"
    )
    return {"ok": True}


# ---------- plans ----------


class PlanIn(BaseModel):
    name: str = Field(min_length=1, max_length=60)
    price_month: int = Field(ge=0)
    included_minutes: int = Field(ge=0)
    max_concurrent_calls: int = Field(ge=1, le=1000)
    overage_rate: int = Field(ge=0)
    active: bool = True


@router.put("/plans/{key}")
async def save_plan(key: str, body: PlanIn, who: WritePlans, factory: Factory) -> dict[str, Any]:
    if not key.replace("_", "").isalnum() or len(key) > 32:
        raise ApiError(422, "invalid_key", "Plan id: letters, digits, underscores.")
    async with factory() as session, session.begin():
        plan = await session.get(Plan, key)
        if plan is None:
            plan = Plan(key=key)
            session.add(plan)
        for k, v in body.model_dump().items():
            setattr(plan, k, v)
    await audit.by(factory, who, "plan.saved", tenant_id=None, target=key, data=body.model_dump())
    return {"key": key, **body.model_dump()}


# ---------- usage and costs ----------


def _month(month: str) -> tuple[datetime, datetime]:
    try:
        start = datetime.strptime(month, "%Y-%m").replace(tzinfo=UTC) if month else month_start()
    except ValueError as exc:
        raise ApiError(422, "invalid_month", "month: use YYYY-MM") from exc
    end = (start + timedelta(days=32)).replace(day=1)
    return start, end


async def _usage(factory: Factory, month: str) -> dict[str, Any]:
    start, end = _month(month)
    async with factory() as session:
        rows = (
            await session.execute(
                select(
                    Tenant.id,
                    Tenant.name,
                    Tenant.plan_key,
                    Plan.price_month,
                    func.count(Call.id),
                    func.coalesce(func.sum(Call.duration_seconds), 0),
                    func.coalesce(func.sum(Call.cost_telephony), 0),
                    func.coalesce(func.sum(Call.cost_stt + Call.cost_llm + Call.cost_tts), 0),
                )
                .join(Plan, Plan.key == Tenant.plan_key)
                .outerjoin(
                    Call,
                    (Call.tenant_id == Tenant.id)
                    & (Call.started_at >= start)
                    & (Call.started_at < end),
                )
                .group_by(Tenant.id, Tenant.name, Tenant.plan_key, Plan.price_month)
                .order_by(Tenant.name)
            )
        ).all()
    items = []
    for tid, name, plan, price, calls, seconds, tel, ai in rows:
        cost = int(tel) + int(ai)
        items.append(
            {
                "tenant_id": tid,
                "tenant": name,
                "plan": plan,
                "calls": int(calls),
                "minutes": (int(seconds or 0) + 59) // 60,
                "cost_telephony": int(tel),
                "cost_ai": int(ai),
                "cost": cost,
                "revenue": int(price),
                "margin": int(price) - cost,
            }
        )
    return {"month": start.strftime("%Y-%m"), "currency": "INR", "items": items}


@router.get("/usage")
async def usage(who: Read, factory: Factory, month: str = "") -> dict[str, Any]:
    return await _usage(factory, month)


@router.get("/usage/statement.csv")
async def usage_csv(who: Read, factory: Factory, month: str = "") -> Response:
    data = await _usage(factory, month)
    out = io.StringIO()
    w = csv.writer(out)
    w.writerow(
        [
            "client",
            "plan",
            "calls",
            "minutes",
            "telephony_inr",
            "ai_inr",
            "cost_inr",
            "revenue_inr",
            "margin_inr",
        ]
    )
    for r in data["items"]:
        w.writerow(
            [
                r["tenant"],
                r["plan"],
                r["calls"],
                r["minutes"],
                r["cost_telephony"] / 100,
                r["cost_ai"] / 100,
                r["cost"] / 100,
                r["revenue"] / 100,
                r["margin"] / 100,
            ]
        )
    return Response(
        out.getvalue(),
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="statement-{data["month"]}.csv"'},
    )


# ---------- system health ----------


@router.get("/health")
async def health(
    who: Read, request: Request, factory: Factory, redis: RedisDep, settings: SettingsDep
) -> dict[str, Any]:
    out: dict[str, Any] = {}
    t = time.perf_counter()
    try:
        async with factory() as session:
            await session.execute(text("SELECT 1"))
        out["postgres"] = {"ok": True, "ms": round((time.perf_counter() - t) * 1000, 1)}
    except Exception as exc:
        out["postgres"] = {"ok": False, "error": type(exc).__name__}
    t = time.perf_counter()
    try:
        await redis.ping()
        out["redis"] = {"ok": True, "ms": round((time.perf_counter() - t) * 1000, 1)}
        out["queue_depth"] = int(await redis.zcard("arq:queue"))
    except Exception as exc:
        out["redis"] = {"ok": False, "error": type(exc).__name__}
        out["queue_depth"] = None
    t = time.perf_counter()
    try:
        async with httpx.AsyncClient(timeout=3.0) as client:
            r = await client.get(
                f"{settings.llm_base_url.rstrip('/')}/models",
                headers={"Authorization": f"Bearer {settings.llm_api_key.get_secret_value()}"},
            )
        out["model_server"] = {
            "ok": r.status_code < 500,
            "ms": round((time.perf_counter() - t) * 1000, 1),
        }
    except Exception as exc:
        out["model_server"] = {"ok": False, "error": type(exc).__name__}
    since = datetime.now(UTC) - timedelta(hours=24)
    async with factory() as session:
        lat = (
            await session.execute(
                select(
                    func.avg(TranscriptTurn.stt_ms),
                    func.avg(TranscriptTurn.llm_ms),
                    func.avg(TranscriptTurn.tts_ms),
                    func.avg(TranscriptTurn.response_ms),
                ).where(TranscriptTurn.role == "agent", TranscriptTurn.created_at >= since)
            )
        ).one()
        failed = (
            await session.scalars(
                select(Call)
                .where(Call.status.in_(["failed", "busy", "no-answer"]))
                .order_by(Call.started_at.desc())
                .limit(20)
            )
        ).all()
    out["latency_24h"] = {
        k: (round(float(v)) if v is not None else None)
        for k, v in zip(("stt_ms", "llm_ms", "tts_ms", "reply_ms"), lat, strict=True)
    }
    out["failed_calls"] = [
        {
            "id": c.id,
            "tenant_id": c.tenant_id,
            "status": c.status,
            "started_at": c.started_at,
            "end_reason": c.end_reason,
        }
        for c in failed
    ]
    out["config"] = {
        "carrier": settings.call_provider,
        "booking_backend": settings.booking_backend,
        "voice_agent": settings.voice_agent_enabled,
        "llm_model": settings.llm_model,
        "environment": settings.app_env,
        # Recordings, files and stored secrets encrypted at rest (DATA_ENCRYPTION_KEY).
        "encryption_at_rest": crypto.enabled(settings),
    }
    return out


# ---------- feature flags and global settings ----------


class FlagIn(BaseModel):
    key: str = Field(min_length=2, max_length=60, pattern=r"^[a-z0-9_.-]+$")
    enabled: bool
    tenant_id: int | None = None


class SettingIn(BaseModel):
    key: str = Field(min_length=2, max_length=64, pattern=r"^[a-z0-9_.-]+$")
    value: Any


@router.get("/flags")
async def flags(who: Read, factory: Factory) -> dict[str, Any]:
    async with factory() as session:
        fl = (await session.scalars(select(FeatureFlag).order_by(FeatureFlag.key))).all()
        gs = (await session.scalars(select(GlobalSetting).order_by(GlobalSetting.key))).all()
    return {
        "flags": [_row(f, "id", "key", "enabled", "tenant_id", "updated_at") for f in fl],
        "settings": [_row(g, "key", "value", "updated_at") for g in gs],
    }


@router.put("/flags")
async def save_flag(body: FlagIn, who: WriteSettings, factory: Factory) -> dict[str, bool]:
    async with factory() as session, session.begin():
        row = await session.scalar(
            select(FeatureFlag).where(
                FeatureFlag.key == body.key,
                FeatureFlag.tenant_id.is_(None)
                if body.tenant_id is None
                else FeatureFlag.tenant_id == body.tenant_id,
            )
        )
        if row is None:
            session.add(FeatureFlag(key=body.key, enabled=body.enabled, tenant_id=body.tenant_id))
        else:
            row.enabled = body.enabled
    await audit.by(
        factory,
        who,
        "flag.saved",
        tenant_id=body.tenant_id,
        target=body.key,
        data={"enabled": body.enabled},
    )
    return {"ok": True}


@router.put("/settings")
async def save_setting(body: SettingIn, who: WriteSettings, factory: Factory) -> dict[str, bool]:
    async with factory() as session, session.begin():
        row = await session.get(GlobalSetting, body.key)
        if row is None:
            session.add(GlobalSetting(key=body.key, value=body.value))
        else:
            row.value = body.value
    await audit.by(factory, who, "setting.saved", tenant_id=None, target=body.key)
    return {"ok": True}
