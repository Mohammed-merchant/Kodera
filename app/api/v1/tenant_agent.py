"""/api/v1/tenant/agent (Phase 6): the client edits their own agent. Versions (draft, publish,
rollback, diff), a preview of the compiled prompt, a typed playground, and knowledge files.

Clients edit only agent_config.CLIENT_FIELDS; fields only developers set (a full prompt
override, model limits) are carried over unchanged from the live version.
"""

import re
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Query, Request
from pydantic import BaseModel, Field
from sqlalchemy import select

from app.api.v1.deps import Factory, Principal, Scope, SettingsDep, require
from app.api.v1.errors import ApiError, not_found
from app.business import agent_config
from app.business import tenants as call_routing
from app.db.models import KnowledgeFile, Tenant
from app.services import agent_studio, agents, audit, prompt_builder, storage

router = APIRouter(prefix="/tenant/agent", tags=["tenant"])
CanRead = Annotated[Principal, require("agent:read")]
CanWrite = Annotated[Principal, require("agent:write")]
CanPublish = Annotated[Principal, require("agent:publish")]
SAFE_NAME = re.compile(r"[^A-Za-z0-9._ -]")


async def _tenant(factory: Factory, scope: Scope) -> Tenant:
    async with factory() as session:
        t = await session.get(Tenant, scope.tenant_id)
    if t is None:
        raise not_found("Client")
    return t


def _error(exc: agents.AgentError | agent_studio.StudioError) -> ApiError:
    field = getattr(exc, "field", "")
    details = {"fields": [{"field": field, "message": exc.message}]} if field else {}
    return ApiError(exc.status, exc.code, exc.message, details)


def _full(tenant: Tenant, client_config: dict[str, Any]) -> dict[str, Any]:
    """The client's fields plus the developer-only fields of the live config."""
    refused = sorted(set(client_config) - agent_config.CLIENT_FIELDS)
    if refused:
        raise ApiError(
            403, "field_not_editable", f"Only the platform team can change: {', '.join(refused)}"
        )
    kept = {
        k: v for k, v in (tenant.agent_config or {}).items() if k not in agent_config.CLIENT_FIELDS
    }
    return {**kept, **{k: v for k, v in client_config.items() if v not in (None, "", [])}}


@router.get("")
async def get_agent(scope: Scope, factory: Factory, who: CanRead) -> dict[str, Any]:
    tenant = await _tenant(factory, scope)
    rows = await agents.list_versions(factory, tenant.id)
    live = next((v for v in rows if v.id == tenant.live_agent_version_id), None)
    cfg = agent_config.clean(tenant.agent_config)
    layers = await call_routing.prompt_layers(factory)
    return {
        "live": agents.row(live) if live else None,
        "versions": [agents.row(v) for v in rows[:50]],
        "config": {
            k: v for k, v in (tenant.agent_config or {}).items() if k in agent_config.CLIENT_FIELDS
        },
        "industry": tenant.industry,
        "template": prompt_builder.template_for(cfg, tenant.industry),
        "templates": [
            {
                "key": k,
                "name": t["name"],
                "actions": list(t["default_actions"]),
                "greeting": t["default_greeting"],
                "sample": t["sample_instructions"],
            }
            for k, t in (
                (k, prompt_builder.template_data(k, layers))
                for k in prompt_builder.BUILTIN_TEMPLATES
            )
        ],
        "agent_status": tenant.agent_status,
        "developer_override": bool(cfg.system_prompt_override),
    }


class SaveIn(BaseModel):
    config: dict[str, Any]
    note: str = Field("", max_length=300)
    publish: bool = False


@router.post("", status_code=201)
async def save_agent(body: SaveIn, scope: Scope, factory: Factory, who: CanWrite) -> dict[str, Any]:
    if body.publish and not who.can("agent:publish"):
        raise ApiError(403, "forbidden", "You can save a draft; an owner publishes it.")
    tenant = await _tenant(factory, scope)
    try:
        v = await agents.save_draft(
            factory, tenant.id, _full(tenant, body.config), who.user_id, body.note
        )
        if body.publish:
            v = await agents.publish(factory, tenant.id, v.version, who.user_id)
    except agents.AgentError as exc:
        raise _error(exc) from exc
    await audit.by(
        factory, who, "agent.published" if body.publish else "agent.draft_saved",
        target=f"v{v.version}",
    )  # fmt: skip
    return agents.row(v)


@router.post("/{version}/publish")
async def publish(version: int, scope: Scope, factory: Factory, who: CanPublish) -> dict[str, Any]:
    try:
        v = await agents.publish(factory, scope.tenant_id, version, who.user_id)
    except agents.AgentError as exc:
        raise _error(exc) from exc
    await audit.by(factory, who, "agent.published", target=f"v{version}")
    return agents.row(v)


@router.post("/{version}/rollback")
async def rollback(version: int, scope: Scope, factory: Factory, who: CanPublish) -> dict[str, Any]:
    try:
        v = await agents.rollback(factory, scope.tenant_id, version, who.user_id)
    except agents.AgentError as exc:
        raise _error(exc) from exc
    await audit.by(factory, who, "agent.rolled_back", target=f"v{version}")
    return agents.row(v)


@router.get("/diff")
async def diff(
    scope: Scope,
    factory: Factory,
    who: CanRead,
    a: Annotated[int, Query(ge=1)],
    b: Annotated[int, Query(ge=1)],
) -> list[dict[str, Any]]:
    rows = {v.version: v for v in await agents.list_versions(factory, scope.tenant_id)}
    if a not in rows or b not in rows:
        raise not_found("Version")
    return agents.diff(rows[a].config, rows[b].config)


class PreviewIn(BaseModel):
    config: dict[str, Any] | None = None  # None = the live config


async def _compiled(
    body_config: dict[str, Any] | None,
    scope: Scope,
    factory: Factory,
    settings: SettingsDep,
    platform_layer: bool = True,
) -> prompt_builder.Compiled:
    tenant = await _tenant(factory, scope)
    config = tenant.agent_config or {}
    if body_config is not None:
        try:
            config = agents.validate(_full(tenant, body_config))
        except agents.AgentError as exc:
            raise _error(exc) from exc
    return await agent_studio.compile_config(
        factory, settings, tenant, config, platform_layer=platform_layer
    )


@router.post("/preview")
async def preview(
    body: PreviewIn, scope: Scope, factory: Factory, settings: SettingsDep, who: CanRead
) -> dict[str, Any]:
    # The platform rules are the platform's: clients see everything else.
    compiled = await _compiled(body.config, scope, factory, settings, bool(who.platform_role))
    return agent_studio.preview(compiled)


class Turn(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(min_length=1, max_length=1000)


class PlaygroundIn(BaseModel):
    config: dict[str, Any] | None = None
    messages: list[Turn] = Field(min_length=1, max_length=30)


@router.post("/playground")
async def playground(
    body: PlaygroundIn, scope: Scope, factory: Factory, settings: SettingsDep, who: CanWrite
) -> dict[str, Any]:
    compiled = await _compiled(body.config, scope, factory, settings)
    try:
        return await agent_studio.playground(
            settings, compiled, [m.model_dump() for m in body.messages]
        )
    except agent_studio.StudioError as exc:
        raise _error(exc) from exc


# ---------- knowledge files ----------


def _file(k: KnowledgeFile) -> dict[str, Any]:
    return {
        "id": k.id,
        "filename": k.filename,
        "bytes": k.bytes,
        "status": k.status,
        "characters": len(k.extracted_text or ""),
        "created_at": k.created_at,
    }


@router.get("/knowledge")
async def list_knowledge(scope: Scope, factory: Factory, who: CanRead) -> list[dict[str, Any]]:
    async with factory() as session:
        rows = (
            await session.scalars(
                select(KnowledgeFile)
                .where(KnowledgeFile.tenant_id == scope.tenant_id)
                .order_by(KnowledgeFile.id)
            )
        ).all()
    return [_file(k) for k in rows]


@router.post("/knowledge", status_code=201)
async def upload_knowledge(
    request: Request,
    scope: Scope,
    factory: Factory,
    settings: SettingsDep,
    who: CanWrite,
    filename: Annotated[str, Query(min_length=1, max_length=200)],
) -> dict[str, Any]:
    """The file is the raw request body (no multipart), at most 1 MB."""
    size = int(request.headers.get("content-length") or 0)
    if size > agent_studio.KNOWLEDGE_MAX_BYTES:
        raise ApiError(413, "file_too_large", "Files can be at most 1 MB.")
    data = await request.body()
    name = SAFE_NAME.sub("_", filename).strip() or "file.txt"
    try:
        text = agent_studio.extract_text(name, data)
        agents.guard({"knowledge": text})
    except (agent_studio.StudioError, agents.AgentError) as exc:
        raise _error(exc) from exc
    if not text:
        raise ApiError(422, "empty_file", "This file has no text in it.")
    async with factory() as session:
        count = len(
            (
                await session.scalars(
                    select(KnowledgeFile.id).where(KnowledgeFile.tenant_id == scope.tenant_id)
                )
            ).all()
        )
        if count >= agent_studio.KNOWLEDGE_MAX_FILES:
            raise ApiError(409, "too_many_files", "Remove a file first (at most 20).")
        k = KnowledgeFile(
            tenant_id=scope.tenant_id, filename=name, storage_key="", bytes=len(data),
            extracted_text=text, status="ready",
        )  # fmt: skip
        session.add(k)
        await session.flush()
        k.storage_key = f"t{scope.tenant_id}/knowledge/{k.id}.txt"
        storage.put(settings, k.storage_key, data)
        await session.commit()
        await session.refresh(k)
    call_routing.forget()
    await audit.by(factory, who, "knowledge.uploaded", target=name)
    return _file(k)


@router.delete("/knowledge/{file_id}", status_code=204)
async def delete_knowledge(
    file_id: int, scope: Scope, factory: Factory, settings: SettingsDep, who: CanWrite
) -> None:
    async with factory() as session:
        k = await session.scalar(
            select(KnowledgeFile).where(
                KnowledgeFile.id == file_id, KnowledgeFile.tenant_id == scope.tenant_id
            )
        )
        if k is None:
            raise not_found("File")
        key, name = k.storage_key, k.filename
        await session.delete(k)
        await session.commit()
    if key:
        storage.delete(settings, key)
    call_routing.forget()
    await audit.by(factory, who, "knowledge.deleted", target=name)
