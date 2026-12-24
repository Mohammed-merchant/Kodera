"""Emergencies: the agent moves a Twilio call to the doctor's phone; with no number, or on
Exotel, it tells the caller to call 108. The client sets the number in Agent settings."""

from collections.abc import Iterator
from typing import Any
from urllib.parse import parse_qs

import httpx
import pytest
from pydantic import SecretStr

from app.business import agent_config
from app.core.config import Settings
from app.pipeline.tools import build_tools
from app.services import emergency, twilio_account
from tests.api_fixtures import login, send

SID = "AC" + "b" * 32


def _settings() -> Settings:
    return Settings(
        _env_file=None,
        auth_secret=SecretStr("t" * 48),
        twilio_account_sid=SID,
        twilio_auth_token=SecretStr("tok-123456789"),
    )  # type: ignore[call-arg]


@pytest.fixture
def twilio() -> Iterator[list[httpx.Request]]:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json={"sid": "CA1", "status": "in-progress"})

    twilio_account.transport = httpx.MockTransport(handler)
    yield seen
    twilio_account.transport = None


def test_number_for() -> None:
    cfg = agent_config.clean
    assert emergency.number_for(cfg({"emergency_number": "+91 98765 43210"})) == "+919876543210"
    assert emergency.number_for(cfg({"emergency_number": "98765 43210"})) == "+919876543210"
    assert emergency.number_for(cfg({"emergency_number": "098765 43210"})) == "+919876543210"
    # Falls back to the team number; nothing set: no transfer.
    assert emergency.number_for(cfg({"transfer_number": "+1 325 399 6343"})) == "+13253996343"
    assert emergency.number_for(cfg({})) == ""


def test_bad_number_is_refused_when_saving() -> None:
    with pytest.raises(ValueError):
        agent_config.AgentConfig.model_validate({"emergency_number": "call the doctor"})


def test_only_twilio_calls_with_a_number_transfer() -> None:
    cfg = agent_config.clean({"emergency_number": "+919876543210"})
    s = _settings()
    assert emergency.make_transfer(s, cfg, provider="exotel", call_sid="x", our_number="") is None
    assert (
        emergency.make_transfer(
            s, agent_config.clean({}), provider="twilio", call_sid="x", our_number=""
        )
        is None
    )
    assert (
        emergency.make_transfer(s, cfg, provider="twilio", call_sid="x", our_number="") is not None
    )


async def test_transfer_moves_the_call_to_the_doctor(twilio: list[httpx.Request]) -> None:
    cfg = agent_config.clean({"emergency_number": "+919876543210"})
    call = "CA" + "c" * 32
    transfer = emergency.make_transfer(
        _settings(), cfg, provider="twilio", call_sid=call, our_number="+13253996343"
    )
    assert transfer is not None and await transfer("chest pain")
    req = twilio[-1]
    assert req.method == "POST" and req.url.path.endswith(f"/Accounts/{SID}/Calls/{call}.json")
    twiml = parse_qs(req.content.decode())["Twiml"][0]
    assert "<Number>+919876543210</Number>" in twiml and 'callerId="+13253996343"' in twiml
    assert "connecting you to the doctor" in twiml and "108" in twiml


async def test_failed_transfer_says_108() -> None:
    def refuse(_: httpx.Request) -> httpx.Response:
        return httpx.Response(401)

    twilio_account.transport = httpx.MockTransport(refuse)
    try:
        cfg = agent_config.clean({"emergency_number": "+919876543210"})
        transfer = emergency.make_transfer(
            _settings(), cfg, provider="twilio", call_sid="CA1", our_number=""
        )
        assert transfer is not None and await transfer("bleeding") is False
    finally:
        twilio_account.transport = None


class Recorder:
    def __init__(self) -> None:
        self.events: list[tuple[str, dict[str, Any]]] = []

    async def add_event(self, kind: str, **data: Any) -> None:
        self.events.append((kind, data))


async def test_agent_tool(session_factory: Any) -> None:
    async def ok(reason: str) -> bool:
        return True

    async def fail(reason: str) -> bool:
        return False

    names = [
        t.info.name
        for t in build_tools(_settings(), session_factory, caller_number="", call_sid="c")
    ]
    assert "transfer_to_doctor" not in names  # no transfer: no tool
    for fn, want_ok in ((ok, True), (fail, False)):
        rec = Recorder()
        tools = build_tools(
            _settings(), session_factory, caller_number="", call_sid="c", recorder=rec,
            allowed=("take_message",), transfer=fn,
        )  # fmt: skip
        tool = next(t for t in tools if t.info.name == "transfer_to_doctor")
        out = await tool(reason="chest pain")
        assert ('"ok": true' in out) is want_ok
        if not want_ok:
            assert "108" in out
        msg = next(d for k, d in rec.events if k == "message")
        assert msg["message"].startswith("URGENT") and "chest pain" in msg["message"]


def test_rules_in_the_prompt() -> None:
    assert "transfer_to_doctor" in emergency.RULE and "108" in emergency.NO_TRANSFER_RULE


async def test_client_saves_the_emergency_number(web: httpx.AsyncClient) -> None:
    await login(web, "owner@a.dev")
    assert (await web.get("/api/v1/tenant/agent")).status_code == 200
    draft: dict[str, Any] = {}
    r = await send(
        web,
        "POST",
        "/api/v1/tenant/agent",
        json={"config": {**draft, "emergency_number": "+91 98765 43210"}, "note": "emergency"},
    )
    assert r.status_code == 201, r.text
    assert r.json()["config"]["emergency_number"] == "+91 98765 43210"
    r = await send(
        web,
        "POST",
        "/api/v1/tenant/agent",
        json={"config": {**draft, "emergency_number": "doctor"}, "note": "bad"},
    )
    assert r.status_code == 422
