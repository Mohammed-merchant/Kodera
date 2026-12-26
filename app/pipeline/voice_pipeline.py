"""Voice agent for one phone call, built on LiveKit Agents.

    Exotel WebSocket -> VAD -> STT -> LLM (+ tools, reply guard) -> TTS -> Exotel WebSocket

STT, LLM and TTS run on the GPU server (see model_server/). This module only wires them
together with a LiveKit AgentSession; it loads no model itself (except the small Silero VAD).
The session reads and writes the Exotel socket directly (app/pipeline/exotel_io.py).
LiveKit is imported inside the functions so the rest of the app (and its tests) do not pay for
that import.
"""

import asyncio
import contextlib
import re
import time
from collections.abc import AsyncIterable, AsyncIterator
from typing import Any

import httpx
import structlog
from fastapi import WebSocket
from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.business import agent_config, integrations, tenants
from app.business.appointments import schedule_from_settings
from app.business.booking_backend import greeting_doctors, hms_doctors, prefetch_hms
from app.business.call_flush import flush_call
from app.core import metrics
from app.core.config import Settings
from app.db.rls import rls_tenant
from app.pipeline import control as call_control
from app.pipeline import greeting as greeting_audio
from app.pipeline.call_recorder import CallRecorder
from app.pipeline.prompts import build_greeting, build_system_prompt, language_rule
from app.pipeline.recording import CallTap
from app.services import campaigns, emergency, prompt_builder, reminders

log = structlog.get_logger(__name__)

FRAME_SECONDS = 0.1  # ready-made audio is handed to the session in 100 ms frames
# Gemma 4's internal markers: a reply that starts with them is a stuck loop, not an answer.
LOOP_MARKERS = ("<|channel>", "<channel|>")
LOOP_NUDGE = "Reply to the caller now (or call a tool). Do not think first."
# No output from the model after this long usually means it is preparing a tool call (a
# schedule lookup or a booking, 2-3 s): the caller hears "one moment" now instead of silence.
FILLER_AFTER_SECONDS = 1.0
_END = object()


def _loop_start(raw: str) -> bool | None:
    """True: the reply starts with a Gemma marker (stuck). False: a normal reply. None: too
    early to tell (the text so far could still be the start of a marker)."""
    text = raw.lstrip()
    if not text:
        return None
    for marker in LOOP_MARKERS:
        if text.startswith(marker):
            return True
        if marker.startswith(text):
            return None
    return False


async def gpu_server_reachable(settings: Settings) -> bool:
    """Quick check that the GPU server answers, so a dead tunnel ends the call at once
    instead of leaving the caller in silence. It uses the shared connection pool, so it also
    opens (warms) the connection that the first real turn will use while the greeting plays."""
    import httpx2  # the shared pool is an httpx2 client (the HTTP package of the OpenAI SDK)

    from app.pipeline.services import http_client

    root = settings.llm_base_url.removesuffix("/").removesuffix("/v1")
    try:
        resp = await http_client(settings.llm_base_url).get(f"{root}/health", timeout=4.0)
        if resp.status_code == 200:
            return True
        # A hosted API (e.g. api.openai.com) has no /health page but answers: that counts.
        # A dead ngrok tunnel also answers 404, but marks it with an ngrok error code.
        return resp.status_code < 500 and "ngrok-error-code" not in resp.headers
    except (httpx2.HTTPError, httpx.HTTPError):
        return False


def preload() -> None:
    """The slow part of the warm-up (heavy imports, ~10-20 s on a small server). Safe to run
    in a worker thread, so startup and /health are not delayed."""
    import livekit.agents  # noqa: F401
    import numpy  # noqa: F401
    import onnxruntime  # noqa: F401
    import openai  # noqa: F401

    with contextlib.suppress(ImportError):  # what the OpenAI plugin pulls in on import
        import openai.types.beta.realtime  # noqa: F401
        import openai.types.realtime  # noqa: F401


def warm_up() -> None:
    """Register the LiveKit plugins and load the VAD model once at startup, so the first caller
    does not hear silence while that happens. MUST run on the main thread (LiveKit requires
    plugins to be registered there); after preload() it takes about a second."""
    preload()  # nothing to do if it already ran
    from app.pipeline import exotel_io  # noqa: F401
    from app.pipeline.services import create_vad

    create_vad()


async def warm_llm(settings: Settings, factory: async_sessionmaker[AsyncSession]) -> None:
    """Send the real system prompt and tools to the model once at startup. The model server then
    has them in its cache, so the first caller's first answer is fast (without it, it took 17 s
    after a restart and timed out once)."""
    from livekit.agents import llm

    from app.pipeline.services import create_llm
    from app.pipeline.tools import build_tools

    doctors = await hms_doctors(settings)
    prompt = build_system_prompt(
        settings, schedule_from_settings(settings).now(), [d.describe() for d in doctors]
    )
    ctx = llm.ChatContext.empty()
    ctx.add_message(role="system", content=prompt)
    greeting = build_greeting(settings, None, greeting_doctors(settings, doctors))
    ctx.add_message(role="assistant", content=greeting)
    ctx.add_message(role="user", content="Hello?")
    tools = build_tools(settings, factory, caller_number="", call_sid="warm-up")
    started = time.perf_counter()
    for attempt in (1, 2, 3):
        try:
            async with asyncio.timeout(90):
                async with create_llm(settings).chat(chat_ctx=ctx, tools=tools) as stream:
                    async for _ in stream:
                        pass
            log.info("llm_warmed_up", ms=_seconds_to_ms(time.perf_counter() - started))
            return
        except Exception as exc:  # the model server may still be starting
            log.warning("llm_warm_up_retry", attempt=attempt, error=type(exc).__name__)
            await asyncio.sleep(20)


# Callers usually say their name in a few words; this finds "my name is Mohammed Merchant",
# "this is Abbas", "I am Sara" (not "I am not feeling well": the name must start with a capital).
_NAME_RE = re.compile(
    r"\b(?i:my name is|my name's|name is|this is|i am|i'm)\s+"
    r"((?:[A-Z][a-zA-Z.'-]+)(?:\s+[A-Z][a-zA-Z.'-]+){0,2})"
)
_NOT_NAMES = {"Calling", "Feeling", "Not", "Having", "Doctor", "Dr", "Okay", "Fine", "Sorry"}


# Hindi "मेरा नाम X है" and Gujarati "મારું નામ X છે" (speech-to-text also writes नम for नाम).
_NAME_RE_HI_GU = re.compile(r"(?:मेरा\s+(?:नाम|नम)|મારું\s+નામ)\s+((?:\S+\s+){0,2}?\S+)\s+(?:है|हैं|છે)")


def caller_name(texts: list[str]) -> str | None:
    """The newest name the caller gave for themselves, or None."""
    found = None
    for text in texts:
        for match in _NAME_RE.finditer(text):
            name = match.group(1).strip(" .")
            if name.split()[0].strip(".") not in _NOT_NAMES:
                found = name
        for match in _NAME_RE_HI_GU.finditer(text):
            found = match.group(1).strip(" .,।")
    return found


async def _pcm_frames(pcm: bytes, sample_rate: int) -> AsyncIterator[Any]:
    """Ready-made 16-bit mono PCM as LiveKit audio frames."""
    from livekit import rtc

    step = int(sample_rate * FRAME_SECONDS) * 2
    for i in range(0, len(pcm) - len(pcm) % 2, step):
        part = pcm[i : i + step]
        yield rtc.AudioFrame(
            data=part, sample_rate=sample_rate, num_channels=1, samples_per_channel=len(part) // 2
        )


def _make_agent_class() -> type:
    """The Agent subclass is built on first use, so importing this module stays cheap."""
    from livekit.agents import Agent, llm
    from livekit.agents.voice.agent import ModelSettings

    from app.pipeline.guards import ReplyGuard

    class ClinicAgent(Agent):
        def __init__(
            self, *, recorder: CallRecorder, filler: str = greeting_audio.FILLER, **kwargs: Any
        ) -> None:
            super().__init__(**kwargs)
            self._recorder = recorder
            self._filler = filler  # "one moment" in the caller's language

        async def llm_node(
            self,
            chat_ctx: llm.ChatContext,
            tools: list[llm.Tool],
            model_settings: ModelSettings,
        ) -> AsyncIterator[Any]:  # ChatChunk | str | FlushSentinel
            """The model's reply, checked sentence by sentence (blocks false "booked" claims
            and medical advice). While a tool runs, the caller hears a short filler."""
            guard = ReplyGuard(self._recorder)
            spoke = False
            filler_said = False
            # Where the time of a reply goes (seconds from the start of this reply), logged once
            # at the end as "reply_timing": the model's first output, the first text handed to
            # the voice, and whether the model called a tool.
            started = time.perf_counter()
            first_output: float | None = None
            first_spoken: float | None = None

            def mark_spoken() -> None:
                nonlocal spoke, first_spoken
                spoke = True
                if first_spoken is None:
                    first_spoken = time.perf_counter() - started

            # The model sometimes forgets a name said early in the call and asks again: remind it.
            name = caller_name([
                m.text_content or "" for m in chat_ctx.items
                if isinstance(m, llm.ChatMessage) and m.role == "user"
            ])  # fmt: skip
            if name:
                chat_ctx = chat_ctx.copy()
                chat_ctx.add_message(
                    role="system",
                    content=f"The caller already said their name: {name}. Use it for the booking "
                    "and never ask for the name again (unless booking for someone else).",
                )

            stream = aiter(self._model_stream(chat_ctx, tools, model_settings))
            first = asyncio.ensure_future(anext(stream, _END))
            try:
                # Not after a tool answered (the caller already heard "one moment" then).
                after_tool = bool(chat_ctx.items) and chat_ctx.items[-1].type in (
                    "function_call",
                    "function_call_output",
                )
                await asyncio.wait({first}, timeout=FILLER_AFTER_SECONDS)
                if not first.done() and not after_tool:
                    # Slow start = a tool call is being prepared: say "one moment" right away.
                    filler_said = True
                    mark_spoken()
                    yield self._filler
                head = await first
            finally:
                if not first.done():
                    first.cancel()

            async def chunks() -> AsyncIterator[Any]:
                if head is not _END:
                    yield head
                async for rest in stream:
                    yield rest

            async for chunk in chunks():
                if first_output is None and (
                    isinstance(chunk, str)
                    or (isinstance(chunk, llm.ChatChunk) and chunk.delta is not None
                        and (chunk.delta.content or chunk.delta.tool_calls))
                ):  # fmt: skip
                    first_output = time.perf_counter() - started
                if isinstance(chunk, str):
                    for text in await guard.feed(chunk):
                        mark_spoken()
                        yield text
                    continue
                if not isinstance(chunk, llm.ChatChunk):
                    yield chunk
                    continue
                delta = chunk.delta
                if delta is not None and delta.content:
                    for text in await guard.feed(delta.content):
                        mark_spoken()
                        yield text
                if delta is not None and delta.tool_calls:
                    for text in await guard.end():
                        mark_spoken()
                        yield text
                    if not spoke and not filler_said:
                        # Looking up slots takes a moment; fill the silence so the caller
                        # knows we heard. tts_node plays it from ready-made audio.
                        filler_said = True
                        mark_spoken()
                        yield self._filler
                if (delta is not None and (delta.tool_calls or delta.extra)) or chunk.usage:
                    rest = delta.model_copy(update={"content": None}) if delta else None
                    yield chunk.model_copy(update={"delta": rest})
            for text in await guard.end():
                mark_spoken()
                yield text
            log.info(
                "reply_timing",
                model_first_output_ms=_seconds_to_ms(first_output),
                first_text_to_voice_ms=_seconds_to_ms(first_spoken),
                total_ms=_seconds_to_ms(time.perf_counter() - started),
                tool_call=filler_said,
            )
            kind = "tool" if filler_said else "answer"
            stages = {"model_first_output": first_output, "first_voice": first_spoken,
                      "total": time.perf_counter() - started}  # fmt: skip
            for stage, value in stages.items():
                if value is not None:
                    metrics.observe("voice_reply_seconds", value, stage=stage, kind=kind)

        async def _model_stream(
            self,
            chat_ctx: llm.ChatContext,
            tools: list[llm.Tool],
            model_settings: ModelSettings,
        ) -> AsyncIterator[Any]:
            """The model's raw output. Gemma 4 sometimes repeats its internal "<|channel>thought"
            marker instead of answering (seen on some Gujarati sentences: 600 tokens, no answer).
            That shows in the very first token, so the reply restarts once with a short nudge,
            which reliably breaks it. Normal replies pass straight through."""
            ctx = chat_ctx
            for attempt in (1, 2):
                stream = Agent.default.llm_node(self, ctx, tools, model_settings)
                held: list[Any] = []
                raw = ""
                decided = attempt == 2  # the retry is not checked again
                looping = False
                try:
                    async for chunk in stream:
                        if decided:
                            yield chunk
                            continue
                        held.append(chunk)
                        delta = chunk.delta if isinstance(chunk, llm.ChatChunk) else None
                        if isinstance(chunk, str):
                            raw += chunk
                        elif delta is not None:
                            raw += delta.content or ""
                        verdict = _loop_start(raw)
                        if verdict is None and not (delta is not None and delta.tool_calls):
                            continue  # could still become the marker: hold a moment
                        if verdict:
                            looping = True
                            break
                        decided = True
                        for c in held:
                            yield c
                        held = []
                finally:
                    aclose = getattr(stream, "aclose", None)
                    if aclose is not None:
                        await aclose()
                if not looping:
                    for c in held:  # a reply too short to decide on
                        yield c
                    return
                log.warning("model_loop_restarted")
                ctx = chat_ctx.copy()
                ctx.add_message(role="system", content=LOOP_NUDGE)

        async def tts_node(
            self, text: AsyncIterable[str], model_settings: ModelSettings
        ) -> AsyncIterator[Any]:
            """Speech for the reply. The filler phrase plays from ready-made audio (no round
            trip to the voice server); everything else goes to the GPU TTS server."""
            source = aiter(text)
            seen: list[str] = []
            joined = ""
            maybe_filler = True
            async for piece in source:
                seen.append(piece)
                joined += piece
                if not self._filler.startswith(joined.strip()):
                    maybe_filler = False
                    break
            ready = greeting_audio.cached_text(self._filler)
            if maybe_filler and joined.strip() == self._filler and ready:
                async for frame in _pcm_frames(ready, greeting_audio.SAMPLE_RATE):
                    yield frame
                return

            async def replay() -> AsyncIterator[str]:
                for piece in seen:
                    yield piece
                async for piece in source:
                    yield piece

            async for frame in Agent.default.tts_node(self, replay(), model_settings):
                yield frame

    return ClinicAgent


_agent_class: type | None = None


def _agent_cls() -> type:
    global _agent_class
    if _agent_class is None:
        _agent_class = _make_agent_class()
    return _agent_class


def _seconds_to_ms(value: Any) -> int | None:
    return round(value * 1000) if isinstance(value, int | float) else None


BUSY_LINE = "Sorry, all our lines are busy right now. Please call again in a few minutes. Goodbye."


async def _call_mode(
    factory: async_sessionmaker[AsyncSession], redis: Redis, tenant: Any
) -> tuple[str, bool]:
    """("normal" | "messages_only" | "busy", whether a line was counted). Paused agents and
    clients over a hard minute limit only take messages; over the concurrent-call limit the
    caller is told the lines are busy. Any lookup problem lets the call through as normal."""
    from app.db.models import Tenant
    from app.services import usage

    if tenant.agent_status == "paused":
        return "messages_only", False
    try:
        async with asyncio.timeout(0.5):
            async with factory() as session:
                row = await session.get(Tenant, tenant.id)
                if row is None:
                    return "normal", False
                limits = await usage.limits_for(session, row)
                used = await usage.minutes_used(session, tenant.id)
    except Exception:
        return "normal", False
    over = limits.hard_block and limits.included_minutes and used >= limits.included_minutes
    mode = "messages_only" if over else "normal"
    try:
        key = f"lines:{tenant.id}"
        busy = int(await redis.incr(key))
        await redis.expire(key, 3600)
    except Exception:
        return mode, False
    if busy > limits.max_concurrent_calls:
        await _release_line(redis, tenant.id)
        return "busy", False
    return mode, True


async def _release_line(redis: Redis, tenant_id: int) -> None:
    with contextlib.suppress(Exception):
        await redis.decr(f"lines:{tenant_id}")


async def _save_recording(
    redis: Redis, recorder: Any, settings: Settings, tenant_id: int, call_sid: str, tap: Any
) -> None:
    """Write the stereo recording and note its key on the call (saved with it by flush_call)."""
    from app.services import storage

    try:
        data, ms = tap.wav()
        if not data:
            return
        key = f"t{tenant_id}/recordings/{re.sub(r'[^A-Za-z0-9_-]', '', call_sid)[:64]}.wav"
        await asyncio.to_thread(storage.put, settings, key, data)
        await redis.hset(  # type: ignore[misc]
            recorder.meta_key, mapping={"recording_key": key, "recording_ms": str(ms)}
        )
    except Exception:
        log.exception("recording_save_failed", call_sid=call_sid)


async def run_call(
    ws: WebSocket,
    *,
    stream_sid: str,
    call_sid: str,
    caller_number: str,
    session_factory: async_sessionmaker[AsyncSession],
    redis: Redis,
    settings: Settings,
    language: str | None = None,
    called_number: str = "",
    tenant_hint: str = "",
    provider: str = "exotel",
    reminder_id: int | None = None,
    campaign_contact_id: int | None = None,
) -> str:
    """Run the agent until the call ends. Returns a short reason for the call log.

    language: "en", "hi" or "gu" when the caller picked one in the Exotel phone menu (the
    greeting, the filler, the speech-to-text and the replies then all use it), else None.
    called_number / tenant_hint: which client this call is for (see app/business/tenants.py).
    provider: "exotel" or "twilio": the socket's wire format (app/pipeline/exotel_io.py).
    That client's agent settings from the dashboard are laid over .env for this call only."""
    tenant = await tenants.for_call(session_factory, called_number, tenant_hint)
    tenants.current_tenant.set(tenant.id)  # every booking query of this call uses it
    rls_tenant.set(tenant.id)  # Postgres row-level security for this call (app/db/rls.py)
    settings = agent_config.apply(settings, tenant.agent_config, tenant_name=tenant.name)
    # The client's agent (PLAN.md 4.2): prompt layers, actions, mode (paused, over the limit).
    cfg = agent_config.clean(tenant.agent_config)
    layers = await tenants.prompt_layers(session_factory)
    template_key = prompt_builder.template_for(cfg, tenant.industry)
    mode, counted = await _call_mode(session_factory, redis, tenant)
    # Checked while the session is being built, so it adds no waiting before the greeting.
    gpu_check = asyncio.create_task(gpu_server_reachable(settings))

    from livekit.agents import AgentSession, llm
    from livekit.agents.voice import events

    from app.pipeline.denoise import Denoiser
    from app.pipeline.exotel_io import WIRES, ExotelSocket
    from app.pipeline.services import create_llm, create_stt, create_tts, create_vad
    from app.pipeline.tools import build_tools
    from app.pipeline.voice_gate import VoiceGate

    recorder = CallRecorder(
        redis, call_sid, provider=provider, caller=caller_number, tenant_id=tenant.id
    )
    await recorder.start()

    # The doctors (cached list: no wait at the start of the call), for the prompt and, if set,
    # the greeting.
    doctors = await hms_doctors(settings)
    compiled = prompt_builder.build(
        settings, cfg, template_key, layers, schedule_from_settings(settings).now(),
        doctors=[d.describe() for d in doctors],
        knowledge=await tenants.knowledge_text(session_factory, tenant.id),
        mode="messages_only" if mode == "messages_only" else "normal",
    )  # fmt: skip
    legacy = template_key == "clinic" and not layers.templates.get("clinic")
    if mode == "busy":
        greeting = BUSY_LINE
    elif legacy:  # the original clinic greeting (languages, doctors), plus the recording notice
        greeting = build_greeting(settings, language, greeting_doctors(settings, doctors))
        if agent_config.records(cfg):
            greeting = agent_config.RECORDING_NOTICE + greeting
    else:
        greeting = compiled.greeting
    # A reminder call we placed (app/services/reminders.py): open with the appointment.
    reminder = (
        await reminders.reminder_for(session_factory, reminder_id, call_sid)
        if reminder_id is not None
        else None
    )
    if reminder is not None:
        greeting = reminders.greeting(reminder, settings)
        if agent_config.records(cfg):
            greeting = agent_config.RECORDING_NOTICE + greeting
    # A campaign call we placed (app/services/campaigns.py): its own opening and task.
    campaign_call = (
        await campaigns.call_for(session_factory, campaign_contact_id, call_sid)
        if campaign_contact_id is not None
        else None
    )
    if campaign_call is not None:
        greeting = campaign_call.opening
        if agent_config.records(cfg):
            greeting = agent_config.RECORDING_NOTICE + greeting
    greeting_pcm = greeting_audio.cached_greeting(greeting)
    # (one-off reminder / campaign openings are spoken live and never cached)
    if greeting_pcm is None and reminder is None and campaign_call is None:
        _remember = asyncio.create_task(greeting_audio.remember(settings, greeting))
    filler = greeting_audio.filler(language)
    # Google Sheet / Calendar as set in the dashboard right now (no restart needed).
    booking_settings = await integrations.effective_settings(settings, session_factory)
    # The week's free times and the patient list, loaded while the greeting plays, so the
    # "which times are free?" answer skips the slow hospital API. Kept until the call ends.
    _prefetch = asyncio.create_task(prefetch_hms(booking_settings))
    # An untouched clinic keeps its original five tools; others get exactly their actions.
    allowed = None if legacy and cfg.actions is None and mode == "normal" else compiled.tools
    # Emergencies go straight to the doctor's phone (Twilio calls with a number set).
    transfer = emergency.make_transfer(
        booking_settings, cfg, provider=provider, call_sid=call_sid, our_number=called_number
    )
    # On campaign calls the agent can put the person on the do-not-call list when they ask.
    opt_out = (
        campaigns.make_opt_out(session_factory, tenant.id, caller_number)
        if campaign_call is not None
        else None
    )
    tools = build_tools(
        booking_settings, session_factory, caller_number=caller_number, call_sid=call_sid,
        recorder=recorder, allowed=allowed, transfer=transfer, opt_out=opt_out,
    )  # fmt: skip
    recorder.medical_guard = "no_medical_advice" in compiled.guard_rules
    if tenant.live_version_id:
        with contextlib.suppress(Exception):
            await redis.hset(  # type: ignore[misc]
                recorder.meta_key, "agent_version_id", str(tenant.live_version_id)
            )
    # The greeting is spoken with say() and kept out of the history there, so it is put into
    # the history here. Without it the model does not know it already greeted, and answers
    # every "hello" with the greeting again.
    chat_ctx = llm.ChatContext.empty()
    chat_ctx.add_message(role="assistant", content=greeting)
    agent = _agent_cls()(
        recorder=recorder,
        filler=filler,
        instructions=compiled.text
        + (emergency.RULE if transfer else emergency.NO_TRANSFER_RULE)
        + (reminders.rule(reminder, settings) if reminder else "")
        + (campaign_call.rule if campaign_call else "")
        + language_rule(language),
        chat_ctx=chat_ctx,
        tools=tools,
    )
    session: AgentSession[None] = AgentSession(
        stt=create_stt(
            settings,
            language,
            None if legacy else f"Phone call to {settings.clinic_name}. Words: {compiled.stt_hint}",
        ),
        llm=create_llm(settings),
        tts=create_tts(settings),
        vad=create_vad(),
        turn_handling={
            "turn_detection": "vad",
            # After the caller pauses, how long to wait for them to continue before answering.
            "endpointing": {"mode": "fixed", "min_delay": settings.agent_turn_wait_seconds},
            # Start the answer (model AND voice) as soon as the caller's words are written down,
            # during the short wait above; the audio is then ready when the turn is confirmed.
            # If the caller goes on talking, the early answer is thrown away.
            "preemptive_generation": {"enabled": True, "preemptive_tts": True},
            # Plain voice-activity interruptions: the "adaptive" mode needs LiveKit Cloud.
            # (Exotel audio cannot be paused, so a false interruption cannot resume either.)
            # min_words 2: a one-word "hello", "okay" or "bye" while the agent is answering does
            # not cancel the answer (callers say it when a reply takes a moment); two or more
            # words still interrupt.
            "interruption": {"mode": "vad", "resume_false_interruption": False, "min_words": 2},
        },
        # Hang up if nobody speaks for this long (the session marks the caller "away").
        user_away_timeout=float(settings.agent_idle_seconds),
    )
    denoiser = Denoiser(8_000, settings.noise_keep) if settings.noise_suppression else None
    gate = VoiceGate(8_000, settings.voice_gate_margin_db) if settings.voice_gate else None
    tap = CallTap() if agent_config.records(cfg) else None
    phone = ExotelSocket(ws, stream_sid, denoiser, gate, tap=tap, wire=WIRES[provider])
    session.input.audio = phone.audio_input
    session.output.audio = phone.audio_output

    ended = asyncio.Event()
    reason = "call ended"
    gpu_down = False
    background: set[asyncio.Task[Any]] = set()
    last_caller_metrics: dict[str, Any] = {}

    def spawn(coro: Any) -> None:
        task = asyncio.create_task(coro)
        background.add(task)
        task.add_done_callback(background.discard)

    def finish(why: str) -> None:
        nonlocal reason
        if not ended.is_set():
            reason = why
            ended.set()

    @session.on("conversation_item_added")
    def _said(ev: events.ConversationItemAddedEvent) -> None:
        nonlocal last_caller_metrics
        item = ev.item
        if not isinstance(item, llm.ChatMessage):
            return
        text = (item.text_content or "").strip()
        metrics: dict[str, Any] = dict(item.metrics or {})
        if item.role == "user":
            last_caller_metrics = metrics
            spawn(recorder.add_turn("caller", text))
        elif item.role == "assistant":
            # The filler is not a real answer; the greeting is recorded when it is played.
            text = text.removeprefix(filler).strip()
            if not text or text == greeting.strip():
                return
            stopped = last_caller_metrics.get("stopped_speaking_at")
            started = metrics.get("started_speaking_at")
            response = started - stopped if stopped and started and started > stopped else None
            spawn(
                recorder.add_turn(
                    "agent",
                    text,
                    response_ms=_seconds_to_ms(response),
                    stt_ms=_seconds_to_ms(last_caller_metrics.get("transcription_delay")),
                    llm_ms=_seconds_to_ms(metrics.get("llm_node_ttft")),
                    tts_ms=_seconds_to_ms(metrics.get("tts_node_ttfb")),
                )
            )

    @session.on("user_state_changed")
    def _away(ev: events.UserStateChangedEvent) -> None:
        if ev.new_state == "away":
            log.info("caller_silent_hanging_up", call_sid=call_sid)
            finish("idle")

    @session.on("close")
    def _closed(ev: events.CloseEvent) -> None:
        if ev.error is not None:
            log.error("agent_session_error", call_sid=call_sid, error=str(ev.error))
            finish("agent error")
        else:
            finish("call ended")

    await asyncio.wait({gpu_check}, timeout=0.05)  # a refused connection answers within this
    if gpu_check.done() and not gpu_check.result():  # fast failure: do not even start
        log.error("gpu_server_unreachable", call_sid=call_sid, url=settings.llm_base_url)
        await recorder.finish("gpu unavailable")
        await flush_call(redis, session_factory, call_sid)
        return "gpu unavailable"

    async def watch_gpu() -> None:
        nonlocal gpu_down
        if not await gpu_check:  # a slow failure: the session is already running, stop it
            gpu_down = True
            finish("gpu unavailable")

    async def read_phone() -> None:
        finish(await phone.read_until_hangup())

    reader = asyncio.create_task(read_phone())
    watcher = asyncio.create_task(watch_gpu())
    # The dashboard's "End call" (app/pipeline/control.py).
    controller = asyncio.create_task(call_control.listen(redis, call_sid, finish))
    try:
        metrics.gauge_add("calls_active", 1)
        async with asyncio.timeout(settings.max_call_seconds):
            await session.start(agent, record=False)
            await recorder.add_turn("agent", greeting)
            if greeting_pcm:  # ready-made audio: no round trip to the GPU server
                session.say(
                    greeting,
                    audio=_pcm_frames(greeting_pcm, greeting_audio.SAMPLE_RATE),
                    add_to_chat_ctx=False,
                )
            else:
                handle = session.say(greeting, add_to_chat_ctx=False)
                if mode == "busy":  # say it, then end the call
                    with contextlib.suppress(Exception):
                        await handle.wait_for_playout()
                    finish("busy")
            await ended.wait()
    except TimeoutError:
        reason = "time limit"
    except Exception:
        log.exception("agent_failed", call_sid=call_sid)
        reason = "agent error"
    finally:
        watcher.cancel()
        controller.cancel()
        if gpu_down:
            reason = "gpu unavailable"
            log.error("gpu_server_unreachable", call_sid=call_sid, url=settings.llm_base_url)
        with contextlib.suppress(Exception):
            await asyncio.wait_for(session.aclose(), 5)
        await phone.audio_output.aclose()
        reader.cancel()
        with contextlib.suppress(asyncio.CancelledError, Exception):
            await reader
        if background:
            await asyncio.wait(background, timeout=2)
        # Everything recorded in Redis during the call is saved to Postgres now.
        metrics.gauge_add("calls_active", -1)
        metrics.inc("calls_total", reason=reason)
        await recorder.finish(reason)
        if counted:
            await _release_line(redis, tenant.id)
        if tap is not None:
            await _save_recording(redis, recorder, settings, tenant.id, call_sid, tap)
        await flush_call(redis, session_factory, call_sid)
    return reason
