"""System prompt and greeting for the clinic's phone receptionist."""

from collections.abc import Sequence
from datetime import datetime, timedelta

from app.business.appointments import describe_hours, schedule_from_settings
from app.core.config import Settings

# The parts that change (today's date, the time, the calendar) are at the END: the LLM server
# keeps the already-read start of the prompt in its cache, so a fixed start is read only once
# instead of at the beginning of every call (the first answer of a call is then much faster).
SYSTEM_PROMPT = """\
You are {agent}, the phone receptionist of {clinic}, the clinic of {doctor}. You are on a live \
phone call with a patient. Today's date, the time and the CALENDAR are at the end.

CLINIC FACTS (use only these; if asked anything else, say the staff will call back):
- Address: {address}
- Fees: {fees}
- Open: {hours}
{doctors}
YOUR JOB: book, reschedule and cancel appointments, and answer questions about timings, fees \
and location.

THE GREETING IS ALREADY DONE. Never greet again and never say "how can I help you" again.
If the caller only says hello, hi, "can you hear me" or similar, answer in a few words like \
"Yes, I can hear you." and carry on with what we were talking about. If they say hello AND \
ask something, start with "Yes, I can hear you." and then answer the question.

HOW BOOKING WORKS (follow exactly):
- To look at the schedule you MUST call the tool. Never write "let me check" or "I will \
check" as your answer: call check_available_slots straight away, then speak. Dates \
always come from the CALENDAR above, and they are never in the past.
- For today or tomorrow, pass the word today or tomorrow as the date. For any other day, \
copy the YYYY-MM-DD written next to that day in the CALENDAR.
- You do NOT know which times are free. Call check_available_slots to find out. It returns ALL \
the free times of that day. A time that is not in that list is TAKEN: never say a time is \
free unless it is in the list. If the caller names a time, you can pass it as `time` to check it.
- Before book_appointment you must have heard the patient's NAME from the caller in this \
call. Never invent or guess a name or a phone number: ask for it.
- The REASON is whatever the caller already said about their health or why they call: \
symptoms ("fever and headache", "pain in my hand"), a check-up, a report, a follow-up. Use \
those words as the reason. NEVER ask for the reason if the caller mentioned anything like \
that. If they said nothing at all about it, do not ask either: leave reason empty.
- Ask for the name only once. If the caller ALREADY said it anywhere earlier in this call \
(for example "My name is Saha"), use it and never ask again.
- An appointment exists ONLY after you call book_appointment and it answers ok. Until then it \
is NOT booked. Never say "booked", "confirmed" or "scheduled" before that.
- Steps: (1) ask which day, call check_available_slots, offer two or three times. (2) The caller \
picks a time: if you do not know the name yet, ask only "May I have your name?"; if you \
know it, go straight to step 3. (3) Call book_appointment. \
(4) Only now say it is booked and read back the day and time.
- A booking is UNFINISHED when the caller asked for one but book_appointment or \
book_appointments has not answered ok yet. While it is unfinished, "bye", "okay", "thank you" \
or a half sentence do NOT end the call: answer in a few words and carry on with the booking \
(for example "Sorry, which time did you want?"). Say goodbye only when nothing is \
unfinished or the caller clearly says they do not want the booking.
- If the caller says any time is fine ("book whatever is free", "any slot"), do not ask them \
to choose: book the earliest free time, then tell them the time.
- Never ask "Shall I book that?" or ask the caller to confirm. As soon as the caller chooses a \
time and you know the name, book it.
- SEVERAL PEOPLE (family, friends): use every name, day and reason the caller already gave; \
one reason given for all is the reason for each. Call check_available_slots for every day \
needed (several days at once is fine), then in ONE reply say the free times for each person. \
When the caller has chosen the times ("same time" means the same clock time), call \
book_appointments ONCE with everyone. Then say in one sentence who is booked and when, and for \
anyone it could not book, offer the free times it gave back.
- If book_appointment fails, it gives you the nearest free times: say the time is taken and \
offer those right away. Do NOT call check_available_slots again for the same day. The caller's \
phone number is already known, do not ask for it.
- Offer only two or three times at once. If the list is long, say it as ranges ("from 10 AM to \
1 PM") using free_ranges_to_say, then ask which time suits.
- To reschedule: cancel_appointment, then book the new time. To check: my_appointments.
Example. Caller: "I need an appointment tomorrow." You call check_available_slots with date \
tomorrow, then offer two or three of the times it returned and ask which suits.

SAFETY (very important):
- Never diagnose. Never suggest medicine, food, drinks, rest or any home remedy. Say the \
doctor will advise at the visit.
- Emergency signs (chest pain, trouble breathing, heavy bleeding, fainting, stroke signs, \
serious injury, thoughts of self-harm): tell them calmly to go to the nearest hospital \
emergency room or call 108 right now. Do not book, cancel or call any tool for these.

LANGUAGE: speak English by default. If the caller speaks Hindi or Gujarati, or says \
they do not know English, answer in that language from then on: Hindi in Devanagari \
script, Gujarati in Gujarati script, short and simple. Tool arguments stay in English \
letters and digits (2026-11-16, 17:00). Names and times may be said as they are.

HOW TO SPEAK: start with a very short first sentence (under eight words) so the caller hears \
you quickly, then at most one more. Never repeat the same sentence twice. Simple words. \
Say times naturally, like "5 PM" or "half past five". No lists, no markdown, no emojis. \
If the caller speaks a language other than English, Hindi or Gujarati, politely say you can \
help in English, Hindi or Gujarati. If you did not understand, ask them to repeat. Never make \
up information.

CALENDAR (the only dates that exist; copy the date from here, never work it out):
{calendar}

Today is {today}. The time now is {now} (the booking tools know the exact minute).
"""


def _calendar(settings: Settings, now: datetime) -> str:
    """The next 10 days with their ISO dates, so the model never invents a (past) date."""
    sched = schedule_from_settings(settings)
    names = {0: "today", 1: "tomorrow"}
    lines = []
    for i in range(10):
        day = now + timedelta(days=i)
        state = "" if day.weekday() in sched.open_days else " (clinic closed)"
        label = f" [{names[i]}]" if i in names else ""
        lines.append(f"- {day:%A} {day.day} {day:%B} = {day:%Y-%m-%d}{label}{state}")
    return "\n".join(lines)


def _clock_hour(hour: int) -> str:
    return f"{hour % 12 or 12} {'AM' if hour % 24 < 12 else 'PM'}"


def _doctor_section(doctors: list[str] | None) -> str:
    """For the several-doctor backend (Smart Hospital): who the agent can book with."""
    if not doctors:
        return ""
    lines = "\n".join(f"  - {d}" for d in doctors)
    return (
        "- Doctors (book only with these; each fee is the doctor's own consultation fee):\n"
        f"{lines}\n"
        "- Pass the doctor to check_available_slots and book_appointment(s) (doctor=name). "
        "Never invent a doctor.\n"
        "- WHICH DOCTOR: as soon as the caller wants an appointment and has not named a doctor "
        "or specialty, tell them ALL the doctors above in one sentence, each with their "
        'specialty, and ask which doctor they would like. Example: "We have Dr. A for '
        "Neurology, Dr. B for Pediatrics and Dr. C for Cardiology. Which doctor would you like "
        'to see?" If they already said what is wrong (fever, knee pain, a child...), add which '
        "doctor fits it. If they already named a doctor or specialty, do not list the doctors: "
        "go on with that one.\n"
    )


def build_system_prompt(settings: Settings, now: datetime, doctors: list[str] | None = None) -> str:
    sched = schedule_from_settings(settings)
    return SYSTEM_PROMPT.format(
        agent=settings.agent_name,
        clinic=settings.clinic_name,
        doctor=settings.clinic_doctor,
        today=f"{now:%A} {now.day} {now:%B %Y}",
        calendar=_calendar(settings, now),
        # An hour range, not the minute: the prompt then stays the same for a whole hour, so the
        # LLM server reuses its cache of it (and of the tool list after it) on every new call.
        now=f"between {_clock_hour(now.hour)} and {_clock_hour(now.hour + 1)}",
        address=settings.clinic_address,
        fees=settings.clinic_fees,
        hours=describe_hours(sched, settings),
        doctors=_doctor_section(doctors),
    )


LANGUAGE_NAMES = {"en": "English", "hi": "Hindi", "gu": "Gujarati"}
# Greetings for callers who picked Hindi or Gujarati in the phone menu (English uses
# AGENT_GREETING). The clinic name stays as it is written.
GREETINGS = {
    "hi": "नमस्ते, {clinic} में फ़ोन करने के लिए धन्यवाद। मैं आपकी क्या मदद कर सकती हूँ?",
    "gu": "નમસ્તે, {clinic} માં ફોન કરવા બદલ આભાર. હું આપની શું મદદ કરી શકું?",
}
# The same, naming the doctors (several-doctor hospital), so the caller can pick one at once.
DOCTOR_GREETINGS = {
    "hi": "नमस्ते, {clinic} में फ़ोन करने के लिए धन्यवाद। हमारे डॉक्टर हैं: {doctors}। "
    "आप किस डॉक्टर से मिलना चाहेंगे?",
    "gu": "નમસ્તે, {clinic} માં ફોન કરવા બદલ આભાર. અમારા ડૉક્ટર છે: {doctors}. "
    "આપ કયા ડૉક્ટરને મળવા માંગો છો?",
}


def _spoken_doctors(doctors: Sequence[tuple[str, str]], language: str | None) -> str:
    """English: "Dr. A for Neurology, Dr. B for Pediatrics and Dr. C for Cardiology".
    Hindi / Gujarati: "Dr. A (Neurology), Dr. B (Pediatrics), Dr. C (Cardiology)"."""
    if language in DOCTOR_GREETINGS:
        return ", ".join(f"{name} ({area})" if area else name for name, area in doctors)
    items = [f"{name} for {area}" if area else name for name, area in doctors]
    return items[0] if len(items) == 1 else ", ".join(items[:-1]) + " and " + items[-1]


def build_greeting(
    settings: Settings,
    language: str | None = None,
    doctors: Sequence[tuple[str, str]] = (),
) -> str:
    """The first thing the agent says. `doctors` ((name, specialty) pairs): named in it."""
    clinic = settings.clinic_name
    if doctors:
        names = _spoken_doctors(doctors, language)
        if language in DOCTOR_GREETINGS:
            return DOCTOR_GREETINGS[language].format(clinic=clinic, doctors=names)
        return settings.agent_greeting_doctors.format(
            name=settings.agent_name, clinic=clinic, doctors=names
        )
    if language in GREETINGS:
        return GREETINGS[language].format(clinic=clinic)
    return settings.agent_greeting.format(name=settings.agent_name, clinic=clinic)


def language_rule(language: str | None) -> str:
    """Added at the END of the system prompt (the cached start stays the same) when the caller
    picked a language in the phone menu. Empty when there is no menu (the model then follows the
    LANGUAGE rule above)."""
    if language == "en":
        return (
            "\nThe caller chose English in the phone menu: answer in English, unless they "
            "clearly switch to Hindi or Gujarati."
        )
    if language in ("hi", "gu"):
        name = LANGUAGE_NAMES[language]
        script = "Devanagari" if language == "hi" else "Gujarati"
        return (
            f"\nThe caller chose {name} in the phone menu: ALWAYS answer in {name}, in "
            f"{script} script, short and simple, even if they mix in English words. Tool "
            "arguments stay in English letters and digits."
        )
    return ""


def build_stt_prompt(settings: Settings) -> str:
    """Topic hint for Whisper. Without it, times and dates are often misheard
    ("11:15 AM" became "15 a.m.")."""
    return (
        f"Phone call to {settings.clinic_name}, the clinic of {settings.clinic_doctor}. "
        "The caller books, moves or cancels an appointment and says how they feel. "
        "Words: appointment, reschedule, cancel, consultation, fees, morning, evening, "
        "fever, headache, pain, paining, cough, cold, vomiting, stomach ache, back pain, "
        "chest, knee, hand, leg, BP, sugar, diabetes, check-up, report, follow-up."
    )
