"""Tools the voice agent can call during a call: check slots, book, cancel, list.

Each tool answers with a small dict. The `message` field is plain words the agent can say.
The agent must only confirm a booking after the tool returned ok=True.
"""

import difflib
import functools
import inspect
import json
import re
import time
from datetime import datetime
from typing import Any

import structlog
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.business import appointments as appts
from app.business.booking_backend import BookingBackend, DoctorNeeded, make_backend
from app.core import metrics
from app.core.config import Settings
from app.core.privacy import mask_number

log = structlog.get_logger(__name__)

MAX_GROUP_BOOKINGS = 10  # one call books at most this many (a family, not a whole school)


class GroupBooking(BaseModel):
    """One patient in a book_appointments call."""

    patient_name: str = Field(description="The patient's name, as the caller said it.")
    date: str = Field(description="The day as YYYY-MM-DD, or the word today or tomorrow.")
    time: str = Field(description="The slot time as returned by check_available_slots, like 17:15.")
    reason: str = Field(
        "", description="What the caller already said about why (symptoms...). Never ask for it."
    )
    doctor: str = Field("", description="Optional. Doctor or specialty (Dr. Chen, heart).")


def build_tools(
    settings: Settings,
    factory: async_sessionmaker[AsyncSession],
    *,
    caller_number: str,
    call_sid: str,
    recorder: Any = None,
    backend: BookingBackend | None = None,
    allowed: tuple[str, ...] | None = None,
    transfer: Any = None,
    opt_out: Any = None,
) -> list[Any]:
    """transfer: app/services/emergency.make_transfer's function. Given, the agent gets the
    transfer_to_doctor tool whatever the allowed list says (it is a safety feature)."""
    """The tools as LiveKit function tools. Each returns JSON text for the model to read."""
    # Imported here so the rest of the app does not load LiveKit.
    from livekit.agents import function_tool

    sched = appts.schedule_from_settings(settings)
    backend = backend or make_backend(settings, factory)
    caller_phone = appts.normalize_phone(caller_number)

    def bad(message: str) -> dict[str, Any]:
        return {"ok": False, "message": message}

    def name_was_heard(name: str) -> bool:
        """Did the caller actually say this name? A small model likes to invent one ("Rajesh").
        Spelling from speech-to-text varies, so a close match is enough. Names written in another
        script than what the caller spoke cannot be compared, so those pass."""
        if recorder is None or not hasattr(recorder, "caller_words"):
            return True
        heard: set[str] = recorder.caller_words
        tokens = [t for t in re.findall(r"\w+", name.lower()) if len(t) >= 2]
        if not tokens or not heard:
            return False
        spoken = [h for h in heard if h.isascii() == tokens[0].isascii()]
        if not spoken:
            return True  # e.g. caller spoke Hindi, name written in English letters
        return any(difflib.get_close_matches(t, spoken, n=1, cutoff=0.6) for t in tokens)

    def past_day(day: Any) -> dict[str, Any]:
        today = sched.now()
        return bad(
            f"{day:%A} {day.day} {day:%B} has already passed. Today is {today:%A} {today.day} "
            f"{today:%B}. Ask the caller which day they mean, and use the CALENDAR dates."
        )

    def guarded(fn: Any) -> Any:
        """Make a LiveKit tool. If it breaks (database down...), tell the agent so it never
        invents an answer."""

        allowed = set(inspect.signature(fn).parameters)

        @functools.wraps(fn)
        async def wrapper(*args: Any, **kwargs: Any) -> str:
            try:
                # Small models sometimes add arguments the tool does not have; ignore them.
                extra = set(kwargs) - allowed
                if extra:
                    log.warning("tool_extra_arguments", tool=fn.__name__, ignored=sorted(extra))
                began = time.monotonic()
                result = await fn(*args, **{k: v for k, v in kwargs.items() if k in allowed})
                if recorder is not None:  # the tool log (saved with the call; values not kept)
                    await recorder.add_event(
                        "tool",
                        tool=fn.__name__,
                        ok=bool(result.get("ok", True)),
                        arguments=sorted(k for k in kwargs if k in allowed),
                        duration_ms=round((time.monotonic() - began) * 1000),
                    )
            except Exception:
                log.exception("appointment_tool_failed", tool=fn.__name__, call_sid=call_sid)
                result = bad(
                    "The booking system is not working right now. Say sorry, say the clinic "
                    "staff will call back to confirm, and do not promise any booking."
                )
            return json.dumps(result, ensure_ascii=False)

        return function_tool(wrapper)

    @guarded
    async def check_available_slots(date: str, time: str = "", doctor: str = "") -> dict[str, Any]:
        """Look up ALL the free appointment times of one day, or check one specific time.

        Args:
            date: The day as YYYY-MM-DD, or the word today or tomorrow.
            time: Optional. A time the caller asked for (17:00 or 5 PM), to check just that one.
            doctor: Optional. The doctor or specialty asked for (Dr. Chen, heart...).
        """
        day = appts.parse_day(date, sched)
        if day is None:
            return bad("Ask the caller for a clear date.")
        if day < sched.now().date():
            return past_day(day)
        try:
            free = await backend.free_slots(day, doctor=doctor)
        except DoctorNeeded as exc:
            return bad(str(exc))
        if recorder is not None:
            recorder.checked = True  # the agent has looked: it may now talk about availability
        if not free:
            closed = backend.is_closed(day)
            msg = "The clinic is closed that day." if closed else "No free slots left that day."
            return bad(msg)
        result: dict[str, Any] = {
            "ok": True,
            "date": day.isoformat(),
            "weekday": f"{day:%A}",
            "slot_minutes": sched.slot_minutes,
            # Everything is returned, so the agent can answer "is 5 PM free?" without guessing.
            "free_times": [f"{x:%H:%M}" for x in free],
            "free_ranges_to_say": appts.spoken_ranges(free, sched),
            "note": "These are ALL the free times that day. Any time not in the list is taken.",
        }
        clock = appts.parse_clock(time) if time else None
        if clock is not None:
            wanted = datetime.combine(day, clock, tzinfo=sched.tz)
            label = appts.clock_label(wanted, sched)
            near = [
                appts.clock_label(x, sched) for x in appts.nearest(free, wanted, 3) if x != wanted
            ]
            if wanted in free:
                answer = f"{label} on {day:%A} IS FREE. Book it once you know the patient's name."
            else:
                answer = f"{label} on {day:%A} is NOT free. Nearest free times: {', '.join(near)}."
            # A short, plain answer first: small models misread long lists.
            result = {
                "ok": True,
                "date": day.isoformat(),
                "time": f"{clock:%H:%M}",
                "time_is_free": wanted in free,
                "answer": answer,
            }
        return result

    async def book_one(
        patient_name: str,
        date: str,
        time: str,
        reason: str = "",
        phone_number: str = "",
        doctor: str = "",
    ) -> dict[str, Any]:
        """One booking, with every check. Used by book_appointment and book_appointments."""
        day = appts.parse_day(date, sched)
        clock = appts.parse_clock(time)
        # The caller's own number (from the call) wins: models invent numbers like 1234567890.
        phone = caller_phone or appts.normalize_phone(phone_number)
        if day is None or clock is None:
            return bad("The date or time was not clear. Ask again.")
        if day < sched.now().date():
            return past_day(day)
        if phone is None:
            return bad("Ask the caller for their phone number.")
        if len(patient_name.strip()) < 2 or not name_was_heard(patient_name):
            return bad(
                "The caller has not told you the patient's name yet. Ask: May I have your "
                "name? Wait for the answer. Never invent a name."
            )
        slot = datetime.combine(day, clock, tzinfo=sched.tz)
        try:
            outcome = await backend.book(
                name=patient_name,
                phone=phone,
                slot=slot,
                reason=reason,
                call_sid=call_sid,
                doctor=doctor,
            )
        except DoctorNeeded as exc:
            return bad(str(exc))
        metrics.inc("bookings_total", ok=str(outcome.ok).lower())
        log.info(
            "appointment_booking",
            call_sid=call_sid,
            ok=outcome.ok,
            patient_phone=mask_number(phone),
        )
        if recorder is not None:
            recorder.booked = recorder.booked or outcome.ok  # lets the reply guard allow "booked"
            await recorder.add_event(
                "booking",
                ok=outcome.ok,
                patient=patient_name.strip()[:100],
                slot=outcome.slot.isoformat() if outcome.slot else None,
                message=outcome.message,
            )
        if outcome.ok:
            return {"ok": True, "message": outcome.message}
        # Taken (or gone): hand back the nearest free times now, so the agent can answer at once
        # instead of looking the day up again, which costs the caller several more seconds.
        alternatives: list[dict[str, str]] = []
        try:
            free = await backend.free_slots(day, doctor=doctor)
            alternatives = [
                {"time": f"{x:%H:%M}", "say": appts.clock_label(x, sched)}
                for x in appts.nearest(free, slot, 3)
            ]
        except Exception:
            log.warning("alternatives_unavailable", call_sid=call_sid)
        message = outcome.message
        if alternatives:
            message += " Nearest free times: " + ", ".join(a["say"] for a in alternatives) + "."
        refusal = {"ok": False, "message": message, "alternatives": alternatives}
        return refusal

    @guarded
    async def book_appointment(
        patient_name: str,
        date: str,
        time: str,
        reason: str = "",
        phone_number: str = "",
        doctor: str = "",
    ) -> dict[str, Any]:
        """Book an appointment. Only call this after the caller agreed to a free slot.

        Args:
            patient_name: The patient's name.
            date: The day as YYYY-MM-DD, or the word today or tomorrow.
            time: The slot time exactly as returned by check_available_slots, like 17:15.
            reason: What the caller already said about why (symptoms...). Never ask for it.
            phone_number: Only if the caller's own number is unknown and they gave another one.
            doctor: Optional. The doctor or specialty asked for (Dr. Chen, heart...).
        """
        return await book_one(patient_name, date, time, reason, phone_number, doctor)

    @guarded
    async def book_appointments(bookings: list[GroupBooking]) -> dict[str, Any]:
        """Book SEVERAL appointments at once (a family, friends), in ONE call. Use it as soon as
        the caller has chosen a time for each person; do not ask "shall I book" first.

        Args:
            bookings: One entry per patient, each with patient_name, date, time and reason.
        """
        if not bookings:
            return bad("No bookings were given. Ask who needs an appointment and when.")
        results: list[dict[str, Any]] = []
        for raw in bookings[:MAX_GROUP_BOOKINGS]:
            # The model's JSON arrives as dicts (or ready objects): check each entry on its own,
            # so one incomplete entry never stops the others.
            try:
                b = raw if isinstance(raw, GroupBooking) else GroupBooking.model_validate(raw)
            except ValueError:
                who = str(raw.get("patient_name", "?")) if isinstance(raw, dict) else "?"
                results.append({"patient": who[:100], **bad("Name, day or time missing.")})
                continue
            result = await book_one(b.patient_name, b.date, b.time, b.reason, doctor=b.doctor)
            results.append({"patient": b.patient_name.strip()[:100], **result})
        done = [r["patient"] for r in results if r["ok"]]
        missed = [r for r in results if not r["ok"]]
        message = f"{len(done)} of {len(results)} booked"
        message += f" ({', '.join(done)})." if done else "."
        if missed:
            message += " NOT booked: " + " ".join(f"{r['patient']}: {r['message']}" for r in missed)
        return {"ok": not missed, "booked": len(done), "results": results, "message": message}

    @guarded
    async def cancel_appointment(date: str = "") -> dict[str, Any]:
        """Cancel the caller's upcoming appointment. To reschedule, cancel then book a new one.

        Args:
            date: The day of the appointment (YYYY-MM-DD, today or tomorrow). Optional.
        """
        if caller_phone is None:
            return bad("Ask the caller for their phone number.")
        day = appts.parse_day(date, sched) if date else None
        outcome = await backend.cancel(caller_phone, day)
        log.info("appointment_cancel", call_sid=call_sid, ok=outcome.ok)
        if recorder is not None:
            recorder.cancelled = recorder.cancelled or outcome.ok
            await recorder.add_event("cancel", ok=outcome.ok, message=outcome.message)
        return {"ok": outcome.ok, "message": outcome.message}

    @guarded
    async def my_appointments() -> dict[str, Any]:
        """List the caller's upcoming appointments."""
        if caller_phone is None:
            return bad("Ask the caller for their phone number.")
        mine = await backend.upcoming(caller_phone)
        said = [appts.speak_slot(when, sched) for when in mine]
        return {"ok": True, "appointments": said or "none"}  # "none" reads better than []

    @guarded
    async def take_message(name: str, message: str) -> dict[str, Any]:
        """Take a message for the team, who will call the caller back.

        Args:
            name: The caller's name, as they said it.
            message: What they want, in a few words.
        """
        if not message.strip():
            return bad("Ask what the message is.")
        if recorder is not None:
            await recorder.add_event(
                "message", ok=True, name=name.strip()[:100], message=message.strip()[:500]
            )
        return {"ok": True, "message": "Message saved. Tell the caller the team will call back."}

    @guarded
    async def capture_lead(
        name: str, interest: str, budget: str = "", timing: str = ""
    ) -> dict[str, Any]:
        """Save an interested caller so the team can follow up.

        Args:
            name: The caller's name, as they said it.
            interest: What they want (for example 2 BHK in Powai, catering for 30).
            budget: Optional, the budget they said.
            timing: Optional, when they need it.
        """
        if recorder is not None:
            await recorder.add_event(
                "lead",
                ok=True,
                name=name.strip()[:100],
                interest=interest.strip()[:300],
                budget=budget.strip()[:60],
                timing=timing.strip()[:60],
            )
        return {"ok": True, "message": "Saved. Tell the caller the team will follow up."}

    @guarded
    async def request_callback(name: str, reason: str) -> dict[str, Any]:
        """The caller wants to speak to a person: ask the team to call back.

        Args:
            name: The caller's name.
            reason: Why they want a person.
        """
        if recorder is not None:
            await recorder.add_event(
                "message",
                ok=True,
                name=name.strip()[:100],
                message=f"Wants a person: {reason.strip()[:400]}",
            )
        return {"ok": True, "message": "A team member will call back shortly. Tell the caller so."}

    @guarded
    async def transfer_to_doctor(reason: str) -> dict[str, Any]:
        """EMERGENCY ONLY: move this call to the doctor's phone right now.

        Args:
            reason: A few words on what is wrong (for example chest pain, heavy bleeding).
        """
        ok = bool(transfer) and await transfer(reason)
        if recorder is not None:
            await recorder.add_event(
                "message",
                ok=True,
                name="",
                message=f"URGENT: {'moved to the doctor' if ok else 'transfer failed'}: "
                f"{reason.strip()[:300]}",
            )
        if ok:
            return {
                "ok": True,
                "message": "The call is being moved to the doctor. Say nothing more.",
            }
        return {
            "ok": False,
            "message": "The doctor's phone could not be reached. Tell the caller to call 108 "
            "for an ambulance now or go to the nearest emergency room.",
        }

    @guarded
    async def stop_calling() -> dict[str, Any]:
        """The person asks not to be called again: never call this number again.
        Use only when they clearly ask for it."""
        ok = bool(opt_out) and await opt_out()
        if recorder is not None:
            await recorder.add_event(
                "message", ok=True, name="", message="Asked not to be called again"
            )
        return {
            "ok": ok,
            "message": "Done. Tell them they will not be called again, and end politely.",
        }

    every = {
        "check_available_slots": check_available_slots,
        "book_appointment": book_appointment,
        "book_appointments": book_appointments,
        "cancel_appointment": cancel_appointment,
        "my_appointments": my_appointments,
        "take_message": take_message,
        "capture_lead": capture_lead,
        "request_callback": request_callback,
    }
    # No list: the original clinic set (new actions only when a client enables them).
    names = allowed if allowed is not None else tuple(list(every)[:5])
    if transfer is not None:
        names = (*names, "transfer_to_doctor")
    every["transfer_to_doctor"] = transfer_to_doctor
    if opt_out is not None:  # campaign calls only
        names = (*names, "stop_calling")
    every["stop_calling"] = stop_calling
    return [every[n] for n in dict.fromkeys(names) if n in every]
