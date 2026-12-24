"""The platform's Twilio account, managed from the admin dashboard.

The Account SID and Auth Token saved in the dashboard (table integration_settings, keys
twilio_account_sid / twilio_auth_token) win over TWILIO_ACCOUNT_SID / TWILIO_AUTH_TOKEN in .env.
Every Twilio webhook and media stream reads the current values (app/core/security.py), so a
change works on the next call without a restart.

    eff = await integrations.effective_settings(settings, factory)
    await check(sid, token)                 # the account's name, or TwilioError
    await account_numbers(eff)              # numbers bought in that Twilio account
    await point_to_us(eff, "+13253996343")  # its calls now reach this server

Deleting a number here never releases it from the Twilio account: buying it back is not
always possible.
"""

from dataclasses import dataclass
from typing import Any

import httpx

from app.core.config import Settings
from app.core.logging import get_logger

log = get_logger(__name__)
API = "https://api.twilio.com/2010-04-01"
TIMEOUT = httpx.Timeout(15.0)
# Tests put an httpx.MockTransport here (a fake Twilio).
transport: httpx.AsyncBaseTransport | None = None


class TwilioError(Exception):
    def __init__(self, status: int, code: str, message: str) -> None:
        super().__init__(message)
        self.status, self.code, self.message = status, code, message


@dataclass(frozen=True)
class AccountNumber:
    sid: str
    number: str
    name: str
    voice_url: str


def credentials(settings: Settings) -> tuple[str, str]:
    return settings.twilio_account_sid.strip(), settings.twilio_auth_token.get_secret_value()


def voice_url(settings: Settings) -> str:
    return settings.public_base_url.rstrip("/") + "/webhooks/twilio/voice"


def status_url(settings: Settings) -> str:
    return settings.public_base_url.rstrip("/") + "/webhooks/twilio/status"


async def _call(sid: str, token: str, method: str, path: str, **kwargs: Any) -> dict[str, Any]:
    if not sid or not token:
        raise TwilioError(409, "twilio_not_connected", "Connect the Twilio account first.")
    try:
        async with httpx.AsyncClient(
            timeout=TIMEOUT, auth=(sid, token), transport=transport
        ) as client:
            r = await client.request(method, f"{API}/Accounts/{sid}{path}", **kwargs)
    except httpx.HTTPError as exc:
        log.warning("twilio_api_unreachable", error=type(exc).__name__)
        raise TwilioError(
            502, "twilio_unreachable", "Twilio could not be reached. Try again."
        ) from exc
    if r.status_code in (401, 403):
        raise TwilioError(
            422, "twilio_bad_credentials", "Twilio refused this Account SID and Auth Token."
        )
    if r.status_code == 404:
        raise TwilioError(422, "twilio_not_found", "Twilio has no such account or number.")
    if r.status_code >= 400:
        log.warning("twilio_api_error", status=r.status_code)
        raise TwilioError(502, "twilio_error", f"Twilio answered with an error ({r.status_code}).")
    return dict(r.json())


async def check(sid: str, token: str) -> str:
    """The account's friendly name when the SID and token work, else TwilioError."""
    data = await _call(sid, token, "GET", ".json")
    if data.get("status") not in (None, "active"):
        raise TwilioError(
            422, "twilio_account_inactive", f"This Twilio account is {data.get('status')}."
        )
    return str(data.get("friendly_name") or sid)


async def account_numbers(settings: Settings) -> list[AccountNumber]:
    sid, token = credentials(settings)
    data = await _call(sid, token, "GET", "/IncomingPhoneNumbers.json", params={"PageSize": 100})
    return [
        AccountNumber(
            sid=str(n.get("sid", "")),
            number=str(n.get("phone_number", "")),
            name=str(n.get("friendly_name", "")),
            voice_url=str(n.get("voice_url") or ""),
        )
        for n in data.get("incoming_phone_numbers", [])
    ]


async def point_to_us(settings: Settings, number: str) -> AccountNumber:
    """Find the number in the Twilio account and send its calls and status updates here.
    TwilioError 422 when the account does not own the number."""
    sid, token = credentials(settings)
    data = await _call(
        sid, token, "GET", "/IncomingPhoneNumbers.json", params={"PhoneNumber": number}
    )
    found = data.get("incoming_phone_numbers") or []
    if not found:
        raise TwilioError(
            422, "twilio_number_not_owned", "This number is not in the connected Twilio account."
        )
    num_sid = str(found[0]["sid"])
    updated = await _call(
        sid,
        token,
        "POST",
        f"/IncomingPhoneNumbers/{num_sid}.json",
        data={
            "VoiceUrl": voice_url(settings),
            "VoiceMethod": "POST",
            "StatusCallback": status_url(settings),
            "StatusCallbackMethod": "POST",
        },
    )
    log.info("twilio_number_pointed", number_sid=num_sid)
    return AccountNumber(
        sid=num_sid,
        number=str(updated.get("phone_number", number)),
        name=str(updated.get("friendly_name", "")),
        voice_url=str(updated.get("voice_url") or ""),
    )


def transfer_twiml(to: str, caller_id: str, say: str) -> str:
    """Say one line, then ring `to`. caller_id: our Twilio number (Twilio needs one of ours)."""
    from twilio.twiml.voice_response import VoiceResponse

    response = VoiceResponse()
    if say:
        response.say(say)
    dial = response.dial(caller_id=caller_id or None, timeout=30)
    dial.number(to)
    # The doctor did not answer: say so before Twilio hangs up.
    response.say("The doctor could not be reached. If this is an emergency, call 108 now.")
    return str(response)


async def transfer_call(
    settings: Settings, call_sid: str, to: str, caller_id: str, say: str
) -> None:
    """Move a live call off the AI and onto `to`. The media stream ends; the call goes on."""
    sid, token = credentials(settings)
    await _call(
        sid,
        token,
        "POST",
        f"/Calls/{call_sid}.json",
        data={"Twiml": transfer_twiml(to, caller_id, say)},
    )
    log.info("twilio_call_transferred", call_sid=call_sid)


def e164(raw: str, country: str = "91") -> str:
    """+<digits> for Twilio. A 10-digit number (how bookings store it) gets the country code."""
    raw = (raw or "").strip()
    digits = "".join(c for c in raw if c.isdigit())
    if len(digits) < 8:
        return ""
    if raw.startswith("+"):
        return "+" + digits
    if len(digits) == 10:
        return f"+{country}{digits}"
    if len(digits) == 11 and digits.startswith("0"):
        return f"+{country}{digits[1:]}"
    return "+" + digits


async def place_call(settings: Settings, *, to: str, from_: str, query: dict[str, str]) -> str:
    """Ring `to` from our number; when they answer, the voice webhook (with `query` added to
    its URL) connects them to the agent. Returns the call SID."""
    from urllib.parse import urlencode

    sid, token = credentials(settings)
    data = await _call(
        sid,
        token,
        "POST",
        "/Calls.json",
        data={
            "To": to,
            "From": from_,
            "Url": voice_url(settings) + "?" + urlencode(query),
            "Method": "POST",
            "StatusCallback": status_url(settings),
            "StatusCallbackMethod": "POST",
        },
    )
    return str(data.get("sid", ""))
