"""Outbound calling campaigns: a client uploads a list of numbers, chooses when, and the agent
calls them, a few at a time.

    parse_numbers(filename, data)      Excel / CSV / text -> numbers (valid, invalid, duplicate)
    create(...)                        a campaign; do-not-call numbers are marked skipped
    dispatch(factory, settings, redis) the worker, every 20 seconds: places the calls that are due
    on_call_status(factory, sid, ...)  Twilio's status callback: result, retry or done

The queue protects the server: a campaign never starts more calls than its own limit, all
campaigns together never more than OUTBOUND_MAX_CONCURRENT, and nothing starts while the server
already has CALL_CAPACITY calls live (incoming calls count, so they always get a line). Calls
are only placed inside the campaign's window (days and hours, in the client's time zone).
Busy / no answer / failed numbers are tried again after retry_minutes, up to max_attempts.
"""

import csv
import io
import re
from dataclasses import dataclass
from datetime import UTC, datetime, time, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.business import integrations
from app.core.config import Settings
from app.core.logging import get_logger
from app.db.models import Campaign, CampaignContact, DoNotCall, PhoneNumber, Tenant
from app.db.rls import rls_tenant
from app.services import twilio_account

log = get_logger(__name__)
Factory = async_sessionmaker[AsyncSession]
MAX_NUMBERS = 5000  # per campaign
MAX_FILE_BYTES = 2 * 1024 * 1024
STALE_MINUTES = 20  # a "calling" number with no result after this long counts as failed
PHONE_HEADERS = ("phone", "mobile", "number", "contact", "whatsapp", "tel", "cell")
NAME_HEADERS = ("name", "customer", "client", "patient", "full name", "first name")
_DIGITS = re.compile(r"\+?[\d\s().-]{8,20}")
RETRY = {"busy": "busy", "no-answer": "no_answer", "failed": "failed", "canceled": "failed"}


class CampaignError(Exception):
    def __init__(self, status: int, code: str, message: str) -> None:
        super().__init__(message)
        self.status, self.code, self.message = status, code, message


@dataclass
class Parsed:
    phone: str  # E.164, "" when invalid
    name: str
    raw: str
    valid: bool
    reason: str = ""  # invalid | duplicate


# ---------- reading the list ----------


def _rows(filename: str, data: bytes) -> list[list[str]]:
    name = filename.lower()
    if name.endswith((".xlsx", ".xlsm")):
        from openpyxl import load_workbook  # type: ignore[import-untyped]

        try:
            book = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
        except Exception as exc:
            raise CampaignError(422, "bad_file", "This Excel file could not be read.") from exc
        out: list[list[str]] = []
        for sheet in book.worksheets:
            for row in sheet.iter_rows(values_only=True):
                out.append(["" if c is None else str(c).strip() for c in row])
                if len(out) > MAX_NUMBERS * 2:
                    break
        return out
    if name.endswith(".xls"):
        raise CampaignError(422, "old_excel", "Save the file as .xlsx or .csv and upload it again.")
    text = data.decode("utf-8-sig", errors="replace")
    try:
        dialect = csv.Sniffer().sniff(text[:4096], delimiters=",;\t|")
    except csv.Error:
        dialect = csv.excel
    return [[c.strip() for c in row] for row in csv.reader(io.StringIO(text), dialect)]


def _phone_of(value: str, country: str) -> str:
    if value.replace(".0", "").isdigit() and value.endswith(".0"):  # Excel number cells
        value = value[:-2]
    m = _DIGITS.search(value)
    if not m:
        return ""
    phone = twilio_account.e164(m.group(0), country)
    digits = len(phone) - 1
    return phone if 10 <= digits <= 15 else ""


def parse_numbers(filename: str, data: bytes, country: str = "91") -> list[Parsed]:
    """Every phone number in the file, with a name when a column has one. Columns titled like
    "phone" / "mobile" / "name" are used when present; otherwise every cell is looked at."""
    if len(data) > MAX_FILE_BYTES:
        raise CampaignError(413, "file_too_large", "Files can be at most 2 MB.")
    rows = [r for r in _rows(filename, data) if any(r)]
    if not rows:
        raise CampaignError(422, "empty_file", "No rows found in this file.")
    header = [c.lower() for c in rows[0]]
    phone_cols = [i for i, h in enumerate(header) if any(k in h for k in PHONE_HEADERS)]
    name_cols = [i for i, h in enumerate(header) if any(k in h for k in NAME_HEADERS)]
    body = rows[1:] if phone_cols else rows
    out: list[Parsed] = []
    seen: set[str] = set()
    for row in body:
        cells = [row[i] for i in phone_cols if i < len(row)] if phone_cols else row
        name = next((row[i] for i in name_cols if i < len(row) and row[i]), "")[:100]
        found = False
        for cell in cells:
            if not cell:
                continue
            phone = _phone_of(cell, country)
            if not phone:
                if phone_cols:  # a phone column with something unusable in it
                    out.append(Parsed("", name, cell[:40], False, "invalid"))
                continue
            found = True
            dup = phone in seen
            seen.add(phone)
            out.append(Parsed(phone, name, cell[:40], not dup, "duplicate" if dup else ""))
            break  # one number per row
        if not found and not phone_cols and any(re.search(r"\d{6,}", c) for c in cells):
            out.append(
                Parsed(
                    "",
                    name,
                    next(c for c in cells if re.search(r"\d{6,}", c))[:40],
                    False,
                    "invalid",
                )
            )
        if len(out) >= MAX_NUMBERS * 2:
            break
    return out


# ---------- creating ----------


def _hhmm(v: str) -> time:
    h, m = v.split(":")
    return time(int(h), int(m))


def in_window(c: Campaign, tz: str, now: datetime) -> bool:
    local = now.astimezone(ZoneInfo(tz or "Asia/Kolkata"))
    if local.weekday() not in (c.call_days or []):
        return False
    return _hhmm(c.window_start) <= local.time() < _hhmm(c.window_end)


async def create(
    factory: Factory, tenant_id: int, data: dict[str, Any], numbers: list[dict[str, str]],
    created_by: int | None,
) -> Campaign:  # fmt: skip
    clean: dict[str, str] = {}
    for n in numbers:
        phone = twilio_account.e164(str(n.get("phone", "")))
        if phone and phone not in clean:
            clean[phone] = str(n.get("name", ""))[:100]
    if not clean:
        raise CampaignError(422, "no_numbers", "Add at least one valid number.")
    if len(clean) > MAX_NUMBERS:
        raise CampaignError(422, "too_many", f"At most {MAX_NUMBERS} numbers in one campaign.")
    async with factory() as session, session.begin():
        blocked = set(
            (
                await session.scalars(
                    select(DoNotCall.phone).where(DoNotCall.tenant_id == tenant_id)
                )
            ).all()
        )
        c = Campaign(tenant_id=tenant_id, created_by=created_by, status="scheduled", **data)
        session.add(c)
        await session.flush()
        for phone, name in clean.items():
            dnc = phone in blocked
            session.add(CampaignContact(
                tenant_id=tenant_id, campaign_id=c.id, phone=phone, name=name,
                status="skipped" if dnc else "pending",
                note="On the do-not-call list" if dnc else "",
            ))  # fmt: skip
    return c


async def stats(session: AsyncSession, campaign_id: int) -> dict[str, int]:
    rows = (
        await session.execute(
            select(CampaignContact.status, func.count())
            .where(CampaignContact.campaign_id == campaign_id)
            .group_by(CampaignContact.status)
        )
    ).all()
    out = {s: int(n) for s, n in rows}
    out["total"] = sum(out.values())
    return out


# ---------- the queue ----------


async def live_calls(redis: Any) -> int:
    """Calls in progress on this server right now, incoming and outgoing."""
    n = 0
    try:
        async for key in redis.scan_iter(match="callrec:*:meta", count=200):
            state = await redis.hget(key, "state")
            if (state.decode() if isinstance(state, bytes) else state) == "live":
                n += 1
    except Exception:
        return 0
    return n


async def _our_number(session: AsyncSession, tenant_id: int, settings: Settings) -> str:
    number = await session.scalar(
        select(PhoneNumber.number)
        .where(PhoneNumber.tenant_id == tenant_id, PhoneNumber.provider == "twilio")
        .order_by(PhoneNumber.id).limit(1)
    )  # fmt: skip
    return number or settings.twilio_phone_number


async def dispatch(
    factory: Factory, settings: Settings, redis: Any, now: datetime | None = None
) -> int:
    """Place the calls that are due now, within every limit. Returns how many were placed."""
    eff = await integrations.effective_settings(settings, factory)
    if eff.call_provider != "twilio" or not all(twilio_account.credentials(eff)):
        return 0
    now = now or datetime.now(UTC)
    token = rls_tenant.set(None)
    placed = 0
    try:
        async with factory() as session, session.begin():
            # Start campaigns whose time has come; a "calling" number with no result for too
            # long (a lost callback) becomes a failed attempt.
            await session.execute(
                update(Campaign).where(Campaign.status == "scheduled", Campaign.start_at <= now)
                .values(status="running")
            )  # fmt: skip
            await session.execute(
                update(CampaignContact)
                .where(CampaignContact.status == "calling",
                       CampaignContact.last_called_at < now - timedelta(minutes=STALE_MINUTES))
                .values(status="failed", note="No result from the phone network")
            )  # fmt: skip
            running = (
                await session.execute(
                    select(Campaign, Tenant.timezone, Tenant.slug, Tenant.agent_status)
                    .join(Tenant, Tenant.id == Campaign.tenant_id)
                    .where(Campaign.status == "running", Tenant.status == "active")
                    .order_by(Campaign.start_at)
                )
            ).all()
            outbound = int(await session.scalar(
                select(func.count()).select_from(CampaignContact)
                .where(CampaignContact.status == "calling")
            ) or 0)  # fmt: skip
        free = min(
            settings.outbound_max_concurrent - outbound,
            settings.call_capacity - await live_calls(redis),
        )
        for c, tz, slug, agent_status in running:
            if free <= 0:
                break
            if agent_status != "live" or not in_window(c, tz, now):
                continue
            placed_here = await _dispatch_one(factory, eff, c, slug, now, free)
            placed += placed_here
            free -= placed_here
        await _finish_done(factory, now)
    finally:
        rls_tenant.reset(token)
    return placed


async def _dispatch_one(
    factory: Factory, eff: Settings, c: Campaign, slug: str, now: datetime, free: int
) -> int:
    async with factory() as session:
        active = int(await session.scalar(
            select(func.count()).select_from(CampaignContact)
            .where(CampaignContact.campaign_id == c.id, CampaignContact.status == "calling")
        ) or 0)  # fmt: skip
        slots = min(c.max_concurrent - active, free)
        if slots <= 0:
            return 0
        due = (
            await session.scalars(
                select(CampaignContact)
                .where(CampaignContact.campaign_id == c.id, CampaignContact.status == "pending",
                       CampaignContact.next_attempt_at.is_(None)
                       | (CampaignContact.next_attempt_at <= now))
                .order_by(CampaignContact.attempts, CampaignContact.id)
                .limit(slots)
            )
        ).all()  # fmt: skip
        ours = await _our_number(session, c.tenant_id, eff)
    placed = 0
    for contact in due:
        async with factory() as session, session.begin():  # claim it: never called twice at once
            claimed = await session.execute(
                update(CampaignContact)
                .where(CampaignContact.id == contact.id, CampaignContact.status == "pending")
                .values(status="calling", attempts=CampaignContact.attempts + 1, last_called_at=now)
            )
        if claimed.rowcount != 1:  # type: ignore[attr-defined]
            continue
        try:
            sid = await twilio_account.place_call(
                eff, to=contact.phone, from_=ours,
                query={"campaign_contact": str(contact.id), "tenant": slug},
            )  # fmt: skip
        except twilio_account.TwilioError as exc:
            await _result(factory, contact.id, "failed", note=exc.message[:200])
            continue
        async with factory() as session, session.begin():
            await session.execute(
                update(CampaignContact).where(CampaignContact.id == contact.id)
                .values(last_call_sid=sid)
            )  # fmt: skip
        placed += 1
    if placed:
        log.info("campaign_calls_placed", campaign_id=c.id, count=placed)
    return placed


async def _finish_done(factory: Factory, now: datetime) -> None:
    async with factory() as session, session.begin():
        open_left = (
            select(CampaignContact.id)
            .where(CampaignContact.campaign_id == Campaign.id,
                   CampaignContact.status.in_(("pending", "calling")))
            .exists()
        )  # fmt: skip
        await session.execute(
            update(Campaign).where(Campaign.status == "running", ~open_left)
            .values(status="completed", finished_at=now)
        )  # fmt: skip


async def _result(
    factory: Factory, contact_id: int, outcome: str, *, duration: int | None = None, note: str = ""
) -> None:
    """A call's result: done, or back in the queue for another try."""
    async with factory() as session, session.begin():
        contact = await session.get(CampaignContact, contact_id)
        if contact is None:
            return
        campaign = await session.get(Campaign, contact.campaign_id)
        assert campaign is not None
        if outcome != "completed" and contact.attempts < campaign.max_attempts:
            contact.status = "pending"
            contact.next_attempt_at = datetime.now(UTC) + timedelta(minutes=campaign.retry_minutes)
            contact.note = f"{outcome.replace('_', ' ').capitalize()}: trying again later"
        else:
            contact.status = outcome
            contact.note = note
        if duration is not None:
            contact.duration_seconds = duration


async def on_call_status(
    factory: Factory, call_sid: str, status: str, duration: int | None
) -> None:
    """Twilio's status callback for a campaign call (other calls are ignored)."""
    if status not in ("completed", *RETRY):
        return
    token = rls_tenant.set(None)
    try:
        async with factory() as session:
            contact_id = await session.scalar(
                select(CampaignContact.id).where(
                    CampaignContact.last_call_sid == call_sid, CampaignContact.status == "calling"
                )
            )
        if contact_id is not None:
            outcome = "completed" if status == "completed" else RETRY[status]
            await _result(factory, contact_id, outcome, duration=duration)
    finally:
        rls_tenant.reset(token)


# ---------- the call itself ----------


@dataclass(frozen=True)
class CampaignCall:
    opening: str
    rule: str


async def call_for(factory: Factory, contact_id: int, call_sid: str) -> CampaignCall | None:
    """What the agent says on this campaign call. None unless the contact's current call is
    this one (a stream parameter alone is not trusted)."""
    token = rls_tenant.set(None)
    try:
        async with factory() as session:
            contact = await session.get(CampaignContact, contact_id)
            campaign = await session.get(Campaign, contact.campaign_id) if contact else None
    finally:
        rls_tenant.reset(token)
    if contact is None or campaign is None or not call_sid or contact.last_call_sid != call_sid:
        return None
    first = contact.name.split()[0] if contact.name.strip() else ""
    opening = campaign.opening.replace("{name}", first).replace("  ", " ").strip()
    opening = re.sub(r"\s+([,.!?])", r"\1", opening)
    rule = (
        "\nTHIS IS AN OUTBOUND CALL THAT YOU PLACED (the person did not call you). You already "
        f'said: "{opening}". '
        + (f"You are calling {contact.name}. " if contact.name else "")
        + "If they say they are busy, offer to call back later and end politely. If they ask not "
        "to be called again, say you will not call again, and end. "
        + (
            f"YOUR TASK ON THIS CALL:\n{campaign.instructions.strip()}"
            if campaign.instructions.strip()
            else ""
        )
    )
    return CampaignCall(opening=opening, rule=rule)


def make_opt_out(factory: Factory, tenant_id: int, phone: str) -> Any:
    """For the agent's stop_calling tool: this number goes on the client's do-not-call list
    (and its open campaign entries are skipped), so no campaign calls it again."""
    number = twilio_account.e164(phone)

    async def opt_out() -> bool:
        if not number:
            return False
        token = rls_tenant.set(tenant_id)
        try:
            async with factory() as session, session.begin():
                exists = await session.scalar(
                    select(DoNotCall.id).where(
                        DoNotCall.tenant_id == tenant_id, DoNotCall.phone == number
                    )
                )
                if exists is None:
                    session.add(
                        DoNotCall(
                            tenant_id=tenant_id, phone=number, reason="Asked on a campaign call"
                        )
                    )
                await session.execute(
                    update(CampaignContact)
                    .where(CampaignContact.tenant_id == tenant_id, CampaignContact.phone == number,
                           CampaignContact.status == "pending")
                    .values(status="skipped", note="Asked not to be called")
                )  # fmt: skip
        finally:
            rls_tenant.reset(token)
        log.info("campaign_opt_out", tenant_id=tenant_id)
        return True

    return opt_out
