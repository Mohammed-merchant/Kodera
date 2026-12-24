"""How the voice agent behaves for one client, as set in the dashboards.

Stored as JSON in tenants.agent_config. Only the keys someone saved are stored; a missing key
means "use .env" (so tenant 1, the original install, behaves exactly as before until someone
edits it). At the start of each call the stored values are laid over Settings:

    call_settings = apply(settings, tenant.agent_config)
    prompt = build_system_prompt(call_settings, ...) + prompt_addendum(tenant.agent_config)

Who may edit what: developers (super admin console) edit every field; the client's own admins
edit only CLIENT_FIELDS (their business facts, hours and greeting).
"""

import re
from datetime import datetime
from typing import Any, Literal
from zoneinfo import ZoneInfo

from pydantic import BaseModel, Field, field_validator

from app.core.config import Settings

SESSION_RE = re.compile(r"^([01]\d|2[0-3]):[0-5]\d-([01]\d|2[0-3]):[0-5]\d$")


ACTIONS = ("book_appointment", "take_message", "capture_lead", "transfer_to_human", "send_followup")
Action = Literal[
    "book_appointment", "take_message", "capture_lead", "transfer_to_human", "send_followup"
]


class FAQ(BaseModel):
    q: str = Field(min_length=2, max_length=300)
    a: str = Field(min_length=1, max_length=1000)


class AgentConfig(BaseModel):
    """Every field is optional: None (or absent) = keep the .env value."""

    # --- identity and greeting ---
    agent_name: str | None = Field(None, max_length=40)
    business_name: str | None = Field(None, max_length=120)
    contact_person: str | None = Field(None, max_length=100)  # the doctor / owner / manager
    greeting: str | None = Field(None, max_length=400)
    # --- business facts the agent may tell callers ---
    address: str | None = Field(None, max_length=300)
    pricing: str | None = Field(None, max_length=300)
    knowledge: str | None = Field(None, max_length=4000)  # FAQ, policies, services
    # --- hours and booking grid ---
    open_days: list[int] | None = None  # 0 = Monday ... 6 = Sunday
    sessions: list[str] | None = None  # ["10:00-13:00", "17:00-20:00"]
    slot_minutes: int | None = Field(None, ge=5, le=240)
    timezone: str | None = Field(None, max_length=60)  # IANA, e.g. Asia/Kolkata
    # --- behaviour (developers) ---
    tone: Literal["warm", "formal", "concise"] | None = None
    custom_instructions: str | None = Field(None, max_length=4000)
    # Replaces the whole built-in prompt. Placeholders: {agent} {business} {calendar} {today}
    # {now} {address} {pricing} {hours}. Empty = the built-in receptionist prompt.
    system_prompt_override: str | None = Field(None, max_length=20000)
    llm_max_tokens: int | None = Field(None, ge=50, le=2000)
    turn_wait_seconds: float | None = Field(None, ge=0.1, le=2.0)
    idle_seconds: int | None = Field(None, ge=10, le=300)
    noise_suppression: bool | None = None
    # --- the client's own layer of the prompt (PLAN.md 4.1) ---
    template: str | None = Field(None, max_length=40)  # industry template key
    instructions: str | None = Field(None, max_length=6000)  # plain language, the main field
    languages: list[Literal["en", "hi", "gu"]] | None = None
    voice: str | None = Field(None, max_length=40)
    faqs: list[FAQ] | None = Field(None, max_length=50)
    actions: list[Action] | None = None
    transfer_number: str | None = Field(None, max_length=32)
    # Emergencies are moved to this phone during the call (app/services/emergency.py).
    emergency_number: str | None = Field(None, max_length=32)
    # Call each patient this many minutes before their appointment (Twilio). None/False = off.
    reminder_calls: bool | None = None
    reminder_minutes: int | None = Field(None, ge=15, le=1440)
    escalation_rules: list[str] | None = Field(None, max_length=20)
    fallback: Literal["take_message", "transfer", "end_politely"] | None = None
    max_call_seconds: int | None = Field(None, ge=60, le=1800)
    recording: bool | None = None  # None = on (see records()); False = the client turned it off

    @field_validator("emergency_number")
    @classmethod
    def _emergency(cls, v: str | None) -> str | None:
        v = (v or "").strip()
        digits = sum(c.isdigit() for c in v)
        if v and (digits < 8 or any(c not in "+0123456789 ()-" for c in v)):
            raise ValueError(
                "enter the doctor's phone number with country code, e.g. +91 98765 43210"
            )
        return v or None

    @field_validator("open_days")
    @classmethod
    def _days(cls, v: list[int] | None) -> list[int] | None:
        if v is None:
            return v
        if not all(0 <= d <= 6 for d in v):
            raise ValueError("days are 0 (Monday) to 6 (Sunday)")
        return sorted(set(v))

    @field_validator("sessions")
    @classmethod
    def _sessions(cls, v: list[str] | None) -> list[str] | None:
        if v is None:
            return v
        clean = [s.replace(" ", "") for s in v if s.strip()]
        for s in clean:
            if not SESSION_RE.match(s) or s[:5] >= s[6:]:
                raise ValueError(f"'{s}' is not a time range like 10:00-13:00")
        if len(clean) > 6:
            raise ValueError("at most 6 sessions a day")
        return clean

    @field_validator("timezone")
    @classmethod
    def _tz(cls, v: str | None) -> str | None:
        if v:
            try:
                ZoneInfo(v)
            except Exception as exc:
                raise ValueError(f"unknown time zone '{v}'") from exc
        return v or None


CLIENT_FIELDS = frozenset({
    "agent_name", "business_name", "contact_person", "greeting", "address", "pricing",
    "knowledge", "open_days", "sessions", "slot_minutes", "timezone", "template",
    "instructions", "languages", "voice", "faqs", "actions", "transfer_number", "emergency_number",
    "reminder_calls", "reminder_minutes",
    "escalation_rules", "fallback", "max_call_seconds", "recording", "tone",
})  # fmt: skip
ALL_FIELDS = frozenset(AgentConfig.model_fields)


def clean(raw: dict[str, Any] | None) -> AgentConfig:
    """A stored config, tolerant of old or broken values (a bad key is dropped, not fatal)."""
    data = dict(raw or {})
    try:
        return AgentConfig.model_validate(data)
    except Exception:
        good: dict[str, Any] = {}
        for key, value in data.items():
            if key in ALL_FIELDS:
                try:
                    AgentConfig.model_validate({key: value})
                    good[key] = value
                except Exception:
                    continue
        return AgentConfig.model_validate(good)


def merge(
    stored: dict[str, Any] | None, changes: dict[str, Any], allowed: frozenset[str]
) -> dict[str, Any]:
    """Stored config + the allowed changes. A value of None or "" removes the key (back to
    .env). Raises ValueError on a field this user may not change or a bad value."""
    refused = set(changes) - allowed
    if refused:
        raise ValueError(f"not allowed to change: {', '.join(sorted(refused))}")
    out = dict(stored or {})
    for key, value in changes.items():
        if value is None or value == "" or value == []:
            out.pop(key, None)
        else:
            out[key] = value
    validated = AgentConfig.model_validate(out)  # raises on a bad value
    return validated.model_dump(exclude_none=True)


RECORDING_NOTICE = "This call may be recorded. "


def records(cfg: AgentConfig) -> bool:
    """Calls are recorded (and callers told so) unless the client switched it off."""
    return cfg.recording is not False


def _offset_minutes(tz_name: str) -> int | None:
    try:
        offset = datetime.now(ZoneInfo(tz_name)).utcoffset()
    except Exception:
        return None
    return int(offset.total_seconds() // 60) if offset is not None else None


def apply(
    settings: Settings, raw: dict[str, Any] | None, *, tenant_name: str | None = None
) -> Settings:
    """Settings for one call of this client. Unchanged settings object when nothing is set.

    tenant_name: the client's name from the dashboards. The agent says it (greeting, prompt)
    unless the agent settings give their own business name; CLINIC_NAME in .env is the last
    fallback, for a call whose client is not known."""
    cfg = clean(raw)
    update: dict[str, Any] = {}
    if tenant_name and tenant_name.strip() and cfg.business_name is None:
        update["clinic_name"] = tenant_name.strip()
    simple = {
        "agent_name": "agent_name",
        "business_name": "clinic_name",
        "contact_person": "clinic_doctor",
        "greeting": "agent_greeting",
        "address": "clinic_address",
        "pricing": "clinic_fees",
        "slot_minutes": "clinic_slot_minutes",
        "llm_max_tokens": "llm_max_tokens",
        "turn_wait_seconds": "agent_turn_wait_seconds",
        "idle_seconds": "agent_idle_seconds",
        "noise_suppression": "noise_suppression",
        "max_call_seconds": "max_call_seconds",
    }
    for key, field in simple.items():
        value = getattr(cfg, key)
        if value is not None:
            update[field] = value
    if cfg.open_days is not None:
        update["clinic_open_days"] = ",".join(str(d) for d in cfg.open_days)
    if cfg.sessions:
        update["clinic_sessions"] = ",".join(cfg.sessions)
    if cfg.timezone:
        update["clinic_timezone_name"] = cfg.timezone
        if (minutes := _offset_minutes(cfg.timezone)) is not None:
            update["clinic_utc_offset_minutes"] = minutes
    return settings.model_copy(update=update) if update else settings


TONES = {
    "warm": "Sound warm and caring, like a friendly receptionist who knows the callers.",
    "formal": "Sound polite and formal. Use full sentences and address the caller respectfully.",
    "concise": "Be extra brief: answer in as few words as possible, one short sentence.",
}


def prompt_addendum(raw: dict[str, Any] | None) -> str:
    """Added at the END of the built-in prompt (the cached start stays the same)."""
    cfg = clean(raw)
    parts = []
    if cfg.tone:
        parts.append(f"\nTONE: {TONES[cfg.tone]}")
    if cfg.knowledge:
        parts.append(
            "\nMORE FACTS ABOUT THE BUSINESS (you may tell callers these):\n"
            + cfg.knowledge.strip()
        )
    if cfg.custom_instructions:
        parts.append("\nEXTRA INSTRUCTIONS FROM THE BUSINESS:\n" + cfg.custom_instructions.strip())
    return "\n".join(parts)


def render_override(template: str, values: dict[str, str]) -> str:
    """Fill the known {placeholders} only; any other brace in the text stays as written."""
    out = template
    for key, value in values.items():
        out = out.replace("{" + key + "}", value)
    return out
