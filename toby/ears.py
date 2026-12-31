"""Toby's ears: record from the microphone while you hold the key, then turn the
speech into text with Groq Whisper.

    hold key ──► Recorder.start()   mic on; audio chunks collected on sounddevice's thread
    release  ──► Recorder.stop()    mic off; chunks packed into a WAV file in memory
             ──► transcribe(wav)    WAV sent to Groq Whisper, text comes back

The mic is only open between start() and stop(). Nothing is recorded otherwise,
and nothing is saved to disk.

Audio format: 16 kHz, mono, 16-bit. That's what Whisper works at internally, and it
keeps uploads small (~32 KB per second).
"""

from __future__ import annotations

import io
import logging
import math
import struct
import threading
import time
import wave

from . import config, private

log = logging.getLogger("toby.ears")

RATE = 16_000
MAX_SECONDS = 30
MIN_SECONDS = 0.4
STT_MODEL = "whisper-large-v3-turbo"
# A hint of words Whisper should expect, so "Toby" isn't heard as "Tobey" etc.
PROMPT = "Toby, open Spotify, YouTube, VS Code, Chrome, set a timer, battery, lock my PC."


class EarsError(Exception):
    """Something the user should be told (no mic, no key, rate limit...)."""


class Recorder:
    def __init__(self):
        self._chunks: list[bytes] = []
        self._stream = None
        self._lock = threading.Lock()
        self.level = 0.0  # 0..1, loudness of the latest chunk, for the meter
        self.started = 0.0

    @property
    def recording(self) -> bool:
        return self._stream is not None

    @property
    def seconds(self) -> float:
        with self._lock:
            return sum(len(c) for c in self._chunks) / 2 / RATE

    def so_far(self) -> bytes:
        """What was recorded until now; the mic stays on."""
        with self._lock:
            return b"".join(self._chunks)

    def take(self) -> bytes:
        """What was recorded since the last look, as WAV; the mic stays on."""
        with self._lock:
            pcm, self._chunks = b"".join(self._chunks), []
        return to_wav(pcm)

    def start(self, lender=None) -> None:
        """`lender`: a wake.Listener whose mic is already open."""
        if private.on():
            raise EarsError(private.NO_MIC)
        try:
            import sounddevice as sd
        except ImportError:
            raise EarsError("Voice input needs the sounddevice package: pip install sounddevice") from None
        self._chunks, self.level, self.started = [], 0.0, time.time()
        try:
            self._stream = lender.lend(self._on_audio) if lender else sd.RawInputStream(
                samplerate=RATE, channels=1, dtype="int16", callback=self._on_audio)
            self._stream.start()
        except Exception as exc:  # no device, device busy, permission off in Windows privacy settings
            self._stream = None
            raise EarsError("I can't use a microphone. Check one is plugged in and that Windows lets "
                            "apps use it (Settings → Privacy → Microphone).") from exc

    def _on_audio(self, data, frames, time_info, status) -> None:
        """Runs on sounddevice's own thread for every small chunk of audio."""
        chunk = bytes(data)
        with self._lock:
            if len(self._chunks) * len(chunk) / 2 / RATE < MAX_SECONDS:
                self._chunks.append(chunk)
        self.level = loudness(chunk)

    def stop(self) -> bytes:
        """Close the mic and return everything recorded as WAV bytes."""
        stream, self._stream = self._stream, None
        if stream is not None:
            try:
                stream.stop()
                stream.close()
            except Exception:
                pass
        self.level = 0.0
        with self._lock:
            pcm = b"".join(self._chunks)
            self._chunks = []
        return to_wav(pcm)


def loudness(chunk: bytes) -> float:
    """Rough loudness 0..1 of 16-bit audio (RMS on a log scale, so quiet speech still shows)."""
    n = len(chunk) // 2
    if not n:
        return 0.0
    samples = struct.unpack(f"<{n}h", chunk[: n * 2])
    rms = math.sqrt(sum(s * s for s in samples[::4]) / max(1, len(samples[::4])))
    if rms < 1:
        return 0.0
    return max(0.0, min(1.0, (20 * math.log10(rms / 32768) + 55) / 45))  # -55 dB → 0, -10 dB → 1


def to_wav(pcm: bytes) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(RATE)
        w.writeframes(pcm)
    return buf.getvalue()


def wav_seconds(wav: bytes) -> float:
    with wave.open(io.BytesIO(wav)) as w:
        return w.getnframes() / w.getframerate()


def transcribe(cfg: dict, wav: bytes, client=None) -> str:
    """Speech → text with Groq Whisper (counted against the daily limit), or on this PC if you chose that."""
    if private.quiet():  # you went private while you talked
        raise EarsError(private.NO_MIC)
    seconds = wav_seconds(wav)
    if seconds < MIN_SECONDS:
        raise EarsError("That was too short. Hold the key while you talk.")
    if cfg.get("stt_offline"):
        return _offline(wav)
    import groq

    key = config.api_key(cfg)
    if not key and client is None:
        raise EarsError("Talking to me needs the AI key. Run toby setup to add it.")
    limit = cfg.get("daily_audio_minutes", 30) * 60
    if config.usage_today().get("audio_seconds", 0) + seconds > limit:
        raise EarsError("I've reached today's voice-input limit. Typing still works; it resets tomorrow.")

    try:
        with private.out("what you said, to Groq"):
            client = client or groq.Groq(api_key=key, timeout=30, max_retries=1)
            result = client.audio.transcriptions.create(
                file=("speech.wav", wav), model=cfg.get("stt_model", STT_MODEL),
                prompt=PROMPT, response_format="json", temperature=0.0)
    except private.Private:
        raise EarsError(private.NO_MIC) from None
    except groq.RateLimitError as exc:
        from . import brain

        raise EarsError(f"Groq's voice limit is maxed out {brain._until(brain._retry_after(exc))} Typing still works.") from None
    except groq.AuthenticationError:
        raise EarsError("My Groq API key was rejected. Run toby setup to fix it.") from None
    except groq.APIConnectionError:
        raise EarsError("I can't reach Groq to understand speech. Check the internet, or type.") from None
    except groq.APIStatusError as exc:
        raise EarsError(f"Groq couldn't transcribe that ({exc.status_code}). Try again.") from None
    config.add_audio(seconds)
    text = (getattr(result, "text", None) or "").strip()
    return clean_transcript(text)


def _offline(wav: bytes) -> str:
    """Never falls back to Groq: you chose to keep your voice on this PC."""
    from . import moonshine

    if not moonshine.ready() and not moonshine.fetch():
        raise EarsError("I couldn't download my offline ears. Check the internet, or type.")
    try:
        return clean_transcript(moonshine.transcribe(wav))
    except Exception as exc:
        log.exception("offline speech to text failed")
        raise EarsError("I couldn't understand speech on this PC. Try again, or switch to Groq in /settings.") from exc


# Whisper sometimes "hears" these in silence or noise.
_HALLUCINATIONS = {"", "you", "thank you", "thanks for watching", "thank you for watching", "bye", "."}


def clean_transcript(text: str) -> str:
    t = text.strip().strip('"').strip()
    if t.lower().strip(".!? ") in _HALLUCINATIONS:
        return ""
    return t


def wait_for_release(is_down, hold_after: float = 0.3, poll: float = 0.02, max_hold: float = MAX_SECONDS + 1,
                     on_hold=None) -> bool:
    """After the hotkey goes down: was it a tap (released quickly) or a hold?
    Calls on_hold() the moment it becomes a hold, then waits for the release.
    Returns True if it was a hold."""
    start = time.time()
    while is_down():
        if time.time() - start >= hold_after:
            if on_hold:
                on_hold()
            while is_down() and time.time() - start < max_hold:
                time.sleep(poll)
            return True
        time.sleep(poll)
    return False
