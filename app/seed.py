"""Development data: 1 super admin and 3 demo clients in different industries, with about 60
days of realistic calls (transcripts, summaries, sentiment, costs), appointments and contacts.

    uv run python -m app.seed            # adds the demo (replaces an earlier demo)
    uv run python -m app.seed --password 'Your-pass-1'

Refuses to run when APP_ENV=production. Tenant 1 (the original install) is left untouched.
Recordings are added in Phase 5 (they need the storage set up).
"""

import argparse
import asyncio
import random
import sys
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.core.config import get_settings
from app.core.passwords import hash_password
from app.db.models import (
    AgentVersion,
    Appointment,
    AuditLog,
    Call,
    CallEvent,
    Contact,
    PhoneNumber,
    Plan,
    Tenant,
    TenantLimits,
    ToolInvocation,
    TranscriptTurn,
    User,
)
from app.db.session import create_session_factory
from app.services.usage import DEFAULT_PLANS

Factory = async_sessionmaker[AsyncSession]
DEFAULT_PASSWORD = "Kodera-demo-2026"
FIRST = [
    "Priya",
    "Rahul",
    "Anjali",
    "Vikram",
    "Sneha",
    "Arjun",
    "Kavya",
    "Rohan",
    "Meera",
    "Aditya",
    "Isha",
    "Karan",
    "Neha",
    "Sanjay",
    "Pooja",
    "Amit",
    "Divya",
    "Nikhil",
    "Farah",
    "Imran",
    "Lakshmi",
    "Gaurav",
    "Tanvi",
    "Harsh",
    "Ritu",
    "Yusuf",
    "Swati",
    "Manish",
]
LAST = [
    "Shah",
    "Mehta",
    "Patel",
    "Rao",
    "Iyer",
    "Nair",
    "Joshi",
    "Desai",
    "Pillai",
    "Kumar",
    "Gupta",
    "Singh",
    "Verma",
    "Bhat",
    "Reddy",
    "Trivedi",
    "Menon",
    "Khan",
    "Sheikh",
    "Das",
]


@dataclass(frozen=True)
class Demo:
    slug: str
    name: str
    industry: str
    plan: str
    number: str
    agent: str
    contact: str
    hours: tuple[int, int]
    volume: int  # calls over 60 days


OLD_DEMO_SLUGS = ("citycare-clinic",)  # renamed demos, removed when the seed runs again
DEMOS = (
    Demo(
        "sunrise-clinic",
        "Sunrise Family Clinic",
        "clinic",
        "growth",
        "+918041237702",
        "Asha",
        "Dr. Meera Sharma",
        (9, 20),
        640,
    ),
    Demo(
        "skyline-realty",
        "Skyline Realty",
        "real_estate",
        "starter",
        "+912261904418",
        "Kabir",
        "Rohit Malhotra",
        (10, 19),
        310,
    ),
    Demo(
        "spice-route-kitchen",
        "Spice Route Kitchen",
        "restaurant",
        "starter",
        "+918067315590",
        "Zoya",
        "Chef Arvind",
        (11, 23),
        455,
    ),
)


def scenario(
    demo: Demo, rnd: random.Random, name: str
) -> tuple[str, list[tuple[str, str]], dict[str, str], str]:
    """(outcome, turns, extracted, summary) for one call of this industry."""
    first = name.split()[0]
    if demo.industry == "clinic":
        reason = rnd.choice(
            [
                "fever since two days",
                "a follow-up after my blood test",
                "knee pain when climbing stairs",
                "my son's cough",
                "a routine check-up",
                "my sugar report",
            ]
        )
        kind = rnd.choices(["book", "info", "cancel", "silent"], [52, 30, 8, 10])[0]
        hello = f"Namaste, {demo.name}, this is {demo.agent}. How can I help you?"
        if kind == "book":
            day, time = (
                rnd.choice(["tomorrow", "Thursday", "Saturday"]),
                rnd.choice(["10:30 AM", "11 AM", "5:30 PM", "6 PM"]),
            )
            turns = [
                ("agent", hello),
                ("caller", f"Hi, I want to see the doctor for {reason}."),
                (
                    "agent",
                    f"Sure. {day.capitalize()} I have 10:30 AM, 11 AM or 5:30 PM. Which suits you?",
                ),
                ("caller", f"{time} is fine."),
                ("agent", "May I have your name, please?"),
                ("caller", f"It's {name}."),
                (
                    "agent",
                    f"Thank you, {first}. You're booked with {demo.contact} {day} at {time}.",
                ),
                ("caller", "Thank you so much."),
            ]
            return (
                "booked",
                turns,
                {"name": name, "intent": "book appointment", "reason": reason},
                f"{name} booked an appointment for {reason} ({day}, {time}).",
            )
        if kind == "info":
            q = rnd.choice(
                [
                    (
                        "What are the consultation fees?",
                        "The consultation is 600 rupees, follow-ups within a week are free.",
                    ),
                    (
                        "Is the clinic open on Sunday?",
                        "We're open Monday to Saturday, 9 AM to 8 PM. Sunday is closed.",
                    ),
                    (
                        "Where exactly is the clinic?",
                        "We're on 4th Cross Road, Indiranagar, next to the Canara Bank ATM.",
                    ),
                ]
            )
            turns = [
                ("agent", hello),
                ("caller", q[0]),
                ("agent", q[1]),
                ("caller", "Okay, thanks. I'll call back to book."),
            ]
            return "info", turns, {"intent": "question", "question": q[0]}, f"Caller asked: {q[0]}"
        if kind == "cancel":
            turns = [
                ("agent", hello),
                ("caller", "I need to cancel my appointment for tomorrow."),
                (
                    "agent",
                    "I've cancelled your appointment for tomorrow at 11 AM. "
                    "Would you like a new time?",
                ),
                ("caller", "No, I'll call again next week."),
            ]
            return (
                "cancelled",
                turns,
                {"intent": "cancel appointment"},
                "Caller cancelled tomorrow's appointment.",
            )
    elif demo.industry == "real_estate":
        kind = rnd.choices(["book", "lead", "info", "silent"], [30, 38, 22, 10])[0]
        bhk, area = (
            rnd.choice(["2 BHK", "3 BHK", "1 BHK"]),
            rnd.choice(["Powai", "Thane West", "Andheri East", "Kharghar"]),
        )
        budget = rnd.choice(["1.2 crore", "85 lakh", "1.6 crore", "65 lakh"])
        hello = f"Good morning, Skyline Realty, {demo.agent} speaking. How may I help?"
        if kind == "book":
            day = rnd.choice(["Saturday at 11 AM", "Sunday at 4 PM", "Friday at 6 PM"])
            turns = [
                ("agent", hello),
                ("caller", f"I saw your {bhk} listing in {area}. Can I visit the site?"),
                (
                    "agent",
                    "Of course. We have site visits on Friday at 6 PM, Saturday at 11 AM "
                    "and Sunday at 4 PM.",
                ),
                ("caller", f"{day.split(' at ')[0]} works."),
                ("agent", "May I have your name?"),
                ("caller", f"{name}."),
                (
                    "agent",
                    f"Done, {first}. Your site visit in {area} is on {day}. "
                    f"Our agent {demo.contact} will meet you there.",
                ),
                ("caller", "Great, thank you."),
            ]
            return (
                "booked",
                turns,
                {"name": name, "intent": "site visit", "property": f"{bhk} {area}"},
                f"{name} booked a site visit for a {bhk} in {area} ({day}).",
            )
        if kind == "lead":
            turns = [
                ("agent", hello),
                ("caller", f"I'm looking for a {bhk} in {area}, budget around {budget}."),
                (
                    "agent",
                    f"We have three {bhk} options in {area} in that range. "
                    f"May I take your name so {demo.contact} can send details?",
                ),
                ("caller", f"Yes, {name}. WhatsApp on this number is fine."),
                (
                    "agent",
                    f"Thank you, {first}. {demo.contact} will message you the options today.",
                ),
            ]
            return (
                "lead",
                turns,
                {"name": name, "intent": "property enquiry", "budget": budget, "area": area},
                f"{name} is looking for a {bhk} in {area}, budget {budget}. "
                "Wants details on WhatsApp.",
            )
        if kind == "info":
            turns = [
                ("agent", hello),
                ("caller", "Do you also handle rentals?"),
                ("agent", "Yes, we handle rentals in Powai, Andheri and Thane, from 11 months."),
                ("caller", "Okay, I'll think about it."),
            ]
            return (
                "info",
                turns,
                {"intent": "question", "question": "rentals"},
                "Caller asked whether rentals are handled.",
            )
    else:  # restaurant
        kind = rnd.choices(["book", "message", "info", "silent"], [48, 12, 30, 10])[0]
        people, when = (
            rnd.choice([2, 4, 6, 3, 8]),
            rnd.choice(["tonight at 8", "Saturday at 1 PM", "Friday at 9 PM", "tomorrow at 7:30"]),
        )
        hello = f"Spice Route Kitchen, this is {demo.agent}. How can I help you?"
        if kind == "book":
            turns = [
                ("agent", hello),
                ("caller", f"I'd like to book a table for {people}, {when}."),
                ("agent", f"A table for {people} {when} is available. Indoor or the terrace?"),
                ("caller", rnd.choice(["Terrace, please.", "Indoor is fine."])),
                ("agent", "May I have a name for the booking?"),
                ("caller", f"{name}."),
                ("agent", f"All set, {first}: a table for {people}, {when}. See you then!"),
            ]
            return (
                "booked",
                turns,
                {"name": name, "intent": "table booking", "party_size": str(people)},
                f"{name} reserved a table for {people}, {when}.",
            )
        if kind == "message":
            turns = [
                ("agent", hello),
                ("caller", "I want to order for a birthday party of 30 people next week."),
                (
                    "agent",
                    f"For large orders our manager {demo.contact} will call you back. "
                    "May I have your name?",
                ),
                ("caller", f"{name}."),
                ("agent", f"Thank you, {first}. {demo.contact} will call you today."),
            ]
            return (
                "message",
                turns,
                {"name": name, "intent": "catering", "party_size": "30"},
                f"{name} wants catering for 30 people next week; callback requested.",
            )
        if kind == "info":
            q = rnd.choice(
                [
                    (
                        "Do you have Jain food?",
                        "Yes, most of our curries can be made Jain. Just tell the server.",
                    ),
                    ("Till what time are you open?", "We're open from 11 AM to 11 PM, every day."),
                    (
                        "Do you have parking?",
                        "Yes, there's valet parking in front of the restaurant.",
                    ),
                ]
            )
            turns = [
                ("agent", hello),
                ("caller", q[0]),
                ("agent", q[1]),
                ("caller", "Okay, thank you."),
            ]
            return "info", turns, {"intent": "question", "question": q[0]}, f"Caller asked: {q[0]}"
    return (
        "silent",
        [("agent", f"Hello, this is {demo.agent}. How can I help you?")],
        {},
        "No one spoke; the caller hung up.",
    )


async def clear_demo(session: AsyncSession, tenant_id: int) -> None:
    calls = select(Call.id).where(Call.tenant_id == tenant_id)
    by_call: tuple[Any, ...] = (TranscriptTurn, CallEvent, ToolInvocation)
    for model in by_call:
        await session.execute(delete(model).where(model.call_id.in_(calls)))
    by_tenant: tuple[Any, ...] = (
        Appointment,
        Contact,
        Call,
        AgentVersion,
        AuditLog,
        User,
        TenantLimits,
    )
    for model in by_tenant:
        await session.execute(delete(model).where(model.tenant_id == tenant_id))
    await session.execute(
        update(PhoneNumber)
        .where(PhoneNumber.tenant_id == tenant_id)
        .values(tenant_id=None, status="available")
    )
    await session.execute(delete(Tenant).where(Tenant.id == tenant_id))


def synth_recording(turns: list[tuple[str, int, int]], rnd: random.Random) -> tuple[bytes, int]:
    """A stereo 8 kHz WAV for review of the call player: speech-like bursts (syllable rhythm, a
    voiced tone plus breath) at each turn's real timings; caller left, agent right. Not a voice."""
    import array
    import io
    import math
    import wave

    rate = 8000
    total_ms = max(e for _, _, e in turns) + 600
    n = total_ms * rate // 1000
    left = array.array("h", bytes(2 * n))
    right = array.array("h", bytes(2 * n))
    for role, start, end in turns:
        ch = left if role == "caller" else right
        f0 = rnd.uniform(110, 150) if role == "caller" else rnd.uniform(190, 230)
        syll = rnd.uniform(3.8, 5.2)
        for i in range(start * rate // 1000, min(n, end * rate // 1000)):
            t = i / rate
            env = max(0.0, math.sin(math.pi * syll * t)) ** 1.5 * (0.6 + 0.4 * math.sin(0.7 * t))
            v = (
                0.55 * math.sin(2 * math.pi * f0 * t)
                + 0.25 * math.sin(4 * math.pi * f0 * t)
                + 0.2 * (rnd.random() - 0.5)
            )
            ch[i] = int(max(-1.0, min(1.0, env * v)) * 9000)
    frames = array.array("h", bytes(4 * n))
    frames[0::2] = left
    frames[1::2] = right
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(frames.tobytes())
    return buf.getvalue(), total_ms


async def seed(
    factory: Factory, password: str, rnd: random.Random, recordings_settings: Any = None
) -> list[tuple[str, str, str]]:
    logins: list[tuple[str, str, str]] = []
    pw = hash_password(password)
    async with factory() as session, session.begin():
        for key, name, price, minutes, concurrent, overage in DEFAULT_PLANS:
            if await session.get(Plan, key) is None:
                session.add(
                    Plan(
                        key=key,
                        name=name,
                        price_month=price,
                        included_minutes=minutes,
                        max_concurrent_calls=concurrent,
                        overage_rate=overage,
                    )
                )
        admin = await session.scalar(select(User).where(User.email == "admin@kodera.dev"))
        if admin is None:
            session.add(
                User(
                    email="admin@kodera.dev",
                    name="Platform Admin",
                    role="super_admin",
                    scope="platform",
                    password_hash=pw,
                )
            )
        else:
            admin.password_hash, admin.active, admin.failed_logins, admin.locked_until = (
                pw,
                True,
                0,
                None,
            )
        logins.append(("Super admin", "admin@kodera.dev", "/admin"))
        slugs = [d.slug for d in DEMOS] + list(OLD_DEMO_SLUGS)
        for old in (await session.scalars(select(Tenant).where(Tenant.slug.in_(slugs)))).all():
            await clear_demo(session, old.id)

    now = datetime.now(UTC)
    for demo in DEMOS:
        tz = ZoneInfo("Asia/Kolkata")
        async with factory() as session, session.begin():
            tenant = Tenant(
                slug=demo.slug,
                name=demo.name,
                industry=demo.industry,
                plan_key=demo.plan,
                status="active",
                timezone="Asia/Kolkata",
                contact_email=f"accounts@{demo.slug}.example",
                agent_config={
                    "business_name": demo.name,
                    "agent_name": demo.agent,
                    "contact_person": demo.contact,
                },
                created_at=now - timedelta(days=75),
            )
            session.add(tenant)
            await session.flush()
            version = AgentVersion(
                tenant_id=tenant.id,
                version=1,
                config=tenant.agent_config,
                status="live",
                note="Demo agent",
            )
            session.add(version)
            await session.flush()
            tenant.live_agent_version_id = version.id
            number = await session.scalar(
                select(PhoneNumber).where(PhoneNumber.number == demo.number)
            )
            if number is None:
                number = PhoneNumber(number=demo.number, provider="exotel", region="IN")
                session.add(number)
            number.tenant_id, number.status, number.label, number.monthly_cost = (
                tenant.id,
                "assigned",
                "Main line",
                99900,
            )
            for role, who in (
                ("tenant_owner", "owner"),
                ("tenant_manager", "manager"),
                ("tenant_viewer", "viewer"),
            ):
                email = f"{who}@{demo.slug}.example"
                session.add(
                    User(
                        email=email,
                        name=f"{rnd.choice(FIRST)} {rnd.choice(LAST)}",
                        role=role,
                        scope="tenant",
                        tenant_id=tenant.id,
                        password_hash=pw,
                        last_login_at=now - timedelta(hours=rnd.randint(1, 200)),
                    )
                )
                logins.append((f"{demo.name} ({role.split('_')[1]})", email, "/app"))
            await _calls(session, tenant, demo, rnd, now, tz, recordings_settings)
    return logins


async def _calls(
    session: AsyncSession,
    tenant: Tenant,
    demo: Demo,
    rnd: random.Random,
    now: datetime,
    tz: ZoneInfo,
    recordings_settings: Any = None,
) -> None:
    from app.services import storage

    recorded = 0
    contacts: dict[str, Contact] = {}
    taken: set[datetime] = set()
    regulars = [f"+9198{rnd.randint(10000000, 99999999)}" for _ in range(demo.volume // 6)]
    for i in range(demo.volume):
        # More calls recently and at busy hours (late morning and early evening).
        day = int(rnd.triangular(0, 60, 0))
        hour = int(rnd.choice([rnd.gauss(11.5, 1.3), rnd.gauss(18, 1.6)]))
        hour = min(max(hour, demo.hours[0]), demo.hours[1] - 1)
        local = (datetime.now(tz) - timedelta(days=day)).replace(
            hour=hour, minute=rnd.randint(0, 59), second=rnd.randint(0, 59), microsecond=0
        )
        started = local.astimezone(UTC)
        if started > now:
            started -= timedelta(days=1)
        phone = (
            rnd.choice(regulars)
            if rnd.random() < 0.35
            else f"+9197{rnd.randint(10000000, 99999999)}"
        )
        name = f"{rnd.choice(FIRST)} {rnd.choice(LAST)}"
        outcome, turns, extracted, summary = scenario(demo, rnd, name)
        missed = outcome == "silent" and rnd.random() < 0.5
        seconds = (
            rnd.randint(6, 20) if outcome == "silent" else rnd.randint(55, 230) + 12 * len(turns)
        )
        sentiment = {
            "booked": rnd.uniform(0.35, 0.95),
            "lead": rnd.uniform(0.2, 0.8),
            "message": rnd.uniform(0.1, 0.7),
            "info": rnd.uniform(-0.2, 0.6),
            "cancelled": rnd.uniform(-0.6, 0.2),
            "silent": 0.0,
        }[outcome]
        label = "positive" if sentiment > 0.25 else "negative" if sentiment < -0.15 else "neutral"
        minutes = (seconds + 59) // 60
        call = Call(
            tenant_id=tenant.id,
            provider="exotel",
            provider_call_id=f"demo-{demo.slug}-{i}",
            direction="inbound",
            from_number=phone,
            to_number=demo.number,
            status="completed",
            started_at=started,
            ended_at=started + timedelta(seconds=seconds),
            duration_seconds=seconds,
            outcome=outcome,
            turn_count=len(turns),
            avg_response_ms=rnd.randint(610, 1380),
            missed=missed,
            end_reason="caller hung up",
            agent_version_id=tenant.live_agent_version_id,
            summary=None if outcome == "silent" else summary,
            extracted=extracted,
            sentiment=None if outcome == "silent" else round(sentiment, 2),
            sentiment_label=None if outcome == "silent" else label,
            tags=[{"lead": "hot-lead", "message": "callback"}.get(outcome)]
            if outcome in ("lead", "message")
            else [],
            reviewed_at=started + timedelta(hours=3) if day > 3 and rnd.random() < 0.6 else None,
            cost_telephony=60 * minutes,
            cost_stt=8 * minutes,
            cost_llm=14 * minutes,
            cost_tts=10 * minutes,
        )
        session.add(call)
        await session.flush()
        offset = 0
        timings: list[tuple[str, int, int]] = []
        for role, text in turns:
            length = 900 + 55 * len(text)
            reply = rnd.randint(620, 1350) if role == "agent" and offset else None
            session.add(
                TranscriptTurn(
                    tenant_id=tenant.id,
                    call_id=call.id,
                    role=role,
                    text=text,
                    start_ms=offset,
                    end_ms=offset + length,
                    created_at=started + timedelta(milliseconds=offset),
                    response_ms=reply,
                    stt_ms=reply and int(reply * 0.28),
                    llm_ms=reply and int(reply * 0.47),
                    tts_ms=reply and int(reply * 0.25),
                )
            )
            timings.append((role, offset, offset + length))
            offset += length + rnd.randint(250, 900)
        # A few recent calls per client get a review recording (seed command only, not tests).
        if recordings_settings is not None and recorded < 3 and outcome != "silent" and day < 10:
            data, ms = synth_recording(timings, rnd)
            key = f"t{tenant.id}/recordings/{call.id}.wav"
            storage.put(recordings_settings, key, data)
            call.recording_key, call.recording_duration_ms = key, ms
            recorded += 1
        if outcome == "booked":
            slot = (started + timedelta(days=rnd.randint(1, 5))).replace(
                minute=rnd.choice([0, 30]), second=0
            )
            while slot in taken:
                slot += timedelta(minutes=30)
            taken.add(slot)
            status = (
                "booked"
                if slot > now
                else rnd.choices(["completed", "no_show", "cancelled"], [80, 12, 8])[0]
            )
            session.add(
                Appointment(
                    tenant_id=tenant.id,
                    patient_name=name,
                    phone=phone,
                    slot_start=slot,
                    status=status,
                    reason=extracted.get("reason")
                    or extracted.get("property")
                    or (
                        f"Table for {extracted['party_size']}"
                        if "party_size" in extracted
                        else None
                    ),
                    doctor=demo.contact if demo.industry == "clinic" else "",
                    source="local",
                    booked_via_call=call.provider_call_id,
                    call_id=call.id,
                    created_at=started,
                )
            )
            session.add(
                ToolInvocation(
                    tenant_id=tenant.id,
                    call_id=call.id,
                    tool="book_appointment",
                    arguments={"slot": slot.isoformat()},
                    result="ok",
                    ok=True,
                    duration_ms=rnd.randint(40, 180),
                    created_at=started,
                )
            )
        if outcome != "silent":
            c = contacts.get(phone)
            if c is None:
                c = Contact(
                    tenant_id=tenant.id,
                    phone=phone,
                    source="call",
                    call_count=0,
                    created_at=started,
                    name="",
                )
                contacts[phone] = c
                session.add(c)
            c.call_count += 1
            if c.last_contact_at is None or started > c.last_contact_at:
                c.last_contact_at, c.last_call_id = started, call.id
            if extracted.get("name") and not c.name:
                c.name = extracted["name"]
            if outcome == "booked":
                c.status = "converted"
            elif outcome in ("lead", "message") and c.status == "new":
                c.status = rnd.choice(["new", "contacted"])
            if outcome == "lead" and day > 20 and c.status != "converted" and rnd.random() < 0.3:
                c.status = "lost"
    for c in list(contacts.values())[:6]:
        c.notes = rnd.choice(
            [
                "Prefers WhatsApp.",
                "Asked for a callback after 6 PM.",
                "Regular customer, family of four.",
                "Interested in the corner unit.",
            ]
        )


async def main(argv: list[str]) -> None:
    args = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    args.add_argument("--password", default=DEFAULT_PASSWORD, help="password for every demo login")
    args.add_argument("--random-seed", type=int, default=2026)
    opts = args.parse_args(argv)
    settings = get_settings()
    if settings.app_env == "production":
        sys.exit("Refusing to seed demo data in production.")
    engine = create_async_engine(settings.migrations_database_url or settings.database_url)
    try:
        logins = await seed(
            create_session_factory(engine), opts.password, random.Random(opts.random_seed), settings
        )
    finally:
        await engine.dispose()
    print("\nDemo data ready. Every login uses the password:", opts.password)
    for label, email, home in logins:
        print(f"  {label:<38} {email:<44} {home}")


if __name__ == "__main__":
    asyncio.run(main(sys.argv[1:]))
