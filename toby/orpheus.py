"""The expressive voice: Orpheus, on Groq. An option, because every sentence is sent to Groq and the
free tier allows only about 100 a day. When Groq says no, the voice on this PC takes over.

Before the first use, the owner of the Groq account accepts the voice's terms once:
https://console.groq.com/playground?model=canopylabs%2Forpheus-v1-english
"""

from __future__ import annotations

import io
import logging
import textwrap
import time
import wave

from . import config, kokoro
from .voice import Sapi

log = logging.getLogger("toby.orpheus")

MODEL = "canopylabs/orpheus-v1-english"
VOICES = {"hannah": "Hannah", "autumn": "Autumn", "diana": "Diana", "daniel": "Daniel", "austin": "Austin",
          "troy": "Troy"}
LONGEST = 200  # letters per request; shortcut: one request a sentence, join short ones if 100 a day is too few
REST = 600  # seconds before trying Groq again after a no that doesn't say how long
OFFLINE_REST = 60
PATIENCE = 5  # seconds to wait for Groq's answer: longer would be a silence


def kind(voice: str) -> str:
    return "male" if voice in ("daniel", "austin", "troy") else "female"


def reason(exc: Exception) -> tuple[str, float]:
    """Why Groq said no, and how many seconds to leave it alone."""
    import groq

    if "terms" in str(exc).lower():
        return "terms", REST
    if isinstance(exc, groq.RateLimitError):  # a minute's limit is over in seconds, a day's isn't
        try:
            return "limit", max(1.0, float(exc.response.headers["retry-after"]))
        except (KeyError, ValueError):
            return "limit", REST
    if isinstance(exc, groq.APIConnectionError):  # timeouts too
        return "offline", OFFLINE_REST
    return "key" if isinstance(exc, groq.AuthenticationError) else "problem", REST


class Orpheus:
    """An engine (see voice.py) with another engine behind it."""

    label = "Orpheus"

    def __init__(self, name: str, cfg: dict):
        import groq

        self.voices = [name]
        self.client = groq.Groq(api_key=config.api_key(cfg), timeout=PATIENCE, max_retries=0)
        self.speaker = kokoro.Speaker()
        self.rest_until = 0.0
        self.why = ""  # why the backup is talking: "terms", "limit", "key", "offline" or "problem"
        on_this_pc = kokoro.available() and kokoro.downloaded()
        self.backup = kokoro.Natural(cfg["natural_voice"]) if on_this_pc else Sapi(cfg["voice_name"])

    def make(self, text: str):
        import numpy as np

        sound = self.client.audio.speech.create(model=MODEL, voice=self.voices[0], input=text, response_format="wav")
        with wave.open(io.BytesIO(sound.read())) as w:
            return np.frombuffer(w.readframes(w.getnframes()), "<i2").astype("f4") / 32768, w.getframerate()

    def say(self, text: str, rate: int, volume: int, going) -> None:
        for part in textwrap.wrap(text, LONGEST):
            made = None
            if going() and time.monotonic() >= self.rest_until:
                try:
                    made, self.why = self.make(part), ""
                except Exception as exc:  # limit reached, terms not accepted, offline: always say it some other way
                    self.why, rest = reason(exc)
                    log.warning("the expressive voice said no (%s), resting %.0f s: %s", self.why, rest, str(exc)[:200])
                    self.rest_until = time.monotonic() + rest
            if made:
                self.speaker.play(*made, volume, going)
            else:
                self.speaker.wait(going)
                if going():
                    self.backup.say(part, rate, volume, going)

    def playing(self) -> bool:
        return self.speaker.playing() or self.backup.playing()

    def cut(self) -> None:
        self.speaker.cut()
        self.backup.cut()
