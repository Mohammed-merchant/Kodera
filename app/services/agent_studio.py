"""The client's Agent Settings tools (PLAN.md Phase 6): compile a config into the prompt a call
would get (preview), chat with it without a phone (playground, tools run dry), and turn
uploaded files into knowledge text.

    compiled = await compile_config(factory, settings, tenant, config)
    reply = await playground(settings, compiled, [{"role": "user", "content": "hi"}])
"""

import asyncio
import csv
import io
import json
import math
from typing import Any

import structlog
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.business import agent_config
from app.business import tenants as call_routing
from app.business.appointments import schedule_from_settings
from app.core.config import Settings
from app.db.models import Tenant
from app.services import prompt_builder

log = structlog.get_logger(__name__)
Factory = async_sessionmaker[AsyncSession]

KNOWLEDGE_TYPES = {".txt", ".md", ".csv"}
KNOWLEDGE_MAX_BYTES = 1_000_000
KNOWLEDGE_MAX_FILES = 20
PLAYGROUND_ROUNDS = 3  # model -> tool -> model, at most this many times per message
PLAYGROUND_TIMEOUT = 25.0


class StudioError(Exception):
    def __init__(self, code: str, message: str, status: int = 422) -> None:
        super().__init__(message)
        self.code, self.message, self.status = code, message, status


def estimate_tokens(text: str) -> int:
    """Rough count (about 4 characters a token for English); shown to guide length only."""
    return math.ceil(len(text) / 4)


async def compile_config(
    factory: Factory,
    settings: Settings,
    tenant: Tenant,
    config: dict[str, Any],
    *,
    platform_layer: bool = True,
) -> prompt_builder.Compiled:
    """What a call of this tenant would get with this config, right now. Without the platform
    layer for clients' eyes (the platform rules are the platform's)."""
    call_settings = agent_config.apply(settings, config, tenant_name=tenant.name)
    cfg = agent_config.clean(config)
    layers = await call_routing.prompt_layers(factory)
    if not platform_layer:
        layers = prompt_builder.Layers(base=None, templates=layers.templates)
    key = prompt_builder.template_for(cfg, tenant.industry)
    return prompt_builder.build(
        call_settings,
        cfg,
        key,
        layers,
        schedule_from_settings(call_settings).now(),
        knowledge=await call_routing.knowledge_text(factory, tenant.id),
    )


def preview(compiled: prompt_builder.Compiled) -> dict[str, Any]:
    return {
        "prompt": compiled.text,
        "greeting": compiled.greeting,
        "template": compiled.template,
        "tools": list(compiled.tools),
        "characters": len(compiled.text),
        "tokens": estimate_tokens(compiled.text),
    }


# ---------- playground ----------


def _fn(name: str, description: str, props: dict[str, str], required: list[str]) -> dict[str, Any]:
    return {
        "type": "function",
        "function": {
            "name": name,
            "description": description,
            "parameters": {
                "type": "object",
                "properties": {k: {"type": "string", "description": v} for k, v in props.items()},
                "required": required,
            },
        },
    }


TOOL_SCHEMAS = {
    "check_available_slots": _fn(
        "check_available_slots",
        "Free appointment times on a day.",
        {"date": "The day, YYYY-MM-DD from the calendar."},
        ["date"],
    ),
    "book_appointment": _fn(
        "book_appointment",
        "Book one appointment.",
        {"patient_name": "The caller's name.", "date": "YYYY-MM-DD", "time": "HH:MM"},
        ["patient_name", "date", "time"],
    ),
    "book_appointments": _fn(
        "book_appointments",
        "Book several appointments (a family).",
        {"bookings": "JSON list of {patient_name, date, time}."},
        ["bookings"],
    ),
    "cancel_appointment": _fn(
        "cancel_appointment", "Cancel the caller's appointment.", {"date": "YYYY-MM-DD"}, []
    ),
    "my_appointments": _fn("my_appointments", "The caller's upcoming appointments.", {}, []),
    "take_message": _fn(
        "take_message",
        "Take a message for the team.",
        {"name": "The caller's name.", "message": "What they want."},
        ["name", "message"],
    ),
    "capture_lead": _fn(
        "capture_lead",
        "Save an interested caller for follow-up.",
        {"name": "Name.", "interest": "What they want.", "budget": "Budget.", "timing": "When."},
        ["name", "interest"],
    ),
    "request_callback": _fn(
        "request_callback",
        "The caller wants a person: ask the team to call back.",
        {"name": "Name.", "reason": "Why."},
        ["name", "reason"],
    ),
}


def _dry_run(name: str, args: dict[str, Any]) -> dict[str, Any]:
    """Test mode: nothing is booked or saved. Plausible answers so the conversation goes on."""
    if name == "check_available_slots":
        return {"ok": True, "free": ["10:00", "11:30", "17:00"], "test_mode": True}
    if name == "my_appointments":
        return {"ok": True, "appointments": "none", "test_mode": True}
    return {"ok": True, "message": "Done (test mode: nothing was saved).", "test_mode": True}


async def playground(
    settings: Settings, compiled: prompt_builder.Compiled, messages: list[dict[str, str]]
) -> dict[str, Any]:
    """One agent reply to a typed conversation. Returns the reply and the tools it used."""
    from app.pipeline.services import _client

    chat: list[dict[str, Any]] = [{"role": "system", "content": compiled.text}]
    chat.append({"role": "assistant", "content": compiled.greeting})
    chat += [{"role": m["role"], "content": m["content"]} for m in messages]
    tools = [TOOL_SCHEMAS[t] for t in compiled.tools if t in TOOL_SCHEMAS]
    used: list[dict[str, Any]] = []
    try:
        # llama-server needs no key; the SDK refuses an empty one.
        client = _client(settings.llm_base_url, settings.llm_api_key.get_secret_value() or "none")
        async with asyncio.timeout(PLAYGROUND_TIMEOUT):
            for _ in range(PLAYGROUND_ROUNDS):
                kwargs: dict[str, Any] = {
                    "model": settings.llm_model,
                    "messages": chat,
                    "temperature": 0.0,
                    "extra_body": {"max_tokens": settings.llm_max_tokens},
                }
                if tools:
                    kwargs["tools"] = tools
                resp = await client.chat.completions.create(**kwargs)
                msg = resp.choices[0].message
                calls = msg.tool_calls or []
                if not calls:
                    return {"reply": (msg.content or "").strip(), "tools": used}
                chat.append(msg.model_dump(exclude_none=True))
                for c in calls:
                    name = getattr(c, "function", None) and c.function.name or ""
                    try:
                        args = json.loads(c.function.arguments or "{}")
                    except (ValueError, AttributeError):
                        args = {}
                    result = _dry_run(name, args)
                    used.append({"tool": name, "arguments": args, "result": result})
                    chat.append(
                        {"role": "tool", "tool_call_id": c.id, "content": json.dumps(result)}
                    )
    except TimeoutError as exc:
        raise StudioError("model_timeout", "The model took too long to answer.", 504) from exc
    except StudioError:
        raise
    except Exception as exc:
        log.warning("playground_failed", error=type(exc).__name__)
        raise StudioError(
            "model_unavailable",
            "The voice model server is not reachable right now. Try again in a minute.",
            503,
        ) from exc
    return {"reply": "", "tools": used}


# ---------- knowledge files ----------


def extract_text(filename: str, data: bytes) -> str:
    """Plain text from an uploaded file (txt, md, csv). Raises StudioError for anything else."""
    name = filename.lower()
    ext = name[name.rfind(".") :] if "." in name else ""
    if ext not in KNOWLEDGE_TYPES:
        raise StudioError("unsupported_file", "Upload a .txt, .md or .csv file.")
    if len(data) > KNOWLEDGE_MAX_BYTES:
        raise StudioError("file_too_large", "Files can be at most 1 MB.", 413)
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = data.decode("latin-1")
    if "\x00" in text:
        raise StudioError("unsupported_file", "This does not look like a text file.")
    if ext == ".csv":
        rows = list(csv.reader(io.StringIO(text)))
        if rows:
            head, body = rows[0], rows[1:]
            lines = [
                "; ".join(f"{h.strip()}: {v.strip()}" for h, v in zip(head, r, strict=False) if v)
                for r in body
            ]
            text = "\n".join(line for line in lines if line) or ", ".join(head)
    return text.strip()
