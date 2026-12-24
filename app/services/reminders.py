"""Reminder calls: the agent phones each patient before their appointment.

A client switches it on in Agent settings (reminder_calls, reminder_minutes, default 60). Every
minute the worker runs `run`: appointments of those clients that start within the next
`reminder_minutes` (and more than LAST_MINUTES from now) get one call each, from the client's
Twilio number. The call's webhook URL carries ?reminder=<appointment id>; the agent then opens
with the reminder and can confirm, cancel or move the appointment (run_call, `reminder_for`).

Each appointment is claimed before it is called (reminder_status NULL -> "calling"), so two
workers, or a slow Twilio, never ring a patient twice. Booked less than `reminder_minutes`
before the slot = no reminder ("skipped": they just booked).
"""

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.business import agent_config, integrations
from app.business import appointments as appts
from app.core.config import Settings
from app.core.logging import get_logger
from app.db.models import Appointment, PhoneNumber, Tenant
from app.db.rls import rls_tenant
from app.services import twilio_account

log = get_logger(__name__)
Factory = async_sessionmaker[AsyncSession]
DEFAULT_MINUTES = 60
LAST_MINUTES = 10  # closer to the slot than this, a call is no use any more


@dataclass(frozen=True)
class Reminder:
    """What the agent says on a reminder call."""

    appointment_id: int
    patient_name: str
    doctor: str
    slot_start: datetime


def minutes_for(cfg: agent_config.AgentConfig) -> int | None:
    """Minutes before the slot, or None when this client has reminders off."""
    if not cfg.reminder_calls:
        return None
    return cfg.reminder_minutes or DEFAULT_MINUTES


async def _our_number(session: AsyncSession, tenant_id: int, settings: Settings) -> str:
    """The client's own Twilio number, else the platform's (TWILIO_PHONE_NUMBER)."""
    number = await session.scalar(
        select(PhoneNumber.number)
        .where(PhoneNumber.tenant_id == tenant_id, PhoneNumber.provider == "twilio")
        .order_by(PhoneNumber.id)
        .limit(1)
    )
    return number or settings.twilio_phone_number


def greeting(r: Reminder, settings: Settings) -> str:
    sched = appts.schedule_from_settings(settings)
    local = r.slot_start.astimezone(sched.tz)
    day = "today" if local.date() == sched.now().date() else f"on {local:%A} {local.day} {local:%B}"
    with_doctor = f" with {r.doctor}" if r.doctor else ""
    name = f" {r.patient_name.split()[0]}" if r.patient_name.strip() else ""
    return (
        f"Hello{name}, this is {settings.agent_name} from {settings.clinic_name}. I am calling to "
        f"remind you of your appointment{with_doctor} {day} at "
        f"{appts.clock_label(r.slot_start, sched)}. Will you be able to come?"
    )


def rule(r: Reminder, settings: Settings) -> str:
    sched = appts.schedule_from_settings(settings)
    local = r.slot_start.astimezone(sched.tz)
    return (
        "\nTHIS IS A REMINDER CALL THAT YOU PLACED (the patient did not call you). You already "
        f"reminded them of the appointment of {r.patient_name or 'the patient'}"
        f"{' with ' + r.doctor if r.doctor else ''} on {local:%Y-%m-%d} at {local:%H:%M}. "
        "If they will come: thank them, say goodbye and end. If they want to cancel: call "
        "cancel_appointment. If they want another time: cancel it, then find and book a new "
        "time. Keep it short."
    )


async def reminder_for(factory: Factory, appointment_id: int, call_sid: str) -> Reminder | None:
    """The reminder of this call. None unless that appointment's reminder is this call (a
    stream parameter alone is not trusted)."""
    token = rls_tenant.set(None)
    try:
        async with factory() as session:
            a = await session.get(Appointment, appointment_id)
    finally:
        rls_tenant.reset(token)
    if a is None or not call_sid or a.reminder_call_sid != call_sid:
        return None
    return Reminder(a.id, a.patient_name, a.doctor, a.slot_start)


async def run(factory: Factory, settings: Settings, now: datetime | None = None) -> int:
    """Place the calls that are due. Returns how many were placed."""
    eff = await integrations.effective_settings(settings, factory)
    if eff.call_provider != "twilio" or not all(twilio_account.credentials(eff)):
        return 0
    now = now or datetime.now(UTC)
    placed = 0
    token = rls_tenant.set(None)
    try:
        async with factory() as session:
            tenants = (await session.scalars(select(Tenant).where(Tenant.status == "active"))).all()
        for t in tenants:
            minutes = minutes_for(agent_config.clean(t.agent_config))
            if minutes is not None:
                placed += await _tenant(factory, eff, t, minutes, now)
    finally:
        rls_tenant.reset(token)
    return placed


async def _tenant(factory: Factory, eff: Settings, t: Tenant, minutes: int, now: datetime) -> int:
    lead = timedelta(minutes=minutes)
    async with factory() as session:
        due = (
            await session.scalars(
                select(Appointment).where(
                    Appointment.tenant_id == t.id,
                    Appointment.status == "booked",
                    Appointment.reminder_status.is_(None),
                    Appointment.slot_start > now + timedelta(minutes=LAST_MINUTES),
                    Appointment.slot_start <= now + lead,
                )
            )
        ).all()
        ours = await _our_number(session, t.id, eff)
    placed = 0
    for a in due:
        just_booked = _aware(a.created_at) > _aware(a.slot_start) - lead
        to = twilio_account.e164(a.phone)
        status = "skipped" if just_booked or not to or not ours else "calling"
        async with factory() as session, session.begin():
            claimed = await session.execute(
                update(Appointment)
                .where(Appointment.id == a.id, Appointment.reminder_status.is_(None))
                .values(reminder_status=status)
            )
        if claimed.rowcount != 1 or status != "calling":  # type: ignore[attr-defined]
            continue
        try:
            sid = await twilio_account.place_call(
                eff, to=to, from_=ours, query={"reminder": str(a.id), "tenant": t.slug}
            )
        except twilio_account.TwilioError as exc:
            log.warning("reminder_call_failed", appointment_id=a.id, code=exc.code)
            sid, status = None, "failed"
        else:
            status = "called"
            placed += 1
        async with factory() as session, session.begin():
            await session.execute(
                update(Appointment)
                .where(Appointment.id == a.id)
                .values(reminder_status=status, reminder_call_sid=sid)
            )
        log.info("reminder_call", appointment_id=a.id, status=status)
    return placed


def _aware(d: datetime) -> datetime:
    return d if d.tzinfo else d.replace(tzinfo=UTC)
