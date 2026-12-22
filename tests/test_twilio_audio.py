"""Twilio Media Streams audio: G.711 mu-law <-> 16-bit PCM."""

import base64
import warnings

import numpy as np

from app.providers import twilio


def test_decode_matches_the_reference() -> None:
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", DeprecationWarning)
        import audioop  # reference implementation (removed in Python 3.13)

    every_byte = bytes(range(256))
    assert twilio.ulaw_to_pcm(every_byte) == audioop.ulaw2lin(every_byte, 2)


def test_encode_matches_the_reference() -> None:
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", DeprecationWarning)
        import audioop

    pcm = np.arange(-32768, 32768, 7, dtype="<i2").tobytes()
    assert twilio.pcm_to_ulaw(pcm) == audioop.lin2ulaw(pcm, 2)


def test_round_trip_keeps_speech_close() -> None:
    t = np.arange(8000) / 8000
    tone = (8000 * np.sin(2 * np.pi * 440 * t)).astype("<i2")
    back = np.frombuffer(twilio.ulaw_to_pcm(twilio.pcm_to_ulaw(tone.tobytes())), dtype="<i2")
    assert np.max(np.abs(back.astype(int) - tone.astype(int))) < 300


def test_payload_helpers() -> None:
    payload = base64.b64encode(b"\xff" * 160).decode()  # mu-law silence
    pcm = twilio.decode_audio(payload)
    assert pcm is not None and len(pcm) == 320 and set(pcm) == {0}
    assert twilio.decode_audio("not base64!") is None
    assert twilio.decode_audio("") is None
    assert base64.b64decode(twilio.encode_audio(b"\x00\x00" * 160)) == b"\xff" * 160
