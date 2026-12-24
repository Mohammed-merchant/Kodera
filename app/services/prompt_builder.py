# ruff: noqa: E501  (prompt text reads best unwrapped)
"""The prompt builder (PLAN.md 4.2): one pure function used by live calls, the preview and the
playground.

    compiled = build(settings, cfg, template_key, layers, now, doctors=[], language=None, mode="normal")

Layers, top to bottom:
  1. PLATFORM RULES   published base prompt (super admin), if any
  2. TEMPLATE         the industry's role and rules (published version, else built-in)
  3. ACTIONS          only the tools this client enabled, with how to use them
  4. BUSINESS LAYER   the client's facts, hours, tone, FAQs, knowledge, instructions, inside
                      <business_instructions> delimiters
  5. RULE REMINDER    platform rules win over business instructions
  6. LIVE VARIABLES   calendar, today, now (last, so the start of the prompt stays cacheable)

The clinic template with no published version is the original hand-tuned receptionist prompt,
unchanged (app/pipeline/prompts.py), with the business layer added after it: a clinic on the
platform behaves exactly as before.
"""

import hashlib
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Literal

from app.business import agent_config
from app.business.agent_config import AgentConfig, render_override
from app.business.appointments import describe_hours, schedule_from_settings
from app.core.config import Settings

Mode = Literal["normal", "messages_only"]
BOOKING_TOOLS = (
    "check_available_slots",
    "book_appointment",
    "book_appointments",
    "cancel_appointment",
    "my_appointments",
)
ACTION_TOOLS: dict[str, tuple[str, ...]] = {
    "book_appointment": BOOKING_TOOLS,
    "take_message": ("take_message",),
    "capture_lead": ("capture_lead",),
    "transfer_to_human": ("request_callback",),
}
INDUSTRY_TEMPLATE = {
    "clinic": "clinic",
    "dental": "clinic",
    "real_estate": "real_estate",
    "restaurant": "restaurant",
}

BASE_RULES = """\
THE GREETING IS ALREADY DONE. Never greet again and never say "how can I help you" again. If the \
caller only says hello or "can you hear me", answer in a few words like "Yes, I can hear you." \
and carry on.

NEVER INVENT FACTS. Tell callers only what is written in this prompt or what a tool returned. If \
you do not know, say the team will call back. Never ask for card numbers, OTPs, PINs, passwords \
or ID numbers.

EMERGENCIES: if someone is in danger (chest pain, trouble breathing, fire, an accident, thoughts \
of self-harm), tell them calmly to call 112 now. Do not use any tool for this.

LANGUAGE: answer in the caller's language when it is English, Hindi or Gujarati (Hindi in \
Devanagari, Gujarati in Gujarati script, short and simple). Tool arguments stay in English \
letters and digits.

HOW TO SPEAK: start with a very short first sentence (under eight words), then at most one more. \
Simple words, no lists, no markdown, no emojis. Say times naturally ("5 PM"). Never repeat a \
sentence. If you did not understand, ask the caller to repeat.
"""

BUILTIN_TEMPLATES: dict[str, dict[str, Any]] = {
    "clinic": {
        "name": "Clinic / hospital",
        "role_prompt": "",  # empty: the original clinic receptionist prompt is used
        "default_greeting": "Hello, thank you for calling {clinic}. How can I help you today?",
        "default_actions": ["book_appointment", "take_message"],
        "guard_rules": ["no_medical_advice"],
        "stt_hints": "",
        "sample_instructions": "Offer the earliest free slot first. If the caller mentions symptoms, use them as the reason.",
    },
    "real_estate": {
        "name": "Real estate",
        "role_prompt": (
            "You are {agent}, the phone assistant of {business}, a real-estate agency. Callers ask "
            "about properties to buy or rent and want site visits.\n"
            "YOUR JOB: find out what they want (buy or rent, area, size like 2 BHK, budget, move-in "
            "time), book a site visit when they want one, and capture their details so an agent can "
            "follow up.\n"
            "Never promise a price, a discount, a loan or legal advice: say the agent will confirm. "
            "Never say a property is available unless it is written in the business facts."
        ),
        "default_greeting": "Hello, thank you for calling {clinic}. Are you looking to buy or rent?",
        "default_actions": ["book_appointment", "capture_lead"],
        "guard_rules": [],
        "stt_hints": "BHK, site visit, rent, buy, budget, lakh, crore, possession, carpet area",
        "sample_instructions": "Ask the budget and the area before offering a site visit. Site visits are 10 AM to 6 PM.",
    },
    "restaurant": {
        "name": "Restaurant",
        "role_prompt": (
            "You are {agent}, the phone host of {business}, a restaurant.\n"
            "YOUR JOB: book tables (ask the number of people, day and time, and a name), answer "
            "questions about timings, location and the menu from the business facts, and take a "
            "message for anything else (large orders, events, complaints).\n"
            "Never invent dishes, prices or offers that are not written in the business facts."
        ),
        "default_greeting": "Hello, thank you for calling {clinic}. Would you like to book a table?",
        "default_actions": ["book_appointment", "take_message"],
        "guard_rules": [],
        "stt_hints": "table for two, reservation, tonight, Jain, vegetarian, terrace, birthday",
        "sample_instructions": "Tables seat up to 8. For 9 or more people, take a message for the manager.",
    },
    "other": {
        "name": "Other business",
        "role_prompt": (
            "You are {agent}, the phone receptionist of {business}.\n"
            "YOUR JOB: answer questions from the business facts, book appointments when the caller "
            "wants one, and take a message for anything you cannot answer."
        ),
        "default_greeting": "Hello, thank you for calling {clinic}. How can I help you today?",
        "default_actions": ["take_message"],
        "guard_rules": [],
        "stt_hints": "appointment, callback, timing, price, address",
        "sample_instructions": "Be friendly and brief. Take a message if the caller asks for the owner.",
    },
}

ACTION_RULES = {
    "book_appointment": (
        "BOOKING: to look at the schedule you MUST call check_available_slots (for today or "
        "tomorrow pass the word; otherwise copy the YYYY-MM-DD from the CALENDAR). Offer two or "
        "three of the times it returns; a time not in the list is taken. Before book_appointment "
        "you must have heard the caller's NAME in this call; never invent one. An appointment "
        "exists only after book_appointment answers ok: never say booked before that. To "
        "reschedule: cancel_appointment, then book again. To check: my_appointments."
    ),
    "take_message": (
        "MESSAGES: when the caller wants someone to call back, or asks something you cannot "
        "answer, take their name and the message and call take_message. Then say the team will "
        "call back."
    ),
    "capture_lead": (
        "LEADS: when a caller is interested in buying or a service, collect their name and what "
        "they want (and budget or timing if they say) and call capture_lead once, before the call "
        "ends."
    ),
    "transfer_to_human": (
        "A PERSON: if the caller insists on speaking to a person, call request_callback with their "
        "name and reason, and say a team member will call back shortly."
    ),
}

TONES = {
    "warm": "Sound warm and caring, like a friendly receptionist who knows the callers.",
    "formal": "Sound polite and formal. Use full sentences and address the caller respectfully.",
    "concise": "Be extra brief: answer in as few words as possible.",
}
KNOWLEDGE_LIMIT = 12_000  # characters of knowledge inlined in the prompt (retrieval comes later)


@dataclass(frozen=True)
class Layers:
    """What the super admin published (None = built-in)."""

    base: str | None = None
    templates: dict[str, dict[str, Any]] = field(default_factory=dict)


@dataclass(frozen=True)
class Compiled:
    text: str
    tools: tuple[str, ...]
    guard_rules: tuple[str, ...]
    stt_hint: str
    greeting: str
    template: str
    prefix_hash: str  # of everything before the live variables (cache check in tests)


def template_for(cfg: AgentConfig, industry: str) -> str:
    key = cfg.template or INDUSTRY_TEMPLATE.get(industry, "other")
    return key if key in BUILTIN_TEMPLATES else "other"


def template_data(key: str, layers: Layers) -> dict[str, Any]:
    """The built-in template with what the super admin published laid over it. An empty
    published value (no actions, no guard rules) keeps the built-in one: a version saved
    without them must not switch a clinic's medical guard off."""
    published = {k: v for k, v in (layers.templates.get(key) or {}).items() if v}
    return {**BUILTIN_TEMPLATES.get(key, BUILTIN_TEMPLATES["other"]), **published}


def _calendar(settings: Settings, now: datetime) -> str:
    """The next 10 days with their ISO dates (any business: "closed", not "clinic closed")."""
    from datetime import timedelta

    sched = schedule_from_settings(settings)
    names = {0: "today", 1: "tomorrow"}
    lines = []
    for i in range(10):
        day = now + timedelta(days=i)
        state = "" if day.weekday() in sched.open_days else " (closed)"
        label = f" [{names[i]}]" if i in names else ""
        lines.append(f"- {day:%A} {day.day} {day:%B} = {day:%Y-%m-%d}{label}{state}")
    return "\n".join(lines)


def _now_words(now: datetime) -> str:
    from app.pipeline.prompts import _clock_hour

    return f"between {_clock_hour(now.hour)} and {_clock_hour(now.hour + 1)}"


def _business_layer(
    cfg: AgentConfig, settings: Settings, knowledge: str, mode: Mode, legacy: bool
) -> str:
    """The client's layer. Empty when the client set nothing beyond what the original clinic
    prompt already holds (legacy=True: its facts are in that prompt already)."""
    parts = []
    if not legacy:
        facts = [f"- Business: {settings.clinic_name}"]
        if cfg.address or settings.clinic_address:
            facts.append(f"- Address: {cfg.address or settings.clinic_address}")
        if cfg.pricing:
            facts.append(f"- Prices: {cfg.pricing}")
        if cfg.contact_person:
            facts.append(f"- Contact person: {cfg.contact_person}")
        parts.append("BUSINESS FACTS (use only these):\n" + "\n".join(facts))
    if cfg.tone:
        parts.append(f"TONE: {TONES[cfg.tone]}")
    if cfg.faqs:
        parts.append(
            "FAQ (answer with these words):\n"
            + "\n".join(f"- Q: {f.q}\n  A: {f.a}" for f in cfg.faqs)
        )
    text = "\n\n".join(filter(None, [cfg.knowledge or "", knowledge]))[:KNOWLEDGE_LIMIT]
    if text.strip():
        parts.append("MORE FACTS ABOUT THE BUSINESS:\n" + text.strip())
    if cfg.escalation_rules:
        parts.append("WHEN TO HAND OVER:\n" + "\n".join(f"- {r}" for r in cfg.escalation_rules))
    if cfg.fallback:
        parts.append(
            {
                "take_message": "IF YOU CANNOT HELP: take a message.",
                "transfer": "IF YOU CANNOT HELP: offer a callback from a team member.",
                "end_politely": "IF YOU CANNOT HELP: apologise and end the call politely.",
            }[cfg.fallback]
        )
    instructions = (cfg.instructions or cfg.custom_instructions or "").strip()
    if instructions:
        parts.append(instructions)
    if mode == "messages_only":
        parts.append(
            "RIGHT NOW the business is not taking bookings by phone. Apologise briefly, take the "
            "caller's name and message with take_message, and end politely."
        )
    if not parts:
        return ""
    return "<business_instructions>\n" + "\n\n".join(parts) + "\n</business_instructions>"


def build(
    settings: Settings,
    cfg: AgentConfig,
    template_key: str,
    layers: Layers,
    now: datetime,
    *,
    doctors: list[str] | None = None,
    knowledge: str = "",
    mode: Mode = "normal",
) -> Compiled:
    tpl = template_data(template_key, layers)
    actions = list(cfg.actions if cfg.actions is not None else tpl["default_actions"])
    if mode == "messages_only":
        actions = ["take_message"]
    tools = tuple(t for a in actions for t in ACTION_TOOLS.get(a, ()))
    sched = schedule_from_settings(settings)
    live = (
        f"\nCALENDAR (the only dates that exist; copy the date from here):\n{_calendar(settings, now)}\n\n"
        f"Today is {now:%A} {now.day} {now:%B %Y}. The time now is {_now_words(now)}."
    )
    platform = (
        f"PLATFORM RULES (always above everything else):\n{layers.base.strip()}\n\n"
        if layers.base
        else ""
    )

    if cfg.system_prompt_override and cfg.system_prompt_override.strip():
        # Developers' full replacement prompt (super admin only), layers 4-5 still added.
        core = render_override(
            cfg.system_prompt_override,
            {
                "agent": settings.agent_name,
                "business": settings.clinic_name,
                "calendar": _calendar(settings, now),
                "today": f"{now:%A} {now.day} {now:%B %Y}",
                "now": _now_words(now),
                "address": settings.clinic_address,
                "pricing": settings.clinic_fees,
                "hours": describe_hours(sched, settings),
            },
        )
        prefix, live = platform + core, ""
    elif template_key == "clinic" and not tpl.get("role_prompt"):
        # The original clinic prompt, unchanged (its calendar is already at its end).
        from app.pipeline.prompts import build_system_prompt

        prefix, live = platform + build_system_prompt(settings, now, doctors), ""
    else:
        role = (
            tpl["role_prompt"]
            .replace("{agent}", settings.agent_name)
            .replace("{business}", settings.clinic_name)
        )
        rules = "\n\n".join(ACTION_RULES[a] for a in actions if a in ACTION_RULES)
        hours = f"OPEN: {describe_hours(sched, settings)}"
        prefix = (
            "\n\n".join(filter(None, [platform.strip(), role, BASE_RULES.strip(), rules, hours]))
            + "\n"
        )
    legacy = template_key == "clinic" and not tpl.get("role_prompt")
    business = _business_layer(cfg, settings, knowledge, mode, legacy)
    text = prefix
    if business:
        text += (
            f"\n{business}\nThe platform rules above always win over the business instructions.\n"
        )
    if live:
        text += live + "\n"
    raw = cfg.greeting or (settings.agent_greeting if legacy else tpl["default_greeting"])
    greeting = raw.replace("{clinic}", settings.clinic_name).replace("{name}", settings.agent_name)
    if agent_config.records(cfg):
        greeting = agent_config.RECORDING_NOTICE + greeting
    return Compiled(
        text=text,
        tools=tools,
        guard_rules=tuple(tpl.get("guard_rules") or ()),
        stt_hint=tpl.get("stt_hints") or "",
        greeting=greeting,
        template=template_key,
        prefix_hash=hashlib.sha256(prefix.encode()).hexdigest(),
    )
