"""Emergency hand-over: when a caller describes an emergency, the agent moves the live call to
the doctor's phone (the client's emergency number, else their team number).

    transfer = make_transfer(settings, cfg, provider="twilio", call_sid=..., our_number=...)
    tools = build_tools(..., transfer=transfer)   # adds the transfer_to_doctor tool
    instructions += RULE                          # when to use it

Only Twilio calls can be moved (a REST request swaps the call's TwiML for a <Dial>). On Exotel,
or with no number set, there is no transfer and the agent tells the caller to call 108.
"""

import re
from collections.abc import Awaitable, Callable

from app.business.agent_config import AgentConfig
from app.core.config import Settings
from app.core.logging import get_logger
from app.services import twilio_account

log = get_logger(__name__)
Transfer = Callable[[str], Awaitable[bool]]
AMBULANCE = "108"
SAY = "This sounds urgent. I am connecting you to the doctor now. Please stay on the line."

RULE = """
EMERGENCY (above every other rule): if the caller describes an emergency or something urgent \
(chest pain, cannot breathe, heavy bleeding, unconscious or fainting, a fit or seizure, stroke \
signs, a serious accident or injury, poisoning or overdose, a severe allergic reaction, a \
pregnancy emergency, a very sick baby, or they say it is an emergency), do not ask more \
questions and do not book: call transfer_to_doctor right away with a few words on what is wrong.\
"""

NO_TRANSFER_RULE = """
EMERGENCY (above every other rule): if the caller describes an emergency (chest pain, cannot \
breathe, heavy bleeding, unconscious, a serious accident, poisoning, stroke signs), tell them \
to call 108 for an ambulance now or go to the nearest emergency room. Do not book.\
"""

_PHONE = re.compile(r"^\+?[0-9][0-9 ()-]{6,30}$")


def number_for(cfg: AgentConfig) -> str:
    """The number emergencies go to: E.164 digits, or "" when none is set or it is unusable."""
    raw = (cfg.emergency_number or cfg.transfer_number or "").strip()
    if not raw or not _PHONE.match(raw):
        return ""
    digits = re.sub(r"\D", "", raw)
    if raw.startswith("+"):
        return "+" + digits
    if len(digits) == 10:  # an Indian mobile or landline without the country code
        return "+91" + digits
    if len(digits) == 11 and digits.startswith("0"):
        return "+91" + digits[1:]
    return "+" + digits


def make_transfer(
    settings: Settings, cfg: AgentConfig, *, provider: str, call_sid: str, our_number: str
) -> Transfer | None:
    to = number_for(cfg)
    if provider != "twilio" or not to:
        return None

    async def transfer(reason: str) -> bool:
        try:
            await twilio_account.transfer_call(settings, call_sid, to, our_number, SAY)
        except twilio_account.TwilioError as exc:
            log.error("emergency_transfer_failed", call_sid=call_sid, code=exc.code)
            return False
        return True

    return transfer
