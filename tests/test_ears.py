"""Ears: recording, tap-vs-hold, and transcription, with a fake mic and a fake Groq."""

import math
import struct
import sys
import time
import types
from types import SimpleNamespace as NS

import groq
import httpx
import pytest

from toby import config, ears


def tone(seconds: float, amplitude: int = 8000) -> bytes:
    n = int(seconds * ears.RATE)
    return struct.pack(f"<{n}h", *(int(amplitude * math.sin(i / 8)) for i in range(n)))


def test_wav_round_trip():
    wav = ears.to_wav(tone(1.5))
    assert wav[:4] == b"RIFF"
    assert abs(ears.wav_seconds(wav) - 1.5) < 0.01


def test_loudness():
    assert ears.loudness(b"") == 0.0
    assert ears.loudness(tone(0.05, 0)) == 0.0
    quiet, loud = ears.loudness(tone(0.05, 300)), ears.loudness(tone(0.05, 20000))
    assert 0 < quiet < loud <= 1


@pytest.mark.parametrize("raw, clean", [
    ("  Open Spotify. ", "Open Spotify."),
    ('"set a timer"', "set a timer"),
    ("Thank you.", ""),  # Whisper's favorite hallucination on silence
    ("you", ""),
    ("", ""),
])
def test_clean_transcript(raw, clean):
    assert ears.clean_transcript(raw) == clean


def test_tap_is_not_a_hold():
    presses = iter([True, True, False])
    assert ears.wait_for_release(lambda: next(presses, False), hold_after=0.3, poll=0.001) is False


def test_hold_calls_on_hold_then_waits_for_release():
    start = time.time()
    held = []
    result = ears.wait_for_release(lambda: time.time() - start < 0.15, hold_after=0.05, poll=0.005,
                                   on_hold=lambda: held.append(time.time() - start))
    assert result is True and len(held) == 1 and held[0] >= 0.05
    assert time.time() - start >= 0.15


# ---- transcribe ------------------------------------------------------------------------

class FakeGroq:
    def __init__(self, result="open spotify", error=None):
        self.calls = []

        def create(**kw):
            self.calls.append(kw)
            if error:
                raise error
            return NS(text=result)

        self.audio = NS(transcriptions=NS(create=create))


def status_error(cls, code):
    req = httpx.Request("POST", "https://api.groq.com/x")
    return cls("err", response=httpx.Response(code, request=req), body=None)


def test_transcribe(cfg):
    client = FakeGroq(" Open Spotify. ")
    assert ears.transcribe(cfg, ears.to_wav(tone(2)), client) == "Open Spotify."
    call = client.calls[0]
    assert call["model"] == "whisper-large-v3-turbo" and call["file"][0] == "speech.wav"
    assert "Toby" in call["prompt"]
    assert config.usage_today()["audio_seconds"] == 2.0


def test_too_short(cfg):
    with pytest.raises(ears.EarsError, match="too short"):
        ears.transcribe(cfg, ears.to_wav(tone(0.2)), FakeGroq())


def test_needs_key(cfg):
    cfg["groq_api_key"] = ""
    with pytest.raises(ears.EarsError, match="toby setup"):
        ears.transcribe(cfg, ears.to_wav(tone(1)))


def test_daily_audio_limit(cfg):
    cfg["daily_audio_minutes"] = 1
    config.add_audio(59)
    with pytest.raises(ears.EarsError, match="limit"):
        ears.transcribe(cfg, ears.to_wav(tone(2)), FakeGroq())


@pytest.mark.parametrize("error, words", [
    (lambda: status_error(groq.RateLimitError, 429), "maxed out"),
    (lambda: status_error(groq.AuthenticationError, 401), "rejected"),
    (lambda: groq.APIConnectionError(request=httpx.Request("POST", "https://x")), "internet"),
    (lambda: status_error(groq.InternalServerError, 500), "couldn't transcribe"),
])
def test_transcribe_errors(cfg, error, words):
    with pytest.raises(ears.EarsError, match=words):
        ears.transcribe(cfg, ears.to_wav(tone(1)), FakeGroq(error=error()))
    assert config.usage_today().get("audio_seconds", 0) == 0  # failed requests aren't counted


@pytest.mark.parametrize("wait, words", [("20", "Give it a minute"), ("1200", "in about 20 minutes")])
def test_the_voice_limit_says_how_long_it_really_takes(cfg, wait, words):
    error = groq.RateLimitError("limit", body=None, response=httpx.Response(
        429, request=httpx.Request("POST", "https://x"), headers={"retry-after": wait}))
    with pytest.raises(ears.EarsError, match=f"{words}. Typing still works"):
        ears.transcribe(cfg, ears.to_wav(tone(1)), FakeGroq(error=error))


# ---- recorder with a fake sounddevice ------------------------------------------------

@pytest.fixture
def fake_mic(monkeypatch):
    state = {"opened": 0, "closed": 0, "fail": False}

    class RawInputStream:
        def __init__(self, samplerate, channels, dtype, callback):
            if state["fail"]:
                raise OSError("no device")
            assert (samplerate, channels, dtype) == (16000, 1, "int16")
            self.callback = callback

        def start(self):
            state["opened"] += 1
            for _ in range(10):  # 10 × 0.1 s of audio
                self.callback(tone(0.1), 1600, None, None)

        def stop(self):
            state["closed"] += 1

        def close(self):
            pass

    monkeypatch.setitem(sys.modules, "sounddevice", types.SimpleNamespace(RawInputStream=RawInputStream))
    return state


def test_recorder(fake_mic):
    r = ears.Recorder()
    r.start()
    assert r.recording and r.level > 0 and abs(r.seconds - 1.0) < 0.01
    wav = r.stop()
    assert not r.recording and r.level == 0 and abs(ears.wav_seconds(wav) - 1.0) < 0.01
    assert fake_mic == {"opened": 1, "closed": 1, "fail": False}


def test_no_microphone(fake_mic):
    fake_mic["fail"] = True
    with pytest.raises(ears.EarsError, match="microphone"):
        ears.Recorder().start()
